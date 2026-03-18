"""
tests/conftest.py — pytest fixtures shared across all test modules.

Concepts demonstrated:
  - Application Factory in tests (create_app('testing'))
  - Database isolation: each test gets a clean in-memory SQLite database
  - Test client fixture
  - Authenticated client fixture (pre-logged-in user)
  - Factory fixtures for creating test data without boilerplate

The fixture scope controls how often fixtures are created:
  - 'session' — created once per entire test run (expensive setup)
  - 'module' — created once per test file
  - 'function' (default) — created fresh for EVERY test (isolation)
"""
import pytest
from app import create_app
from app.extensions import db as _db
from app.models.user import User
from app.models.post import Post, Category, Tag
from app.models.comment import Comment


@pytest.fixture(scope='session')
def app():
    """
    Create application instance for the entire test session.

    Uses 'testing' config which sets:
      - TESTING = True
      - SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'  (in-memory, fast)
      - WTF_CSRF_ENABLED = False  (can't generate CSRF tokens in tests)
      - BCRYPT_LOG_ROUNDS = 4  (fast hashing)
      - MAIL_SUPPRESS_SEND = True  (don't actually send emails)
    """
    app = create_app('testing')

    with app.app_context():
        yield app


@pytest.fixture(scope='function')
def db(app):
    """
    Provides a fresh database for each test.

    Creates all tables before the test, drops all after.
    This ensures complete isolation — no test can pollute another.
    """
    with app.app_context():
        _db.create_all()
        yield _db
        _db.session.remove()
        _db.drop_all()


@pytest.fixture(scope='function')
def client(app, db):
    """
    Flask test client.

    The test client simulates HTTP requests without a running server.
    Use it like:
      response = client.get('/blog/')
      response = client.post('/auth/login', data={'email': ..., 'password': ...})
    """
    return app.test_client()


@pytest.fixture(scope='function')
def runner(app):
    """
    CLI runner for testing custom flask commands.
    Use: runner.invoke(args=['seed-db'])
    """
    return app.test_cli_runner()


# ── MODEL FACTORIES ────────────────────────────────────────────────────
# These fixtures create model instances with sensible defaults.
# Override defaults by passing keyword arguments.

@pytest.fixture
def make_user(db):
    """Factory fixture for creating users."""
    def _make_user(
        username='testuser',
        email='test@example.com',
        password='password123',
        role='user',
        email_confirmed=True,
        is_active=True,
    ):
        user = User(
            username=username,
            email=email,
            role=role,
            email_confirmed=email_confirmed,
            is_active=is_active,
        )
        user.set_password(password)
        _db.session.add(user)
        _db.session.commit()
        return user

    return _make_user


@pytest.fixture
def make_admin(make_user):
    """Create an admin user."""
    return make_user(username='admin', email='admin@example.com', role='admin')


@pytest.fixture
def regular_user(make_user):
    """Create a regular user (role='user')."""
    return make_user()


@pytest.fixture
def author_user(make_user):
    """Create an author-role user."""
    return make_user(username='author', email='author@example.com', role='author')


@pytest.fixture
def make_post(db, author_user):
    """Factory fixture for creating posts."""
    def _make_post(
        title='Test Post',
        slug='test-post',
        body='This is the body of the test post with enough content to be valid.',
        status='published',
        author=None,
    ):
        post = Post(
            title=title,
            slug=slug,
            body=body,
            status=status,
            author=author or author_user,
        )
        if status == 'published':
            from datetime import datetime, timezone
            post.published_at = datetime.now(timezone.utc)
        _db.session.add(post)
        _db.session.commit()
        return post

    return _make_post


@pytest.fixture
def published_post(make_post):
    """A published post for use in tests."""
    return make_post(status='published')


@pytest.fixture
def draft_post(make_post):
    """A draft post for use in tests."""
    return make_post(title='Draft Post', slug='draft-post', status='draft')


@pytest.fixture
def auth_client(client, regular_user):
    """
    A test client that is already logged in as a regular user.

    Uses the test client's session to log in via the login endpoint.
    This is equivalent to a user going through the login form.
    """
    client.post('/auth/login', data={
        'email': regular_user.email,
        'password': 'password123',
    }, follow_redirects=True)
    return client


@pytest.fixture
def admin_client(client, make_admin):
    """A test client logged in as admin."""
    client.post('/auth/login', data={
        'email': make_admin.email,
        'password': 'password123',
    }, follow_redirects=True)
    return client


@pytest.fixture
def author_client(client, author_user):
    """A test client logged in as author."""
    client.post('/auth/login', data={
        'email': author_user.email,
        'password': 'password123',
    }, follow_redirects=True)
    return client
