"""
app/auth/forms.py — Authentication forms using Flask-WTF + WTForms.

Concepts demonstrated:
  - Form class definition (inherits FlaskForm for CSRF protection)
  - Field types: StringField, PasswordField, EmailField, BooleanField, SubmitField
  - Validators: DataRequired, Email, Length, EqualTo, ValidationError
  - Custom validators (validate_<fieldname> methods)
  - Database checks in validators (username/email uniqueness)
"""
from flask_wtf import FlaskForm
from wtforms import (
    StringField, PasswordField, BooleanField, SubmitField,
    TextAreaField, URLField
)
from wtforms.validators import (
    DataRequired, Email, Length, EqualTo, Optional, URL, ValidationError
)
import sqlalchemy as sa
from app.extensions import db


class RegistrationForm(FlaskForm):
    """Form for new user registration."""

    username = StringField(
        'Username',
        validators=[
            DataRequired(message='Username is required.'),
            Length(min=3, max=64, message='Username must be between 3 and 64 characters.'),
        ],
        render_kw={'placeholder': 'Choose a username', 'autocomplete': 'username'},
    )

    email = StringField(
        'Email Address',
        validators=[
            DataRequired(message='Email is required.'),
            Email(message='Please enter a valid email address.'),
            Length(max=120),
        ],
        render_kw={'placeholder': 'you@example.com', 'autocomplete': 'email'},
    )

    password = PasswordField(
        'Password',
        validators=[
            DataRequired(message='Password is required.'),
            Length(min=8, message='Password must be at least 8 characters.'),
        ],
        render_kw={'placeholder': 'Min 8 characters', 'autocomplete': 'new-password'},
    )

    password2 = PasswordField(
        'Confirm Password',
        validators=[
            DataRequired(message='Please confirm your password.'),
            EqualTo('password', message='Passwords must match.'),
        ],
        render_kw={'placeholder': 'Repeat your password', 'autocomplete': 'new-password'},
    )

    submit = SubmitField('Create Account')

    # ---- Custom Validators (Flask-WTF calls these automatically) --------
    # Method name MUST be validate_<fieldname>
    def validate_username(self, field):
        """Check that the username is not already taken."""
        from app.models.user import User
        user = db.session.scalar(sa.select(User).where(User.username == field.data))
        if user:
            raise ValidationError('This username is already taken. Please choose another.')

    def validate_email(self, field):
        """Check that the email is not already registered."""
        from app.models.user import User
        user = db.session.scalar(sa.select(User).where(User.email == field.data.lower()))
        if user:
            raise ValidationError('An account with this email already exists.')


class LoginForm(FlaskForm):
    """Form for user login."""

    email = StringField(
        'Email Address',
        validators=[
            DataRequired(message='Please enter your email.'),
            Email(),
        ],
        render_kw={'placeholder': 'you@example.com', 'autocomplete': 'email'},
    )

    password = PasswordField(
        'Password',
        validators=[DataRequired(message='Please enter your password.')],
        render_kw={'placeholder': 'Your password', 'autocomplete': 'current-password'},
    )

    # BooleanField renders as a checkbox
    remember_me = BooleanField('Remember me for 30 days')

    submit = SubmitField('Sign In')


class RequestPasswordResetForm(FlaskForm):
    """Form to request a password reset email."""

    email = StringField(
        'Email Address',
        validators=[
            DataRequired(),
            Email(),
            Length(max=120),
        ],
        render_kw={'placeholder': 'Enter your account email'},
    )

    submit = SubmitField('Send Reset Link')


class ResetPasswordForm(FlaskForm):
    """Form to set a new password (after clicking reset link)."""

    password = PasswordField(
        'New Password',
        validators=[
            DataRequired(),
            Length(min=8, message='Password must be at least 8 characters.'),
        ],
        render_kw={'placeholder': 'New password'},
    )

    password2 = PasswordField(
        'Confirm New Password',
        validators=[
            DataRequired(),
            EqualTo('password', message='Passwords must match.'),
        ],
        render_kw={'placeholder': 'Confirm new password'},
    )

    submit = SubmitField('Reset Password')


class EditProfileForm(FlaskForm):
    """Form for editing user profile information."""

    username = StringField(
        'Username',
        validators=[DataRequired(), Length(min=3, max=64)],
    )

    bio = TextAreaField(
        'Bio',
        validators=[Optional(), Length(max=500)],
        render_kw={'placeholder': 'Tell readers about yourself...', 'rows': 4},
    )

    website = URLField(
        'Website',
        validators=[Optional(), URL(message='Please enter a valid URL.')],
        render_kw={'placeholder': 'https://yoursite.com'},
    )

    twitter = StringField(
        'Twitter Handle',
        validators=[Optional(), Length(max=100)],
        render_kw={'placeholder': '@username'},
    )

    github = StringField(
        'GitHub Username',
        validators=[Optional(), Length(max=100)],
        render_kw={'placeholder': 'username'},
    )

    submit = SubmitField('Save Changes')

    def __init__(self, current_user, *args, **kwargs):
        """Store current_user to exclude from uniqueness checks."""
        super().__init__(*args, **kwargs)
        self.current_user = current_user

    def validate_username(self, field):
        """Allow same username (for current user), reject if taken by others."""
        if field.data != self.current_user.username:
            from app.models.user import User
            user = db.session.scalar(sa.select(User).where(User.username == field.data))
            if user:
                raise ValidationError('Username already taken.')


class ChangePasswordForm(FlaskForm):
    """Form to change password (requires knowing the current one)."""

    current_password = PasswordField(
        'Current Password',
        validators=[DataRequired()],
        render_kw={'placeholder': 'Your current password'},
    )

    new_password = PasswordField(
        'New Password',
        validators=[DataRequired(), Length(min=8)],
        render_kw={'placeholder': 'New password (min 8 chars)'},
    )

    confirm_password = PasswordField(
        'Confirm New Password',
        validators=[DataRequired(), EqualTo('new_password', message='Passwords must match.')],
        render_kw={'placeholder': 'Confirm new password'},
    )

    submit = SubmitField('Change Password')
