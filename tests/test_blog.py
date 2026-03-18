"""
tests/test_blog.py — Tests for blog routes.

Tests cover:
  - Post listing (index, pagination)
  - Post detail (published vs draft visibility)
  - Post creation (authentication, validation)
  - Post editing (ownership check)
  - Post deletion (ownership check)
  - Comment submission and moderation
  - Search functionality
  - Category and tag pages
"""
import pytest
import sqlalchemy as sa
from app.extensions import db
from app.models.post import Post, Category, Tag
from app.models.comment import Comment


class TestIndex:
    """Tests for GET / (blog homepage)."""

    def test_index_renders(self, client, db):
        """Homepage renders without any posts."""
        response = client.get('/')
        assert response.status_code == 200

    def test_index_shows_published_posts(self, client, published_post):
        """Published posts appear on the homepage."""
        response = client.get('/')
        assert response.status_code == 200
        assert published_post.title.encode() in response.data

    def test_index_hides_draft_posts(self, client, draft_post):
        """Draft posts do NOT appear on the public homepage."""
        response = client.get('/')
        assert response.status_code == 200
        assert draft_post.title.encode() not in response.data

    def test_index_pagination(self, client, make_post, author_user, db):
        """Posts are paginated — page 2 should work."""
        # Create more posts than POSTS_PER_PAGE (9)
        for i in range(12):
            make_post(
                title=f'Post {i}',
                slug=f'post-{i}',
                author=author_user,
                status='published',
            )
        response = client.get('/?page=2')
        assert response.status_code == 200

    def test_index_invalid_page_returns_empty(self, client, db):
        """Requesting page 999 with no posts returns an empty page, not an error."""
        response = client.get('/?page=999')
        # error_out=False means SQLAlchemy returns empty rather than 404
        assert response.status_code == 200


class TestPostDetail:
    """Tests for GET /post/<slug>."""

    def test_published_post_accessible(self, client, published_post):
        """Any visitor can view a published post."""
        response = client.get(f'/post/{published_post.slug}')
        assert response.status_code == 200
        assert published_post.title.encode() in response.data

    def test_draft_post_hidden_from_anonymous(self, client, draft_post):
        """Anonymous users get 404 when accessing a draft post."""
        response = client.get(f'/post/{draft_post.slug}')
        assert response.status_code == 404

    def test_draft_post_visible_to_author(self, author_client, draft_post):
        """The post author can view their own draft."""
        response = author_client.get(f'/post/{draft_post.slug}')
        assert response.status_code == 200

    def test_view_counter_increments(self, client, published_post, db):
        """Viewing a post increments its view counter."""
        initial_views = published_post.views
        client.get(f'/post/{published_post.slug}')
        db.session.refresh(published_post)
        assert published_post.views == initial_views + 1

    def test_nonexistent_post_returns_404(self, client, db):
        """A non-existent slug returns 404."""
        response = client.get('/post/slug-that-does-not-exist')
        assert response.status_code == 404


