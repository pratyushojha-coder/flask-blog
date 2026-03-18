"""
tests/test_models.py — Unit tests for model logic.

These tests exercise Python-level business logic in models
without going through HTTP (faster and more focused).
"""
import pytest
from datetime import datetime, timezone
from app.models.user import User
from app.models.post import Post, Category, Tag
from app.models.comment import Comment


class TestUserModel:
    """Unit tests for the User model."""

    def test_password_hashing(self, db):
        """set_password hashes; check_password verifies."""
        user = User(username='u', email='u@test.com', role='user')
        user.set_password('mysecretpassword')

        # Hash is not the plain text
        assert user.password_hash != 'mysecretpassword'
        # Correct password verifies
        assert user.check_password('mysecretpassword') is True
        # Wrong password fails
        assert user.check_password('wrongpassword') is False

    def test_password_hash_is_salted(self, db):
        """Two users with the same password have different hashes (bcrypt uses random salt)."""
        u1 = User(username='u1', email='u1@test.com', role='user')
        u2 = User(username='u2', email='u2@test.com', role='user')
        u1.set_password('samepassword')
        u2.set_password('samepassword')
        assert u1.password_hash != u2.password_hash

    def test_generate_and_verify_token(self, app, db):
        """Tokens can be generated and verified."""
        with app.app_context():
            user = User(username='u', email='u@test.com', role='user')
            user.set_password('pass')
            db.session.add(user)
            db.session.commit()

            token = user.generate_token(salt='email-confirm')
            verified = User.verify_token(token, salt='email-confirm')
            assert verified is not None
            assert verified.id == user.id

    def test_token_wrong_salt_fails(self, app, db):
        """A token generated with one salt cannot be used with a different salt."""
        with app.app_context():
            user = User(username='u', email='u@test.com', role='user')
            user.set_password('pass')
            db.session.add(user)
            db.session.commit()

            token = user.generate_token(salt='email-confirm')
            # Try to use email-confirm token as a password-reset token
            result = User.verify_token(token, salt='password-reset')
            assert result is None

    def test_role_properties(self, db):
        """Role properties return correct boolean values."""
        admin = User(username='a', email='a@test.com', role='admin')
        mod = User(username='m', email='m@test.com', role='moderator')
        author = User(username='au', email='au@test.com', role='author')
        user = User(username='u', email='u@test.com', role='user')

        assert admin.is_admin is True
        assert admin.is_moderator is True
        assert admin.is_author is True

        assert mod.is_admin is False
        assert mod.is_moderator is True

        assert author.is_author is True
        assert author.is_moderator is False

        assert user.is_admin is False
        assert user.is_moderator is False
        assert user.is_author is False

    def test_avatar_url_gravatar_fallback(self, db):
        """User without avatar gets a Gravatar URL."""
        user = User(username='u', email='user@test.com', role='user')
        url = user.avatar_url
        assert 'gravatar.com' in url
        assert 'identicon' in url


class TestPostModel:
    """Unit tests for the Post model."""

    def test_generate_unique_slug(self, db):
        """Slug is generated from title."""
        slug = Post.generate_unique_slug('Hello World')
        assert slug == 'hello-world'

    def test_generate_unique_slug_deduplication(self, db, author_user):
        """Duplicate slugs get a numeric suffix."""
        from app.extensions import db as _db

        post1 = Post(title='Test Post', slug='test-post',
                     body='Body', author=author_user, status='draft')
        _db.session.add(post1)
        _db.session.commit()

        slug2 = Post.generate_unique_slug('Test Post')
        assert slug2 == 'test-post-2'

    def test_reading_time_minimum_one(self, db, author_user):
        """Reading time is at least 1 minute even for short posts."""
        post = Post(title='T', slug='t', body='Short.', author=author_user, status='draft')
        assert post.reading_time >= 1

    def test_reading_time_calculation(self, db, author_user):
        """Reading time is approximately word_count / 200."""
        # 400 words → 2 minutes
        body = ' '.join(['word'] * 400)
        post = Post(title='T', slug='t', body=body, author=author_user, status='draft')
        assert post.reading_time == 2

    def test_publish_sets_status_and_timestamp(self, db, author_user):
        """Calling publish() sets status to 'published' and published_at to now."""
        from app.extensions import db as _db
        post = Post(title='T', slug='t', body='B', author=author_user, status='draft')
        _db.session.add(post)
        _db.session.commit()

        assert post.published_at is None
        post.publish()
        assert post.status == 'published'
        assert post.published_at is not None

    def test_is_published_property(self, db, author_user):
        """is_published returns True only for published status."""
        post = Post(title='T', slug='t', body='B', author=author_user, status='draft')
        assert post.is_published is False
        post.status = 'published'
        assert post.is_published is True

    def test_can_edit_post_ownership(self, db, make_user, author_user):
        """can_edit_post checks ownership correctly."""
        from app.extensions import db as _db
        other_user = make_user(username='other', email='other@test.com')
        post = Post(title='T', slug='t', body='B', author=author_user, status='draft')
        _db.session.add(post)
        _db.session.commit()

        assert author_user.can_edit_post(post) is True
        assert other_user.can_edit_post(post) is False

    def test_admin_can_edit_any_post(self, db, make_user, author_user):
        """Admin users can edit any post."""
        from app.extensions import db as _db
        admin = make_user(username='adm', email='adm@test.com', role='admin')
        post = Post(title='T', slug='t', body='B', author=author_user, status='draft')
        _db.session.add(post)
        _db.session.commit()

        assert admin.can_edit_post(post) is True


class TestCategoryModel:
    """Unit tests for Category."""

    def test_category_hierarchy(self, db):
        """Parent-child category relationship works."""
        from app.extensions import db as _db
        parent = Category(name='Technology', slug='technology')
        _db.session.add(parent)
        _db.session.flush()

        child = Category(name='Python', slug='python', parent=parent)
        _db.session.add(child)
        _db.session.commit()

        assert child.parent.name == 'Technology'
        assert parent.children[0].name == 'Python'


class TestCommentModel:
    """Unit tests for Comment."""

    def test_comment_is_reply(self, db, author_user):
        """Comments with parent_id are replies; top-level have is_reply=False."""
        from app.extensions import db as _db
        post = Post(title='T', slug='t', body='B', author=author_user, status='published')
        _db.session.add(post)
        _db.session.flush()

        parent_comment = Comment(body='Parent', author=author_user, post=post,
                                  is_approved=True)
        _db.session.add(parent_comment)
        _db.session.flush()

        reply = Comment(body='Reply', author=author_user, post=post,
                        parent_id=parent_comment.id, is_approved=True)
        _db.session.add(reply)
        _db.session.commit()

        assert parent_comment.is_reply is False
        assert reply.is_reply is True

    def test_approve_and_reject(self, db, author_user):
        """approve() and reject() toggle is_approved."""
        from app.extensions import db as _db
        post = Post(title='T', slug='t', body='B', author=author_user, status='published')
        comment = Comment(body='Test comment', author=author_user, post=post,
                          is_approved=False)
        _db.session.add_all([post, comment])
        _db.session.commit()

        comment.approve()
        assert comment.is_approved is True

        comment.reject()
        assert comment.is_approved is False
