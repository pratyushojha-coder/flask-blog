"""
app/admin/routes.py — Admin panel routes.

Concepts demonstrated:
  - Role-based access control (admin-only decorator)
  - Dashboard with aggregate statistics via SQLAlchemy func.count()
  - Bulk operations (approve/reject multiple comments)
  - User management (promote, suspend)
  - Admin-only views of all content regardless of status
"""
import sqlalchemy as sa
from functools import wraps
from flask import render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user

from app.admin import admin_bp
from app.models.user import User
from app.models.post import Post, Category, Tag
from app.models.comment import Comment
from app.extensions import db


# ============================================================
# ADMIN ACCESS DECORATOR
# ============================================================

def admin_required(f):
    """
    Decorator that ensures the current user has admin role.

    Stacks with @login_required (must be logged in AND be admin).
    Returns 403 if authenticated but not admin.
    Returns redirect to login if not authenticated.
    """
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return f(*args, **kwargs)
    return decorated


def moderator_required(f):
    """Decorator requiring moderator or admin role."""
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if not current_user.is_moderator:
            abort(403)
        return f(*args, **kwargs)
    return decorated


# ============================================================
# DASHBOARD
# ============================================================

@admin_bp.route('/')
@admin_bp.route('/dashboard')
@moderator_required
def dashboard():
    """
    Admin dashboard with site statistics.

    Uses SQLAlchemy aggregate functions (func.count()) to get counts
    without loading all records into memory.
    """
    stats = {
        'total_posts': db.session.scalar(sa.select(sa.func.count(Post.id))) or 0,
        'published_posts': db.session.scalar(
            sa.select(sa.func.count(Post.id)).where(Post.status == 'published')
        ) or 0,
        'draft_posts': db.session.scalar(
            sa.select(sa.func.count(Post.id)).where(Post.status == 'draft')
        ) or 0,
        'total_users': db.session.scalar(sa.select(sa.func.count(User.id))) or 0,
        'total_comments': db.session.scalar(sa.select(sa.func.count(Comment.id))) or 0,
        'pending_comments': db.session.scalar(
            sa.select(sa.func.count(Comment.id)).where(Comment.is_approved == False)
        ) or 0,
        'total_tags': db.session.scalar(sa.select(sa.func.count(Tag.id))) or 0,
        'total_views': db.session.scalar(sa.select(sa.func.sum(Post.views))) or 0,
    }

    # Most viewed posts
    top_posts = db.session.scalars(
        sa.select(Post)
        .where(Post.status == 'published')
        .order_by(Post.views.desc())
        .limit(5)
    ).all()

    # Recent users
    recent_users = db.session.scalars(
        sa.select(User).order_by(User.created_at.desc()).limit(5)
    ).all()

    # Pending comments count for notification badge
    pending_count = stats['pending_comments']

    return render_template(
        'admin/dashboard.html',
        stats=stats,
        top_posts=top_posts,
        recent_users=recent_users,
        pending_count=pending_count,
        title='Admin Dashboard',
    )


# ============================================================
# POST MANAGEMENT
# ============================================================

@admin_bp.route('/posts')
@moderator_required
def posts():
    """List all posts (all statuses) with filtering."""
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', 'all')

    query = sa.select(Post).order_by(Post.created_at.desc())

    if status_filter != 'all':
        query = query.where(Post.status == status_filter)

    pagination = db.paginate(query, page=page, per_page=20, error_out=False)

    return render_template(
        'admin/posts.html',
        posts=pagination.items,
        pagination=pagination,
        status_filter=status_filter,
        title='Manage Posts',
    )


@admin_bp.route('/posts/<int:post_id>/publish', methods=['POST'])
@moderator_required
def publish_post(post_id):
    """Publish a draft post."""
    post = db.session.get(Post, post_id)
    if post is None:
        abort(404)
    post.publish()
    db.session.commit()
    flash(f'"{post.title}" published.', 'success')
    return redirect(url_for('admin.posts'))


@admin_bp.route('/posts/<int:post_id>/archive', methods=['POST'])
@moderator_required
def archive_post(post_id):
    """Archive a published post."""
    post = db.session.get(Post, post_id)
    if post is None:
        abort(404)
    post.archive()
    db.session.commit()
    flash(f'"{post.title}" archived.', 'info')
    return redirect(url_for('admin.posts'))


@admin_bp.route('/posts/<int:post_id>/delete', methods=['POST'])
@admin_required
def delete_post(post_id):
    """Hard delete a post."""
    post = db.session.get(Post, post_id)
    if post is None:
        abort(404)
    title = post.title
    db.session.delete(post)
    db.session.commit()
    flash(f'"{title}" deleted permanently.', 'warning')
    return redirect(url_for('admin.posts'))


# ============================================================
# COMMENT MODERATION
# ============================================================

