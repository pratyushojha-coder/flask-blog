"""
app/blog/routes.py — Blog view functions.

Concepts demonstrated:
  - Pagination with db.paginate()
  - URL variables with <string:slug>
  - abort() for 404/403
  - Post-Redirect-Get with flash()
  - @login_required + ownership checks
  - File upload handling
  - Tag parsing from comma-separated string
  - View counter increment
  - SQLAlchemy queries with filters, joins, ordering
  - cache.cached() for public pages
"""
import sqlalchemy as sa
from flask import (
    render_template, redirect, url_for, flash, request, abort,
    current_app
)
from flask_login import login_required, current_user

from app.blog import blog_bp
from app.blog.forms import PostForm, CommentForm, SearchForm
from app.models.post import Post, Category, Tag
from app.models.comment import Comment
from app.models.user import User
from app.auth.utils import save_cover_image
from app.extensions import db, cache, limiter


# ============================================================
# HOME / POST LIST
# ============================================================

@blog_bp.route('/')
@blog_bp.route('/page/<int:page>')
def index():
    """
    Homepage — paginated list of published posts, newest first.
    """
    page = request.args.get('page', 1, type=int)

    pagination = db.paginate(
        sa.select(Post)
        .where(Post.status == 'published')
        .order_by(Post.published_at.desc()),
        page=page,
        per_page=current_app.config['POSTS_PER_PAGE'],
        error_out=False,
    )

    return render_template(
        'blog/index.html',
        posts=pagination.items,
        pagination=pagination,
        title='Latest Posts',
    )


# ============================================================
# POST DETAIL
# ============================================================

@blog_bp.route('/post/<string:slug>')
def post_detail(slug):
    """
    Individual post page.
    Draft posts are visible only to the author and admins/moderators.
    """
    post = db.session.scalar(sa.select(Post).where(Post.slug == slug))

    if post is None:
        abort(404)

    if post.status != 'published':
        if not current_user.is_authenticated:
            abort(404)
        if not current_user.can_edit_post(post):
            abort(404)

    if post.is_published:
        post.increment_views()

    comment_form = CommentForm()

    comments = db.session.scalars(
        sa.select(Comment)
        .where(
            Comment.post_id == post.id,
            Comment.is_approved == True,
            Comment.parent_id.is_(None),
        )
        .order_by(Comment.created_at.asc())
    ).all()

    return render_template(
        'blog/post_detail.html',
        post=post,
        comment_form=comment_form,
        comments=comments,
        title=post.title,
    )


# ============================================================
# CREATE POST
# ============================================================

@blog_bp.route('/post/new', methods=['GET', 'POST'])
@login_required
def create_post():
    """
    Create a new blog post.
    Every authenticated active user can create posts.
    """
    form = PostForm()

    if form.validate_on_submit():
        slug = Post.generate_unique_slug(form.title.data)

        post = Post(
            title=form.title.data,
            slug=slug,
            summary=form.summary.data or '',
            body=form.body.data,
            author=current_user,
            status=form.status.data,
        )

        if form.category_id.data and form.category_id.data != 0:
            post.category_id = form.category_id.data

        # Handle cover image upload via WTForms FileField
        cover_file = form.cover_image.data
        if cover_file and hasattr(cover_file, 'filename') and cover_file.filename:
            try:
                post.cover_image = save_cover_image(cover_file)
            except ValueError as e:
                flash(str(e), 'danger')
                return render_template('blog/create_post.html', form=form, title='New Post')

        if form.tags_str.data:
            post.tags = _parse_tags(form.tags_str.data)

        if post.status == 'published':
            post.publish()

        db.session.add(post)
        db.session.commit()

        flash('Post created successfully!', 'success')
        return redirect(url_for('blog.post_detail', slug=post.slug))

    return render_template('blog/create_post.html', form=form, title='New Post')


# ============================================================
# EDIT POST
# ============================================================

