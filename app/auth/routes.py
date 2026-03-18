"""
app/auth/routes.py — Authentication route handlers.

Concepts demonstrated:
  - @login_required decorator (protect routes from unauthenticated access)
  - login_user() / logout_user() (Flask-Login session management)
  - Post-Redirect-Get pattern (flash then redirect after POST)
  - url_parse validation (prevent open redirect attacks)
  - Email verification workflow
  - Password reset workflow
  - Rate limiting on sensitive endpoints
  - File upload handling
  - current_user proxy usage
"""
import sqlalchemy as sa
from urllib.parse import urlparse
from flask import render_template, redirect, url_for, flash, request, abort
from flask_login import login_user, logout_user, login_required, current_user

from app.auth import auth_bp
from app.auth.forms import (
    RegistrationForm, LoginForm, RequestPasswordResetForm,
    ResetPasswordForm, EditProfileForm, ChangePasswordForm
)
from app.auth.utils import (
    send_verification_email, send_password_reset_email,
    save_avatar
)
from app.models.user import User
from app.extensions import db, limiter


# ============================================================
# REGISTRATION
# ============================================================

@auth_bp.route('/register', methods=['GET', 'POST'])
@limiter.limit('5 per hour')  # Prevent automated registrations
def register():
    """
    User registration.

    GET: Display the registration form.
    POST: Validate form data, create user, send verification email, redirect.
    """
    # If user is already logged in, no point in showing registration
    if current_user.is_authenticated:
        return redirect(url_for('blog.index'))

    form = RegistrationForm()

    if form.validate_on_submit():
        # Create user object — password is hashed inside set_password()
        user = User(
            username=form.username.data,
            email=form.email.data.lower(),  # Normalize email to lowercase
            role='author',  # All new users can write posts on this platform
        )
        user.set_password(form.password.data)

        db.session.add(user)
        db.session.commit()

        # Send email verification (would be async with Celery in production)
        try:
            send_verification_email(user)
            flash(
                'Account created! Please check your email to verify your address.',
                'success'
            )
        except Exception:
            # Don't fail registration if email fails — log it
            flash(
                'Account created! Email verification is temporarily unavailable.',
                'warning'
            )

        return redirect(url_for('auth.login'))

    return render_template('auth/register.html', form=form, title='Create Account')


# ============================================================
# EMAIL VERIFICATION
# ============================================================

@auth_bp.route('/verify-email/<token>')
def verify_email(token):
    """
    Verify user email using the signed token from the verification email.

    The token encodes the user ID and expires after 24 hours.
    itsdangerous validates the signature and expiry automatically.
    """
    # Passing the current user allows skipping if already verified
    if current_user.is_authenticated and current_user.email_confirmed:
        return redirect(url_for('blog.index'))

    user = User.verify_token(token, salt='email-confirm', expires_sec=86400)

    if user is None:
        flash('The verification link is invalid or has expired.', 'danger')
        return redirect(url_for('auth.login'))

    user.email_confirmed = True
    db.session.commit()

    flash('Email verified! You can now log in.', 'success')
    return redirect(url_for('auth.login'))


@auth_bp.route('/resend-verification')
@login_required
def resend_verification():
    """Resend the email verification link."""
    if current_user.email_confirmed:
        flash('Your email is already verified.', 'info')
        return redirect(url_for('blog.index'))

    try:
        send_verification_email(current_user)
        flash('A new verification email has been sent.', 'success')
    except Exception:
        flash('Could not send email. Please try again later.', 'danger')

    return redirect(url_for('auth.profile'))


# ============================================================
# LOGIN / LOGOUT
# ============================================================

@auth_bp.route('/login', methods=['GET', 'POST'])
@limiter.limit('10 per minute')  # Prevent brute force attacks
def login():
    """
    User login.

    Key security considerations:
      1. Rate limiting prevents brute force
      2. "next" URL validation prevents open redirects
      3. We give the same error for wrong email AND wrong password
         (don't reveal whether the email exists)
    """
    if current_user.is_authenticated:
        return redirect(url_for('blog.index'))

    form = LoginForm()

    if form.validate_on_submit():
        user = db.session.scalar(
            sa.select(User).where(User.email == form.email.data.lower())
        )

        # Deliberately vague error — don't reveal if email exists
        if user is None or not user.check_password(form.password.data):
            flash('Invalid email or password.', 'danger')
            return render_template('auth/login.html', form=form, title='Sign In')

        if not user.is_active:
            flash('This account has been suspended. Please contact support.', 'danger')
            return render_template('auth/login.html', form=form, title='Sign In')

        # login_user() stores user ID in session
        # remember=True sets a persistent cookie (REMEMBER_COOKIE_DURATION)
        login_user(user, remember=form.remember_me.data)
        user.update_last_seen()

        # Safe redirect: validate "next" to prevent open redirect attacks.
        # urlparse().netloc checks if it's an external URL (attacker's site).
        next_page = request.args.get('next')
        if not next_page or urlparse(next_page).netloc != '':
            next_page = url_for('blog.index')

        flash(f'Welcome back, {user.username}!', 'success')
        return redirect(next_page)

    return render_template('auth/login.html', form=form, title='Sign In')


