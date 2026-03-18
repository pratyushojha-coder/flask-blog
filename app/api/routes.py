"""
app/api/routes.py — REST API endpoints.

Concepts demonstrated:
  - Token-based authentication (API keys in Authorization header)
  - Resource-based URL design (/api/v1/posts, /api/v1/posts/<slug>)
  - Correct HTTP status codes (200, 201, 204, 400, 401, 403, 404)
  - JSON request body parsing with get_json()
  - Marshmallow schema validation
  - CSRF exemption for API (uses token auth instead)
  - Pagination in API responses (with metadata)
  - Content negotiation
"""
import sqlalchemy as sa
from functools import wraps
from flask import request, jsonify, current_app, g
from flask_login import current_user

from app.api import api_bp
from app.api.schemas import (
    post_list_schema, post_detail_schema, post_create_schema,
    comment_schema, comment_list_schema, user_schema,
    tag_list_schema,
)
from app.models.post import Post, Tag, Category
from app.models.comment import Comment
from app.models.user import User
from app.extensions import db, csrf, limiter

# Exempt ALL API routes from CSRF — API uses token-based auth instead
csrf.exempt(api_bp)


# ============================================================
# API AUTHENTICATION DECORATOR
# ============================================================

def api_login_required(f):
    """
    Decorator for API endpoints that require authentication.

    Checks for a valid API token in the Authorization header:
      Authorization: Bearer <user-email-as-token>

    In a production app, use JWT tokens (flask-jwt-extended).
    This simplified version uses email-based token lookup for teaching purposes.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get('Authorization', '')

        if not auth_header.startswith('Bearer '):
            return jsonify({
                'error': 'Unauthorized',
                'message': 'Authorization header with Bearer token required.',
            }), 401

        token = auth_header.split(' ', 1)[1]

        # Simple token: base64-encoded email (replace with JWT in production)
        import base64
        try:
            email = base64.b64decode(token).decode('utf-8')
            user = db.session.scalar(sa.select(User).where(User.email == email))
        except Exception:
            user = None

        if user is None or not user.is_active:
            return jsonify({'error': 'Unauthorized', 'message': 'Invalid token.'}), 401

        # Store in g for access in the view function
        g.current_api_user = user
        return f(*args, **kwargs)

    return decorated


def api_author_required(f):
    """Decorator requiring author role for API access."""
    @wraps(f)
    @api_login_required
    def decorated(*args, **kwargs):
        if not g.current_api_user.is_author:
            return jsonify({'error': 'Forbidden', 'message': 'Author role required.'}), 403
        return f(*args, **kwargs)
    return decorated


# ============================================================
# AUTH ENDPOINT
# ============================================================

@api_bp.route('/auth/token', methods=['POST'])
@limiter.limit('5 per minute')
def get_token():
    """
    Obtain an API token by providing email + password.

    POST /api/v1/auth/token
    Body: {"email": "...", "password": "..."}
    Returns: {"token": "...", "user": {...}}
    """
    data = request.get_json(silent=True)

    if not data:
        return jsonify({'error': 'Bad Request', 'message': 'JSON body required.'}), 400

    email = data.get('email', '').lower()
    password = data.get('password', '')

    user = db.session.scalar(sa.select(User).where(User.email == email))

    if not user or not user.check_password(password) or not user.is_active:
        return jsonify({'error': 'Unauthorized', 'message': 'Invalid credentials.'}), 401

    # Generate a simple token (base64 email — use JWT in production!)
    import base64
    token = base64.b64encode(user.email.encode()).decode('utf-8')

    return jsonify({
        'token': token,
        'token_type': 'Bearer',
        'user': user_schema.dump(user),
    }), 200


# ============================================================
# POSTS ENDPOINTS
# ============================================================

@api_bp.route('/posts', methods=['GET'])
def get_posts():
    """
    GET /api/v1/posts — Paginated list of published posts.

    Query parameters:
      ?page=1       — Page number
      ?per_page=10  — Results per page (max 50)
      ?tag=flask    — Filter by tag slug
      ?category=python — Filter by category slug
      ?q=search     — Search in title/summary

    Returns pagination metadata + posts array.
    """
    page = request.args.get('page', 1, type=int)
    per_page = min(request.args.get('per_page', 10, type=int), 50)
    tag_slug = request.args.get('tag')
    category_slug = request.args.get('category')
    search_query = request.args.get('q', '').strip()

    query = sa.select(Post).where(Post.status == 'published')

    if tag_slug:
        query = query.join(Post.tags).where(Tag.slug == tag_slug)

    if category_slug:
        query = query.join(Post.category).where(Category.slug == category_slug)

    if search_query:
        term = f'%{search_query}%'
        query = query.where(
            sa.or_(Post.title.ilike(term), Post.summary.ilike(term))
        )

    query = query.order_by(Post.published_at.desc())

    # Execute with pagination
    total = db.session.scalar(sa.select(sa.func.count()).select_from(query.subquery()))
    posts = db.session.scalars(query.offset((page - 1) * per_page).limit(per_page)).all()

    return jsonify({
        'posts': post_list_schema.dump(posts),
        'pagination': {
            'page': page,
            'per_page': per_page,
            'total': total,
            'pages': (total + per_page - 1) // per_page if total else 0,
            'has_next': page * per_page < total,
            'has_prev': page > 1,
        },
    }), 200


@api_bp.route('/posts/<string:slug>', methods=['GET'])
def get_post(slug):
    """GET /api/v1/posts/<slug> — Get a single post by slug."""
    post = db.session.scalar(sa.select(Post).where(Post.slug == slug, Post.status == 'published'))

    if post is None:
        return jsonify({'error': 'Not Found', 'message': f'Post "{slug}" not found.'}), 404

    post.increment_views()

    return jsonify(post_detail_schema.dump(post)), 200


@api_bp.route('/posts', methods=['POST'])
@api_author_required
def create_post():
    """
    POST /api/v1/posts — Create a new post.

    Requires: Bearer token + author role
    Body: JSON with title, body, status, etc.
    Returns: 201 Created with the new post
    """
    data = request.get_json(silent=True)

    if not data:
        return jsonify({'error': 'Bad Request', 'message': 'JSON body required.'}), 400

    # Validate with Marshmallow schema
    errors = post_create_schema.validate(data)
    if errors:
        return jsonify({'error': 'Validation Error', 'messages': errors}), 422

    validated = post_create_schema.load(data)

    slug = Post.generate_unique_slug(validated['title'])

    post = Post(
        title=validated['title'],
        slug=slug,
        summary=validated.get('summary'),
        body=validated['body'],
        status=validated.get('status', 'draft'),
        author=g.current_api_user,
    )

    if validated.get('category_id'):
        cat = db.session.get(Category, validated['category_id'])
        if cat:
            post.category = cat

    # Parse tags from list of strings
    for tag_name in validated.get('tags', []):
        from slugify import slugify
        tag_slug = slugify(tag_name, max_length=50)
        tag = db.session.scalar(sa.select(Tag).where(Tag.slug == tag_slug))
        if not tag:
            tag = Tag(name=tag_name[:50], slug=tag_slug)
            db.session.add(tag)
        post.tags.append(tag)

    if post.status == 'published':
        post.publish()

    db.session.add(post)
    db.session.commit()

    return jsonify(post_detail_schema.dump(post)), 201


@api_bp.route('/posts/<string:slug>', methods=['PATCH'])
@api_login_required
def update_post(slug):
    """
    PATCH /api/v1/posts/<slug> — Partial update of a post.

    PATCH (vs PUT): Only updates provided fields, leaves others unchanged.
    """
    post = db.session.scalar(sa.select(Post).where(Post.slug == slug))

    if post is None:
        return jsonify({'error': 'Not Found'}), 404

    if not g.current_api_user.can_edit_post(post):
        return jsonify({'error': 'Forbidden', 'message': 'You cannot edit this post.'}), 403

    data = request.get_json(silent=True) or {}

    if 'title' in data:
        post.title = data['title']
        post.slug = Post.generate_unique_slug(data['title'], post_id=post.id)
    if 'summary' in data:
        post.summary = data['summary']
    if 'body' in data:
        post.body = data['body']
    if 'status' in data and data['status'] in ('draft', 'published', 'archived'):
        if data['status'] == 'published' and post.status != 'published':
            post.publish()
        else:
            post.status = data['status']

    db.session.commit()

    return jsonify(post_detail_schema.dump(post)), 200


@api_bp.route('/posts/<string:slug>', methods=['DELETE'])
@api_login_required
def delete_post(slug):
    """DELETE /api/v1/posts/<slug> — Delete a post. Returns 204 No Content."""
    post = db.session.scalar(sa.select(Post).where(Post.slug == slug))

    if post is None:
        return jsonify({'error': 'Not Found'}), 404

    if not g.current_api_user.can_delete_post(post):
        return jsonify({'error': 'Forbidden'}), 403

    db.session.delete(post)
    db.session.commit()

    return '', 204  # 204 No Content — success with no response body


# ============================================================
# COMMENTS ENDPOINTS
# ============================================================

@api_bp.route('/posts/<string:slug>/comments', methods=['GET'])
def get_comments(slug):
    """GET /api/v1/posts/<slug>/comments — Get approved comments for a post."""
    post = db.session.scalar(sa.select(Post).where(Post.slug == slug, Post.status == 'published'))

    if post is None:
        return jsonify({'error': 'Not Found'}), 404

    comments = db.session.scalars(
        sa.select(Comment)
        .where(
            Comment.post_id == post.id,
            Comment.is_approved == True,
            Comment.parent_id.is_(None),
        )
        .order_by(Comment.created_at.asc())
    ).all()

    return jsonify({'comments': comment_list_schema.dump(comments)}), 200


@api_bp.route('/posts/<string:slug>/comments', methods=['POST'])
@api_login_required
@limiter.limit('10 per hour')
def add_comment(slug):
    """POST /api/v1/posts/<slug>/comments — Add a comment."""
    post = db.session.scalar(sa.select(Post).where(Post.slug == slug, Post.status == 'published'))

    if post is None:
        return jsonify({'error': 'Not Found'}), 404

    data = request.get_json(silent=True) or {}
    body = data.get('body', '').strip()

    if len(body) < 5:
        return jsonify({'error': 'Validation Error', 'message': 'Comment too short.'}), 422

    comment = Comment(
        body=body,
        author=g.current_api_user,
        post=post,
        parent_id=data.get('parent_id'),
        is_approved=g.current_api_user.is_moderator,
    )

    db.session.add(comment)
    db.session.commit()

    status = 201 if comment.is_approved else 202  # 202 = Accepted (pending approval)
    return jsonify(comment_schema.dump(comment)), status


# ============================================================
# TAGS ENDPOINT
# ============================================================

@api_bp.route('/tags', methods=['GET'])
def get_tags():
    """GET /api/v1/tags — List all tags with post counts."""
    tags = db.session.scalars(sa.select(Tag).order_by(Tag.name)).all()
    return jsonify({'tags': tag_list_schema.dump(tags)}), 200


# ============================================================
# USER PROFILE ENDPOINT
# ============================================================

@api_bp.route('/users/<string:username>', methods=['GET'])
def get_user(username):
    """GET /api/v1/users/<username> — Get a user's public profile."""
    user = db.session.scalar(sa.select(User).where(User.username == username))

    if user is None:
        return jsonify({'error': 'Not Found'}), 404

    return jsonify(user_schema.dump(user)), 200


# ============================================================
# API HEALTH CHECK
# ============================================================

@api_bp.route('/health', methods=['GET'])
def health():
    """GET /api/v1/health — Health check endpoint for monitoring."""
    try:
        db.session.execute(sa.text('SELECT 1'))
        db_status = 'ok'
    except Exception:
        db_status = 'error'

    return jsonify({
        'status': 'ok' if db_status == 'ok' else 'degraded',
        'database': db_status,
        'version': '1.0.0',
    }), 200