class TestCreatePost:
    """Tests for GET/POST /post/new."""

    def test_create_post_requires_login(self, client):
        """Unauthenticated users are redirected to login."""
        response = client.get('/post/new')
        assert response.status_code == 302
        assert '/auth/login' in response.location

    def test_create_post_requires_author_role(self, auth_client):
        """Regular users (role='user') cannot create posts."""
        response = auth_client.get('/post/new', follow_redirects=True)
        # Should redirect with a warning flash (not 403, just redirect)
        assert response.status_code == 200
        assert b'author privileges' in response.data

    def test_create_post_renders_for_author(self, author_client):
        """Authors can access the create post form."""
        response = author_client.get('/post/new')
        assert response.status_code == 200
        assert b'Post title' in response.data or b'title' in response.data.lower()

    def test_create_post_valid(self, author_client, db):
        """Submitting a valid post creates it and redirects to the post."""
        response = author_client.post('/post/new', data={
            'title': 'My New Test Post',
            'body': 'This is the body of my new test post. It is long enough to be valid.',
            'status': 'published',
            'tags_str': 'flask, python',
            'category_id': '0',
        }, follow_redirects=True)

        assert response.status_code == 200
        # Post should now exist in the database
        post = db.session.scalar(sa.select(Post).where(Post.title == 'My New Test Post'))
        assert post is not None
        assert post.status == 'published'

    def test_create_post_slug_generated(self, author_client, db):
        """Slug is auto-generated from title."""
        author_client.post('/post/new', data={
            'title': 'Flask Is Awesome Today',
            'body': 'Body content that is long enough to pass validation rules.',
            'status': 'draft',
            'tags_str': '',
            'category_id': '0',
        })
        post = db.session.scalar(
            sa.select(Post).where(Post.title == 'Flask Is Awesome Today')
        )
        assert post is not None
        assert post.slug == 'flask-is-awesome-today'

    def test_create_post_empty_title_fails(self, author_client, db):
        """Post with empty title fails validation and is not saved."""
        author_client.post('/post/new', data={
            'title': '',
            'body': 'Some body content that is long enough.',
            'status': 'draft',
        })
        post = db.session.scalar(sa.select(Post).where(Post.body.contains('Some body content')))
        assert post is None


class TestEditPost:
    """Tests for GET/POST /post/<slug>/edit."""

    def test_edit_own_post(self, author_client, published_post, db):
        """An author can edit their own post."""
        response = author_client.post(
            f'/post/{published_post.slug}/edit',
            data={
                'title': 'Updated Title',
                'body': 'Updated body content that is long enough to pass validation.',
                'status': 'published',
                'tags_str': '',
                'category_id': '0',
            },
            follow_redirects=True,
        )
        assert response.status_code == 200
        db.session.refresh(published_post)
        assert published_post.title == 'Updated Title'

    def test_edit_other_user_post_forbidden(self, auth_client, published_post):
        """
        A regular user (auth_client) cannot edit a post by a different user (author_user).
        Should return 403 Forbidden.
        """
        response = auth_client.post(
            f'/post/{published_post.slug}/edit',
            data={
                'title': 'Hacked Title',
                'body': 'This should not be saved because I do not own this post.',
                'status': 'published',
            },
        )
        assert response.status_code == 403

    def test_admin_can_edit_any_post(self, admin_client, published_post, db):
        """Admin can edit any post regardless of authorship."""
        response = admin_client.post(
            f'/post/{published_post.slug}/edit',
            data={
                'title': 'Admin Edited Title',
                'body': 'Admin edited the body of this post here for testing.',
                'status': 'published',
                'tags_str': '',
                'category_id': '0',
            },
            follow_redirects=True,
        )
        assert response.status_code == 200
        db.session.refresh(published_post)
        assert published_post.title == 'Admin Edited Title'


class TestDeletePost:
    """Tests for POST /post/<slug>/delete."""

    def test_delete_own_post(self, author_client, published_post, db):
        """Author can delete their own post."""
        slug = published_post.slug
        response = author_client.post(
            f'/post/{slug}/delete',
            follow_redirects=True,
        )
        assert response.status_code == 200
        # Post should no longer exist
        post = db.session.scalar(sa.select(Post).where(Post.slug == slug))
        assert post is None

    def test_delete_other_user_post_forbidden(self, auth_client, published_post):
        """Regular user cannot delete another user's post."""
        response = auth_client.post(f'/post/{published_post.slug}/delete')
        assert response.status_code == 403

    def test_delete_requires_post_method(self, author_client, published_post):
        """DELETE is only allowed via POST, not GET."""
        response = author_client.get(f'/post/{published_post.slug}/delete')
        assert response.status_code == 405  # Method Not Allowed


