"""
tests/test_api.py — Tests for the REST API endpoints.

All API endpoints are under /api/v1/ prefix.
Authentication uses Bearer tokens (base64-encoded email for tests).
"""
import pytest
import base64
import json
import sqlalchemy as sa
from app.models.post import Post


def make_token(email: str) -> str:
    """Generate a simple Bearer token for test authentication."""
    return base64.b64encode(email.encode()).decode('utf-8')


class TestAPIHealth:
    def test_health_check(self, client, db):
        """GET /api/v1/health returns 200."""
        response = client.get('/api/v1/health')
        assert response.status_code == 200
        data = response.get_json()
        assert data['status'] == 'ok'


class TestAPIAuth:
    def test_get_token_valid(self, client, regular_user):
        """POST /api/v1/auth/token with valid credentials returns a token."""
        response = client.post('/api/v1/auth/token',
            data=json.dumps({'email': regular_user.email, 'password': 'password123'}),
            content_type='application/json',
        )
        assert response.status_code == 200
        data = response.get_json()
        assert 'token' in data

    def test_get_token_invalid(self, client, regular_user):
        """Wrong credentials return 401."""
        response = client.post('/api/v1/auth/token',
            data=json.dumps({'email': regular_user.email, 'password': 'wrong'}),
            content_type='application/json',
        )
        assert response.status_code == 401


class TestAPIPosts:
    def test_list_posts(self, client, published_post):
        """GET /api/v1/posts returns published posts."""
        response = client.get('/api/v1/posts')
        assert response.status_code == 200
        data = response.get_json()
        assert 'posts' in data
        assert 'pagination' in data
        assert len(data['posts']) >= 1

    def test_get_post_by_slug(self, client, published_post):
        """GET /api/v1/posts/<slug> returns post detail."""
        response = client.get(f'/api/v1/posts/{published_post.slug}')
        assert response.status_code == 200
        data = response.get_json()
        assert data['slug'] == published_post.slug
        assert data['title'] == published_post.title

    def test_get_post_not_found(self, client, db):
        """GET /api/v1/posts/nonexistent returns 404 JSON."""
        response = client.get('/api/v1/posts/nonexistent-slug')
        assert response.status_code == 404
        data = response.get_json()
        assert 'error' in data

    def test_create_post_authenticated(self, client, author_user, db):
        """POST /api/v1/posts with valid token creates a post."""
        token = make_token(author_user.email)
        response = client.post('/api/v1/posts',
            data=json.dumps({
                'title': 'API Created Post',
                'body': 'This post was created via the REST API endpoint.',
                'status': 'draft',
            }),
            content_type='application/json',
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 201
        data = response.get_json()
        assert data['title'] == 'API Created Post'
        assert data['slug'] == 'api-created-post'

    def test_create_post_unauthenticated(self, client, db):
        """POST /api/v1/posts without token returns 401."""
        response = client.post('/api/v1/posts',
            data=json.dumps({'title': 'Test', 'body': 'Body'}),
            content_type='application/json',
        )
        assert response.status_code == 401

    def test_create_post_validation_error(self, client, author_user):
        """POST /api/v1/posts with invalid data returns 422."""
        token = make_token(author_user.email)
        response = client.post('/api/v1/posts',
            data=json.dumps({'title': 'Ti', 'body': 'short'}),  # Too short
            content_type='application/json',
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 422

    def test_patch_post(self, client, author_user, published_post, db):
        """PATCH /api/v1/posts/<slug> updates specific fields."""
        token = make_token(author_user.email)
        response = client.patch(f'/api/v1/posts/{published_post.slug}',
            data=json.dumps({'summary': 'Updated via API'}),
            content_type='application/json',
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 200
        db.session.refresh(published_post)
        assert published_post.summary == 'Updated via API'

    def test_delete_post(self, client, author_user, published_post, db):
        """DELETE /api/v1/posts/<slug> removes the post, returns 204."""
        slug = published_post.slug
        token = make_token(author_user.email)
        response = client.delete(f'/api/v1/posts/{slug}',
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 204
        assert response.data == b''  # 204 has no body
        post = db.session.scalar(sa.select(Post).where(Post.slug == slug))
        assert post is None

    def test_delete_post_forbidden(self, client, regular_user, published_post):
        """DELETE by non-owner returns 403."""
        token = make_token(regular_user.email)
        response = client.delete(f'/api/v1/posts/{published_post.slug}',
            headers={'Authorization': f'Bearer {token}'},
        )
        assert response.status_code == 403


class TestAPIComments:
    def test_get_comments(self, client, published_post, db):
        """GET /api/v1/posts/<slug>/comments returns approved comments."""
        response = client.get(f'/api/v1/posts/{published_post.slug}/comments')
        assert response.status_code == 200
        data = response.get_json()
        assert 'comments' in data

    def test_add_comment_authenticated(self, client, regular_user, published_post, db):
        """Authenticated user can add a comment via API."""
        token = make_token(regular_user.email)
        response = client.post(
            f'/api/v1/posts/{published_post.slug}/comments',
            data=json.dumps({'body': 'Great post, very informative!'}),
            content_type='application/json',
            headers={'Authorization': f'Bearer {token}'},
        )
        # 202 Accepted (pending approval) for regular users
        assert response.status_code in (201, 202)


class TestAPITags:
    def test_list_tags(self, client, db):
        """GET /api/v1/tags returns all tags."""
        response = client.get('/api/v1/tags')
        assert response.status_code == 200
        data = response.get_json()
        assert 'tags' in data


class TestAPIUsers:
    def test_get_user(self, client, regular_user):
        """GET /api/v1/users/<username> returns user profile."""
        response = client.get(f'/api/v1/users/{regular_user.username}')
        assert response.status_code == 200
        data = response.get_json()
        assert data['username'] == regular_user.username
        # Email should NOT be in the public profile response
        assert 'email' not in data

    def test_get_nonexistent_user(self, client, db):
        """Non-existent username returns 404 JSON."""
        response = client.get('/api/v1/users/nobody')
        assert response.status_code == 404