@blog_bp.route('/post/<string:slug>/edit', methods=['GET', 'POST'])
@login_required
def edit_post(slug):
    """
    Edit an existing post. Only author, moderator, or admin can edit.
    """
    post = db.session.scalar(sa.select(Post).where(Post.slug == slug))

    if post is None:
        abort(404)

    if not current_user.can_edit_post(post):
        abort(403)

    form = PostForm(obj=post)

    if request.method == 'GET':
        form.tags_str.data = ', '.join(tag.name for tag in post.tags)

    if form.validate_on_submit():
        old_title = post.title
        post.title = form.title.data
        if form.title.data != old_title:
            post.slug = Post.generate_unique_slug(form.title.data, post_id=post.id)

        post.summary = form.summary.data or ''
        post.body = form.body.data

        if form.category_id.data and form.category_id.data != 0:
            post.category_id = form.category_id.data
        else:
            post.category_id = None

        cover_file = form.cover_image.data
        if cover_file and hasattr(cover_file, 'filename') and cover_file.filename:
            try:
                post.cover_image = save_cover_image(cover_file, old_filename=post.cover_image)
            except ValueError as e:
                flash(str(e), 'danger')

        if form.tags_str.data is not None:
            post.tags = _parse_tags(form.tags_str.data)

        old_status = post.status
        post.status = form.status.data
        if old_status != 'published' and post.status == 'published':
            post.publish()

        db.session.commit()
        flash('Post updated successfully.', 'success')
        return redirect(url_for('blog.post_detail', slug=post.slug))

    return render_template('blog/edit_post.html', form=form, post=post, title=f'Edit: {post.title}')


# ============================================================
# DELETE POST
# ============================================================

@blog_bp.route('/post/<string:slug>/delete', methods=['POST'])
@login_required
def delete_post(slug):
    """
    Delete a post. POST only — prevents accidental deletion via URL.
    CSRF-protected via the token in the form.
    """
    post = db.session.scalar(sa.select(Post).where(Post.slug == slug))

    if post is None:
        abort(404)

    if not current_user.can_delete_post(post):
        abort(403)

    db.session.delete(post)
    db.session.commit()

    flash('Post deleted.', 'info')
    return redirect(url_for('blog.my_posts'))


# ============================================================
# COMMENTS
# ============================================================

@blog_bp.route('/post/<string:slug>/comment', methods=['POST'])
@login_required
@limiter.limit('20 per hour')
def add_comment(slug):
    """
    Submit a comment on a post.
    Comments by regular users require moderator approval.
    Comments by moderators/admins are auto-approved.
    """
    post = db.session.scalar(sa.select(Post).where(Post.slug == slug))

    if post is None or post.status != 'published':
        abort(404)

    form = CommentForm()

    if form.validate_on_submit():
        comment = Comment(
            body=form.body.data,
            author=current_user,
            post=post,
            is_approved=current_user.is_moderator,  # Mods skip the queue
        )

        parent_id = request.form.get('parent_id')
        if parent_id:
            try:
                pid = int(parent_id)
                parent = db.session.get(Comment, pid)
                if parent and parent.post_id == post.id:
                    comment.parent_id = pid
            except (ValueError, TypeError):
                pass

        db.session.add(comment)
        db.session.commit()

        if current_user.is_moderator:
            flash('Comment posted!', 'success')
        else:
            flash('Comment submitted and awaiting moderation.', 'info')

    return redirect(url_for('blog.post_detail', slug=slug) + '#comments')


@blog_bp.route('/comment/<int:comment_id>/delete', methods=['POST'])
@login_required
def delete_comment(comment_id):
    """Delete a comment — author or moderator only."""
    comment = db.session.get(Comment, comment_id)

    if comment is None:
        abort(404)

    if not (current_user.is_moderator or comment.user_id == current_user.id):
        abort(403)

    post_slug = comment.post.slug
    db.session.delete(comment)
    db.session.commit()

    flash('Comment deleted.', 'info')
    return redirect(url_for('blog.post_detail', slug=post_slug) + '#comments')