class TestComments:
    """Tests for comment submission and management."""

    def test_add_comment_requires_login(self, client, published_post):
        """Anonymous users cannot submit comments."""
        response = client.post(
            f'/post/{published_post.slug}/comment',
            data={'body': 'A comment from an anonymous user'},
        )
        assert response.status_code == 302  # Redirect to login

    def test_add_comment_logged_in(self, auth_client, published_post, db):
        """Logged-in user can submit a comment (goes to moderation queue)."""
        auth_client.post(
            f'/post/{published_post.slug}/comment',
            data={'body': 'This is a well-formed test comment.'},
        )
        comment = db.session.scalar(
            sa.select(Comment).where(Comment.body == 'This is a well-formed test comment.')
        )
        assert comment is not None
        # Regular users' comments require moderation
        assert comment.is_approved is False

    def test_moderator_comment_auto_approved(self, admin_client, published_post, db):
        """Comments by moderators are automatically approved."""
        admin_client.post(
            f'/post/{published_post.slug}/comment',
            data={'body': 'Moderator comment auto-approved.'},
        )
        comment = db.session.scalar(
            sa.select(Comment).where(Comment.body == 'Moderator comment auto-approved.')
        )
        assert comment is not None
        assert comment.is_approved is True

    def test_short_comment_rejected(self, auth_client, published_post, db):
        """Comments shorter than 5 characters are rejected."""
        auth_client.post(
            f'/post/{published_post.slug}/comment',
            data={'body': 'hi'},  # Too short
        )
        count = db.session.scalar(sa.select(sa.func.count(Comment.id))) or 0
        assert count == 0


class TestSearch:
    """Tests for the search endpoint."""

    def test_search_page_renders(self, client, db):
        """Search page renders without a query."""
        response = client.get('/search')
        assert response.status_code == 200

    def test_search_finds_post_by_title(self, client, published_post):
        """Search returns posts matching the query in the title."""
        # Search for a word from the post's title
        search_word = published_post.title.split()[0]
        response = client.get(f'/search?q={search_word}')
        assert response.status_code == 200
        assert published_post.title.encode() in response.data

    def test_search_no_results(self, client, db):
        """Search with no matches shows an appropriate message."""
        response = client.get('/search?q=xyznotfoundever999')
        assert response.status_code == 200
        assert b'No results' in response.data

    def test_search_excludes_drafts(self, client, draft_post):
        """Search results never include draft posts."""
        search_word = draft_post.title.split()[0]
        response = client.get(f'/search?q={search_word}')
        assert response.status_code == 200
        assert draft_post.title.encode() not in response.data


class TestCategoryAndTag:
    """Tests for taxonomy pages."""

    def test_category_page(self, client, db, published_post, make_post, author_user):
        """Category page shows posts in that category."""
        # Create a category and assign the post to it
        cat = Category(name='Python', slug='python')
        db.session.add(cat)
        db.session.flush()
        published_post.category = cat
        db.session.commit()

        response = client.get('/category/python')
        assert response.status_code == 200
        assert published_post.title.encode() in response.data

    def test_category_404(self, client, db):
        """Non-existent category slug returns 404."""
        response = client.get('/category/nonexistent-category')
        assert response.status_code == 404

    def test_tag_page(self, client, db, published_post):
        """Tag page shows posts with that tag."""
        tag = Tag(name='Flask', slug='flask')
        db.session.add(tag)
        published_post.tags.append(tag)
        db.session.commit()

        response = client.get('/tag/flask')
        assert response.status_code == 200
        assert published_post.title.encode() in response.data

    def test_tag_404(self, client, db):
        """Non-existent tag returns 404."""
        response = client.get('/tag/nonexistent-tag')
        assert response.status_code == 404


class TestMyPosts:
    """Tests for the author's post dashboard."""

    def test_my_posts_requires_login(self, client):
        """Unauthenticated users are redirected."""
        response = client.get('/my-posts')
        assert response.status_code == 302

    def test_my_posts_shows_own_posts(self, author_client, published_post):
        """Author sees their own posts in the dashboard."""
        response = author_client.get('/my-posts')
        assert response.status_code == 200
        assert published_post.title.encode() in response.data

    def test_my_posts_shows_all_statuses(self, author_client, published_post, draft_post):
        """Dashboard shows both published and draft posts."""
        response = author_client.get('/my-posts')
        assert published_post.title.encode() in response.data
        assert draft_post.title.encode() in response.data
