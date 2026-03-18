"""
app/models/__init__.py — Re-export all models.

Importing from this package makes Flask-Migrate aware of all models,
ensuring they are included in migration scripts.

Usage:
    from app.models import User, Post, Category, Tag, Comment
"""
from app.models.user import User
from app.models.post import Post, Category, Tag, post_tags
from app.models.comment import Comment

__all__ = ['User', 'Post', 'Category', 'Tag', 'post_tags', 'Comment']
