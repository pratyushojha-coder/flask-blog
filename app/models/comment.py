"""
app/models/comment.py — Comment model with threaded (nested) replies.

Concepts demonstrated:
  - Self-referential relationship (comment replies)
  - Moderation workflow (is_approved field)
  - Cascade behavior (deleting a comment deletes its replies)
"""
import sqlalchemy as sa
import sqlalchemy.orm as so
from datetime import datetime, timezone

from app.extensions import db


class Comment(db.Model):
    """
    A comment on a blog post.

    Threading: parent_id points to another Comment (same table).
    This creates a two-level hierarchy: top-level comments and their replies.
    For deeper nesting, you'd use an adjacency list or nested set pattern.
    """
    __tablename__ = 'comments'

    id: so.Mapped[int] = so.mapped_column(primary_key=True)

    # ---- Content --------------------------------------------------------
    body: so.Mapped[str] = so.mapped_column(sa.Text, nullable=False)

    # ---- Moderation Status ----------------------------------------------
    is_approved: so.Mapped[bool] = so.mapped_column(
        sa.Boolean,
        default=False,  # Comments require approval by default
        nullable=False,
        index=True,
    )

    # ---- Foreign Keys ---------------------------------------------------
    user_id: so.Mapped[int] = so.mapped_column(
        sa.Integer,
        sa.ForeignKey('users.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    post_id: so.Mapped[int] = so.mapped_column(
        sa.Integer,
        sa.ForeignKey('posts.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    # Self-referential FK for threading (NULL = top-level comment)
    parent_id: so.Mapped[int] = so.mapped_column(
        sa.Integer,
        sa.ForeignKey('comments.id', ondelete='CASCADE'),
        nullable=True,
        index=True,
    )

    # ---- Timestamps -----------------------------------------------------
    created_at: so.Mapped[datetime] = so.mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: so.Mapped[datetime] = so.mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # ---- Relationships --------------------------------------------------
    author: so.Mapped['User'] = so.relationship(  # noqa: F821
        'User',
        back_populates='comments',
        lazy='joined',  # Almost always need author info with comment
    )

    post: so.Mapped['Post'] = so.relationship(  # noqa: F821
        'Post',
        back_populates='comments',
        lazy='select',
    )

    # Self-referential: one comment has many replies
    parent: so.Mapped['Comment'] = so.relationship(
        'Comment',
        remote_side='Comment.id',
        back_populates='replies',
        lazy='select',
    )
    replies: so.Mapped[list['Comment']] = so.relationship(
        'Comment',
        back_populates='parent',
        lazy='select',
        cascade='all, delete-orphan',  # Deleting a comment deletes its replies
    )

    # ---- Properties -----------------------------------------------------
    @property
    def is_reply(self) -> bool:
        """True if this is a reply to another comment."""
        return self.parent_id is not None

    @property
    def approved_replies(self):
        """Only show approved replies in public views."""
        return [r for r in self.replies if r.is_approved]

    # ---- Methods --------------------------------------------------------
    def approve(self) -> None:
        self.is_approved = True

    def reject(self) -> None:
        self.is_approved = False

    def __repr__(self) -> str:
        return f'<Comment id={self.id} post_id={self.post_id} approved={self.is_approved}>'
