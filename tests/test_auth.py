"""
tests/test_auth.py — Tests for authentication routes.

Test categories:
  - Registration (valid, duplicate username/email, weak password)
  - Login (valid credentials, invalid credentials, inactive user)
  - Logout
  - Email verification tokens
  - Password reset flow
  - Profile editing

Each test follows the Arrange-Act-Assert (AAA) pattern:
  1. Arrange: Set up data (fixtures do most of this)
  2. Act: Make the HTTP request
  3. Assert: Check the response status, content, or database state
"""
import pytest
import sqlalchemy as sa
from app.extensions import db
from app.models.user import User


class TestRegistration:
    """Tests for POST /auth/register."""

    def test_register_valid_user(self, client, db):
        """New user registers with valid data — should redirect to login."""
        response = client.post('/auth/register', data={
            'username': 'newuser',
            'email': 'newuser@example.com',
            'password': 'securepassword123',
            'password2': 'securepassword123',
        }, follow_redirects=True)

        assert response.status_code == 200
        # Verify user was created in the database
        user = db.session.scalar(sa.select(User).where(User.email == 'newuser@example.com'))
        assert user is not None
        assert user.username == 'newuser'
        # Password must NOT be stored in plain text
        assert user.password_hash != 'securepassword123'
        # New users should not be email-confirmed yet
        assert user.email_confirmed is False

    def test_register_duplicate_email(self, client, regular_user):
        """Registering with an existing email should fail with a validation error."""
        response = client.post('/auth/register', data={
            'username': 'differentuser',
            'email': regular_user.email,  # Already taken
            'password': 'password123',
            'password2': 'password123',
        })

        assert response.status_code == 200  # Re-renders the form
        assert b'already exists' in response.data or b'already registered' in response.data

    def test_register_duplicate_username(self, client, regular_user):
        """Registering with a taken username should fail."""
        response = client.post('/auth/register', data={
            'username': regular_user.username,  # Already taken
            'email': 'unique@example.com',
            'password': 'password123',
            'password2': 'password123',
        })
        assert response.status_code == 200
        assert b'already taken' in response.data

    def test_register_password_mismatch(self, client, db):
        """Mismatched passwords should fail validation."""
        response = client.post('/auth/register', data={
            'username': 'newuser',
            'email': 'newuser@example.com',
            'password': 'password123',
            'password2': 'differentpassword',
        })
        assert response.status_code == 200
        # User should NOT be created in the database
        user = db.session.scalar(sa.select(User).where(User.email == 'newuser@example.com'))
        assert user is None

    def test_register_short_password(self, client, db):
        """Password shorter than 8 characters should fail."""
        response = client.post('/auth/register', data={
            'username': 'newuser',
            'email': 'newuser@example.com',
            'password': 'short',
            'password2': 'short',
        })
        assert response.status_code == 200
        user = db.session.scalar(sa.select(User).where(User.email == 'newuser@example.com'))
        assert user is None

    def test_authenticated_user_redirected_from_register(self, auth_client):
        """A logged-in user visiting /register should be redirected."""
        response = auth_client.get('/auth/register')
        # Should redirect to blog index (302), not show the register page
        assert response.status_code == 302