@admin_bp.route('/comments')
@moderator_required
def comments():
    """Comment moderation queue."""
    page = request.args.get('page', 1, type=int)
    filter_type = request.args.get('filter', 'pending')

    query = sa.select(Comment).order_by(Comment.created_at.desc())

    if filter_type == 'pending':
        query = query.where(Comment.is_approved == False)
    elif filter_type == 'approved':
        query = query.where(Comment.is_approved == True)
    # 'all' shows everything

    pagination = db.paginate(query, page=page, per_page=25, error_out=False)

    pending_count = db.session.scalar(
        sa.select(sa.func.count(Comment.id)).where(Comment.is_approved == False)
    ) or 0

    return render_template(
        'admin/comments.html',
        comments=pagination.items,
        pagination=pagination,
        filter_type=filter_type,
        pending_count=pending_count,
        title='Comment Moderation',
    )


@admin_bp.route('/comments/<int:comment_id>/approve', methods=['POST'])
@moderator_required
def approve_comment(comment_id):
    """Approve a pending comment."""
    comment = db.session.get(Comment, comment_id)
    if comment is None:
        abort(404)
    comment.approve()
    db.session.commit()
    flash('Comment approved.', 'success')
    return redirect(request.referrer or url_for('admin.comments'))


@admin_bp.route('/comments/<int:comment_id>/reject', methods=['POST'])
@moderator_required
def reject_comment(comment_id):
    """Reject (delete) a comment."""
    comment = db.session.get(Comment, comment_id)
    if comment is None:
        abort(404)
    db.session.delete(comment)
    db.session.commit()
    flash('Comment rejected and deleted.', 'info')
    return redirect(request.referrer or url_for('admin.comments'))


@admin_bp.route('/comments/bulk-approve', methods=['POST'])
@moderator_required
def bulk_approve_comments():
    """Approve all pending comments at once."""
    db.session.execute(
        sa.update(Comment).where(Comment.is_approved == False).values(is_approved=True)
    )
    db.session.commit()
    flash('All pending comments approved.', 'success')
    return redirect(url_for('admin.comments'))


# ============================================================
# USER MANAGEMENT
# ============================================================

@admin_bp.route('/users')
@admin_required
def users():
    """List all users."""
    page = request.args.get('page', 1, type=int)
    pagination = db.paginate(
        sa.select(User).order_by(User.created_at.desc()),
        page=page, per_page=25, error_out=False,
    )
    return render_template(
        'admin/users.html',
        users=pagination.items,
        pagination=pagination,
        title='Manage Users',
    )


@admin_bp.route('/users/<int:user_id>/toggle-active', methods=['POST'])
@admin_required
def toggle_user_active(user_id):
    """Suspend or reactivate a user account."""
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)
    if user.is_admin:
        flash('Cannot suspend admin accounts.', 'danger')
        return redirect(url_for('admin.users'))

    user.is_active = not user.is_active
    db.session.commit()
    status = 'reactivated' if user.is_active else 'suspended'
    flash(f'User "{user.username}" {status}.', 'info')
    return redirect(url_for('admin.users'))


@admin_bp.route('/users/<int:user_id>/set-role', methods=['POST'])
@admin_required
def set_user_role(user_id):
    """Change a user's role."""
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)

    new_role = request.form.get('role')
    valid_roles = ('user', 'author', 'moderator', 'admin')

    if new_role not in valid_roles:
        flash('Invalid role.', 'danger')
        return redirect(url_for('admin.users'))

    user.role = new_role
    db.session.commit()
    flash(f'"{user.username}" is now {new_role}.', 'success')
    return redirect(url_for('admin.users'))


# ============================================================
# CATEGORY MANAGEMENT
# ============================================================

@admin_bp.route('/categories')
@admin_required
def categories():
    """Manage post categories."""
    cats = db.session.scalars(sa.select(Category).order_by(Category.name)).all()
    return render_template('admin/categories.html', categories=cats, title='Categories')


@admin_bp.route('/categories/new', methods=['POST'])
@admin_required
def create_category():
    """Create a new category."""
    from slugify import slugify
    name = request.form.get('name', '').strip()
    parent_id = request.form.get('parent_id') or None

    if not name:
        flash('Category name is required.', 'danger')
        return redirect(url_for('admin.categories'))

    slug = slugify(name, max_length=100)
    existing = db.session.scalar(sa.select(Category).where(Category.slug == slug))
    if existing:
        flash('A category with that name already exists.', 'danger')
        return redirect(url_for('admin.categories'))

    cat = Category(name=name, slug=slug, parent_id=int(parent_id) if parent_id else None)
    db.session.add(cat)
    db.session.commit()
    flash(f'Category "{name}" created.', 'success')
    return redirect(url_for('admin.categories'))


@admin_bp.route('/categories/<int:category_id>/delete', methods=['POST'])
@admin_required
def delete_category(category_id):
    """Delete a category (sets posts' category to NULL via ondelete='SET NULL')."""
    cat = db.session.get(Category, category_id)
    if cat is None:
        abort(404)
    name = cat.name
    db.session.delete(cat)
    db.session.commit()
    flash(f'Category "{name}" deleted. Posts in this category are now uncategorized.', 'info')
    return redirect(url_for('admin.categories'))