@auth_bp.route('/logout')
@login_required
def logout():
    """
    Log out the current user.

    logout_user() removes the user from the session and clears the remember-me cookie.
    Always redirect after logout (POST-Redirect-Get).
    """
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('blog.index'))


# ============================================================
# PASSWORD RESET
# ============================================================

@auth_bp.route('/reset-password', methods=['GET', 'POST'])
@limiter.limit('3 per hour')  # Prevent email flooding
def request_password_reset():
    """
    Step 1 of password reset: user enters their email.
    We send a reset link regardless of whether the email exists
    (security: don't reveal registered emails).
    """
    if current_user.is_authenticated:
        return redirect(url_for('blog.index'))

    form = RequestPasswordResetForm()

    if form.validate_on_submit():
        user = db.session.scalar(
            sa.select(User).where(User.email == form.email.data.lower())
        )

        if user:
            try:
                send_password_reset_email(user)
            except Exception:
                pass  # Silently fail — don't reveal if email exists

        # Always show the same message (security: don't reveal if email exists)
        flash(
            'If an account with that email exists, a reset link has been sent.',
            'info'
        )
        return redirect(url_for('auth.login'))

    return render_template('auth/request_password_reset.html', form=form, title='Reset Password')


@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    """
    Step 2 of password reset: user sets a new password using the token from email.

    The token is validated by itsdangerous — it verifies the signature and
    checks that it hasn't expired (1 hour limit).
    """
    if current_user.is_authenticated:
        return redirect(url_for('blog.index'))

    user = User.verify_token(token, salt='password-reset', expires_sec=3600)

    if user is None:
        flash('The reset link is invalid or has expired.', 'danger')
        return redirect(url_for('auth.request_password_reset'))

    form = ResetPasswordForm()

    if form.validate_on_submit():
        user.set_password(form.password.data)
        db.session.commit()
        flash('Your password has been reset. Please log in.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/reset_password.html', form=form, title='New Password')


# ============================================================
# PROFILE
# ============================================================

@auth_bp.route('/profile')
@login_required
def profile():
    """View the current user's profile."""
    from app.models.post import Post as PostModel
    posts = db.session.scalars(
        sa.select(PostModel)
        .where(PostModel.author_id == current_user.id)
        .order_by(PostModel.created_at.desc())
        .limit(20)
    ).all()
    return render_template('auth/profile.html', user=current_user, posts=posts, title='My Profile')


@auth_bp.route('/user/<username>')
def public_profile(username):
    """Public profile page for any user."""
    from app.models.post import Post as PostModel
    user = db.session.scalar(sa.select(User).where(User.username == username))
    if user is None:
        abort(404)

    # Get user's published posts
    posts = db.session.scalars(
        sa.select(PostModel)
        .where(
            PostModel.author_id == user.id,
            PostModel.status == 'published',
        )
        .order_by(PostModel.published_at.desc())
        .limit(10)
    ).all()

    return render_template('auth/public_profile.html', user=user, posts=posts, title=user.username)


@auth_bp.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def edit_profile():
    """
    Edit profile information.

    Pre-populates the form with existing data (obj=current_user).
    Handles avatar upload separately from text fields.
    """
    form = EditProfileForm(current_user=current_user, obj=current_user)

    if form.validate_on_submit():
        current_user.username = form.username.data
        current_user.bio = form.bio.data
        current_user.website = form.website.data
        current_user.twitter = form.twitter.data
        current_user.github = form.github.data

        # Handle avatar upload
        avatar_file = request.files.get('avatar')
        if avatar_file and avatar_file.filename:
            try:
                new_avatar = save_avatar(avatar_file, old_filename=current_user.avatar)
                current_user.avatar = new_avatar
            except ValueError as e:
                flash(str(e), 'danger')
                return render_template('auth/edit_profile.html', form=form)

        db.session.commit()
        flash('Profile updated successfully.', 'success')
        return redirect(url_for('auth.profile'))

    return render_template('auth/edit_profile.html', form=form, title='Edit Profile')


@auth_bp.route('/profile/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    """Change password (requires current password verification)."""
    form = ChangePasswordForm()

    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            flash('Current password is incorrect.', 'danger')
            return render_template('auth/change_password.html', form=form)

        current_user.set_password(form.new_password.data)
        db.session.commit()
        flash('Password changed successfully.', 'success')
        return redirect(url_for('auth.profile'))

    return render_template('auth/change_password.html', form=form, title='Change Password')
