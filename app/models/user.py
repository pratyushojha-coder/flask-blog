"""
app/models/user.py — User model.

Concepts demonstrated:
  - SQLAlchemy model definition with column types and constraints
  - UserMixin from Flask-Login (provides is_authenticated, get_id, etc.)
  - Password hashing with bcrypt (never store plain text)
  - Secure token generation with itsdangerous (for email verification, password reset)
  - Model methods as business logic
"""
import sqlalchemy as sa
import sqlalchemy.orm as so
from datetime import datetime, timezone
from flask import current_app
from flask_login import UserMixin
from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadSignature

from app.extensions import db, bcrypt, login_manager


class User(UserMixin, db.Model):
    """
    Represents a registered user.

    Roles: user, author, moderator, admin
    Every registered user defaults to 'author' and can write posts.
    Role 'moderator' gets comment auto-approval and admin panel access.
    Role 'admin' has full control.
    """
    __tablename__ = 'users'

    id: so.Mapped[int] = so.mapped_column(primary_key=True)

    username: so.Mapped[str] = so.mapped_column(
        sa.String(64), unique=True, nullable=False, index=True,
    )
    email: so.Mapped[str] = so.mapped_column(
        sa.String(120), unique=True, nullable=False, index=True,
    )

    # NEVER store plain text passwords
    password_hash: so.Mapped[str] = so.mapped_column(sa.String(255), nullable=False)

    # Role: 'user', 'author', 'moderator', 'admin'
    role: so.Mapped[str] = so.mapped_column(sa.String(20), nullable=False, default='author')

    # Profile
    bio: so.Mapped[str] = so.mapped_column(sa.Text, nullable=True)
    avatar: so.Mapped[str] = so.mapped_column(sa.String(255), nullable=True)
    website: so.Mapped[str] = so.mapped_column(sa.String(255), nullable=True)
    twitter: so.Mapped[str] = so.mapped_column(sa.String(100), nullable=True)
    github: so.Mapped[str] = so.mapped_column(sa.String(100), nullable=True)

    is_active: so.Mapped[bool] = so.mapped_column(default=True)
    email_confirmed: so.Mapped[bool] = so.mapped_column(default=False)

    created_at: so.Mapped[datetime] = so.mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    last_seen: so.Mapped[datetime] = so.mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    posts: so.Mapped[list['Post']] = so.relationship(  # noqa: F821
        'Post', back_populates='author', lazy='select',
        cascade='all, delete-orphan',
    )
    comments: so.Mapped[list['Comment']] = so.relationship(  # noqa: F821
        'Comment', back_populates='author', lazy='select',
        cascade='all, delete-orphan',
    )

    # ── Password ──────────────────────────────────────────────────────
    def set_password(self, plain_password: str) -> None:
        self.password_hash = bcrypt.generate_password_hash(plain_password).decode('utf-8')

    def check_password(self, plain_password: str) -> bool:
        return bcrypt.check_password_hash(self.password_hash, plain_password)

    # ── Tokens ────────────────────────────────────────────────────────
    def generate_token(self, salt: str, expires_sec: int = 3600) -> str:
        s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        return s.dumps(self.id, salt=salt)

    @staticmethod
    def verify_token(token: str, salt: str, expires_sec: int = 3600):
        s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
        try:
            user_id = s.loads(token, salt=salt, max_age=expires_sec)
        except (SignatureExpired, BadSignature):
            return None
        return db.session.get(User, user_id)

    # ── Role checks ───────────────────────────────────────────────────
    @property
    def is_admin(self) -> bool:
        return self.role == 'admin'

    @property
    def is_moderator(self) -> bool:
        return self.role in ('admin', 'moderator')

    @property
    def is_author(self) -> bool:
        """
        Every authenticated user can write posts.
        Only explicitly suspended (is_active=False) users are blocked.
        Role 'user' is kept for legacy compatibility but treated same as 'author'.
        """
        return self.is_active  # All active users can author posts

    def can_edit_post(self, post) -> bool:
        return self.is_admin or self.is_moderator or post.author_id == self.id

    def can_delete_post(self, post) -> bool:
        return self.is_admin or post.author_id == self.id

    # ── Flask-Login ───────────────────────────────────────────────────
    def get_id(self) -> str:
        return str(self.id)

    def update_last_seen(self):
        self.last_seen = datetime.now(timezone.utc)
        db.session.commit()

    @property
    def avatar_url(self) -> str:
        if self.avatar:
            return f'/static/uploads/avatars/{self.avatar}'
        import hashlib
        email_hash = hashlib.md5(self.email.lower().encode()).hexdigest()
        return f'https://www.gravatar.com/avatar/{email_hash}?d=identicon&s=150'

    def __repr__(self) -> str:
        return f'<User {self.username!r} role={self.role!r}>'


@login_manager.user_loader
def load_user(user_id: str):
    """
    Called by Flask-Login on EVERY request to load current_user from the session.
    Returns the User object or None if the ID is invalid.
    """
    return db.session.get(User, int(user_id))