# ============================================================
# CATEGORY PAGES
# ============================================================

@blog_bp.route('/category/<string:slug>')
def category(slug):
    """Posts filtered by category."""
    cat = db.session.scalar(sa.select(Category).where(Category.slug == slug))
    if cat is None:
        abort(404)

    page = request.args.get('page', 1, type=int)
    pagination = db.paginate(
        sa.select(Post)
        .where(Post.category_id == cat.id, Post.status == 'published')
        .order_by(Post.published_at.desc()),
        page=page,
        per_page=current_app.config['POSTS_PER_PAGE'],
        error_out=False,
    )

    return render_template(
        'blog/category.html',
        category=cat,
        posts=pagination.items,
        pagination=pagination,
        title=f'Category: {cat.name}',
    )


# ============================================================
# TAG PAGES
# ============================================================

@blog_bp.route('/tag/<string:slug>')
def tag(slug):
    """Posts filtered by tag."""
    tag_obj = db.session.scalar(sa.select(Tag).where(Tag.slug == slug))
    if tag_obj is None:
        abort(404)

    page = request.args.get('page', 1, type=int)
    pagination = db.paginate(
        sa.select(Post)
        .join(Post.tags)
        .where(Tag.slug == slug, Post.status == 'published')
        .order_by(Post.published_at.desc()),
        page=page,
        per_page=current_app.config['POSTS_PER_PAGE'],
        error_out=False,
    )

    return render_template(
        'blog/tag.html',
        tag=tag_obj,
        posts=pagination.items,
        pagination=pagination,
        title=f'Tag: #{tag_obj.name}',
    )


# ============================================================
# SEARCH
# ============================================================

@blog_bp.route('/search')
def search():
    """
    Full-text search across post titles, summaries, and bodies.
    Query: /search?q=flask+tutorial
    """
    query = request.args.get('q', '').strip()
    posts = []
    pagination = None

    if query and len(query) >= 2:
        page = request.args.get('page', 1, type=int)
        term = f'%{query}%'

        pagination = db.paginate(
            sa.select(Post).where(
                Post.status == 'published',
                sa.or_(
                    Post.title.ilike(term),
                    Post.body.ilike(term),
                    Post.summary.ilike(term),
                )
            ).order_by(Post.published_at.desc()),
            page=page,
            per_page=current_app.config['POSTS_PER_PAGE'],
            error_out=False,
        )
        posts = pagination.items

    return render_template(
        'blog/search.html',
        query=query,
        posts=posts,
        pagination=pagination,
        title=f'Search: {query}' if query else 'Search',
    )


# ============================================================
# MY POSTS DASHBOARD
# ============================================================

@blog_bp.route('/my-posts')
@login_required
def my_posts():
    """Author dashboard — all posts by the current user (all statuses)."""
    page = request.args.get('page', 1, type=int)

    pagination = db.paginate(
        sa.select(Post)
        .where(Post.author_id == current_user.id)
        .order_by(Post.created_at.desc()),
        page=page,
        per_page=current_app.config['POSTS_PER_PAGE'],
        error_out=False,
    )

    return render_template(
        'blog/my_posts.html',
        posts=pagination.items,
        pagination=pagination,
        title='My Posts',
    )


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def _parse_tags(tags_str: str) -> list:
    """
    Parse a comma-separated tag string into a list of Tag model objects.
    Creates new Tag records for tags that don't already exist.
    """
    from slugify import slugify

    if not tags_str:
        return []

    tag_names = [name.strip() for name in tags_str.split(',') if name.strip()]
    tag_names = list(dict.fromkeys(tag_names))[:10]  # deduplicate, max 10

    tags = []
    for name in tag_names:
        if not name:
            continue
        tag_slug = slugify(name, max_length=50)
        tag = db.session.scalar(sa.select(Tag).where(Tag.slug == tag_slug))
        if not tag:
            tag = Tag(name=name[:50], slug=tag_slug)
            db.session.add(tag)
        tags.append(tag)

    return tags