class TestLogin:
    """Tests for POST /auth/login."""

    def test_login_valid_credentials(self, client, regular_user):
        """Valid credentials should log in and redirect."""
        response = client.post('/auth/login', data={
            'email': regular_user.email,
            'password': 'password123',
        }, follow_redirects=True)

        assert response.status_code == 200
        # After successful login, user should be on the home page
        assert b'Welcome back' in response.data

    def test_login_wrong_password(self, client, regular_user):
        """Wrong password should fail with a generic error message."""
        response = client.post('/auth/login', data={
            'email': regular_user.email,
            'password': 'wrongpassword',
        })

        assert response.status_code == 200
        assert b'Invalid email or password' in response.data
        # SECURITY: Error must NOT reveal whether the email is correct

    def test_login_nonexistent_email(self, client, db):
        """Login with non-existent email gives same error as wrong password."""
        response = client.post('/auth/login', data={
            'email': 'notexist@example.com',
            'password': 'anypassword',
        })
        assert response.status_code == 200
        # Same error message as wrong password (don't reveal email existence)
        assert b'Invalid email or password' in response.data

    def test_login_inactive_user(self, client, make_user):
        """Suspended (is_active=False) users cannot log in."""
        inactive = make_user(
            username='inactive',
            email='inactive@example.com',
            is_active=False,
        )
        response = client.post('/auth/login', data={
            'email': inactive.email,
            'password': 'password123',
        })
        assert response.status_code == 200
        assert b'suspended' in response.data

    def test_logout(self, auth_client):
        """Logged-in user can log out."""
        response = auth_client.get('/auth/logout', follow_redirects=True)
        assert response.status_code == 200
        assert b'logged out' in response.data

    def test_login_required_redirect(self, client):
        """Unauthenticated user accessing @login_required route is redirected to login."""
        response = client.get('/my-posts')
        # Should redirect to login (302)
        assert response.status_code == 302
        # The redirect URL should include the 'next' parameter
        assert '/auth/login' in response.location


class TestEmailVerification:
    """Tests for email verification token flow."""

    def test_verify_valid_token(self, client, db):
        """A valid token verifies the user's email."""
        # Create an unconfirmed user
        user = User(username='unconfirmed', email='unconfirmed@test.com', role='user')
        user.set_password('pass123456')
        user.email_confirmed = False
        db.session.add(user)
        db.session.commit()

        # Generate a valid token
        with client.application.app_context():
            token = user.generate_token(salt='email-confirm', expires_sec=86400)

        response = client.get(f'/auth/verify-email/{token}', follow_redirects=True)
        assert response.status_code == 200

        # Refresh user from DB
        db.session.refresh(user)
        assert user.email_confirmed is True

    def test_verify_invalid_token(self, client):
        """An invalid/tampered token should show an error."""
        response = client.get('/auth/verify-email/invalid-token-xyz', follow_redirects=True)
        assert response.status_code == 200
        assert b'invalid' in response.data.lower() or b'expired' in response.data.lower()


class TestPasswordReset:
    """Tests for the password reset flow."""

    def test_request_reset_form_renders(self, client):
        """The password reset request form should render."""
        response = client.get('/auth/reset-password')
        assert response.status_code == 200
        assert b'Reset' in response.data

    def test_reset_valid_token(self, client, regular_user, db):
        """A valid reset token allows setting a new password."""
        with client.application.app_context():
            token = regular_user.generate_token(salt='password-reset', expires_sec=3600)

        response = client.post(f'/auth/reset-password/{token}', data={
            'password': 'newpassword456',
            'password2': 'newpassword456',
        }, follow_redirects=True)

        assert response.status_code == 200
        # Verify password was actually changed
        db.session.refresh(regular_user)
        assert regular_user.check_password('newpassword456')
        assert not regular_user.check_password('password123')

    def test_reset_expired_token(self, client, regular_user):
        """An expired token should redirect to the request form."""
        with client.application.app_context():
            # Generate token with 0 second expiry (already expired)
            token = regular_user.generate_token(salt='password-reset', expires_sec=0)

        import time
        time.sleep(1)  # Ensure token is expired

        response = client.get(f'/auth/reset-password/{token}', follow_redirects=True)
        assert response.status_code == 200
        assert b'invalid' in response.data.lower() or b'expired' in response.data.lower()


class TestProfile:
    """Tests for profile viewing and editing."""

    def test_view_own_profile(self, auth_client, regular_user):
        """Authenticated user can view their own profile."""
        response = auth_client.get('/auth/profile')
        assert response.status_code == 200
        assert regular_user.username.encode() in response.data

    def test_public_profile_exists(self, client, regular_user):
        """Public profile page is accessible to anyone."""
        response = client.get(f'/auth/user/{regular_user.username}')
        assert response.status_code == 200

    def test_public_profile_404(self, client):
        """Non-existent username returns 404."""
        response = client.get('/auth/user/doesnotexist')
        assert response.status_code == 404

    def test_profile_requires_login(self, client):
        """Viewing /auth/profile requires authentication."""
        response = client.get('/auth/profile')
        assert response.status_code == 302
        assert '/auth/login' in response.location
