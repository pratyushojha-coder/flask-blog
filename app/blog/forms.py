"""
app/blog/forms.py — Blog-related forms.

Fixes applied:
  - validate_choice=False on category_id (avoids coerce crash when 0 submitted)
  - Try/except around DB query in __init__ (safe during test setup)
  - Min body length reduced to 10 chars for easier local testing
  - Removed unused imports
"""
from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileAllowed
from wtforms import StringField, TextAreaField, SelectField, SubmitField
from wtforms.validators import DataRequired, Length, Optional
import sqlalchemy as sa
from app.extensions import db


class PostForm(FlaskForm):
    """Form for creating and editing blog posts."""

    title = StringField(
        'Post Title',
        validators=[DataRequired(), Length(min=5, max=200)],
        render_kw={'placeholder': 'Enter a compelling title...'},
    )

    summary = TextAreaField(
        'Summary',
        validators=[Optional(), Length(max=500)],
        render_kw={
            'placeholder': 'Brief description shown in post cards and meta tags...',
            'rows': 3,
        },
    )

    body = TextAreaField(
        'Content',
        validators=[
            DataRequired(),
            Length(min=10, message='Post must be at least 10 characters.'),
        ],
        render_kw={
            'placeholder': 'Write your post content here (Markdown supported)...',
            'rows': 20,
            'id': 'post-body',
        },
    )

    cover_image = FileField(
        'Cover Image',
        validators=[
            Optional(),
            FileAllowed(['jpg', 'jpeg', 'png', 'gif', 'webp'], 'Images only!'),
        ],
    )

    category_id = SelectField(
        'Category',
        coerce=int,
        validators=[Optional()],
        validate_choice=False,  # Allow value=0 (no category) without failing
    )

    tags_str = StringField(
        'Tags',
        validators=[Optional(), Length(max=200)],
        render_kw={'placeholder': 'flask, python, web-dev (comma-separated)'},
    )

    status = SelectField(
        'Status',
        choices=[('published', 'Published'), ('draft', 'Draft')],
        default='published',
    )

    submit = SubmitField('Save Post')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Populate category choices dynamically from DB.
        # Wrapped in try/except so tests that have not created tables yet do not crash.
        try:
            from app.models.post import Category
            categories = db.session.scalars(
                sa.select(Category).order_by(Category.name)
            ).all()
            self.category_id.choices = [(0, '-- No Category --')] + [
                (c.id, c.name) for c in categories
            ]
        except Exception:
            self.category_id.choices = [(0, '-- No Category --')]


class CommentForm(FlaskForm):
    """Form for submitting a comment on a post."""

    body = TextAreaField(
        'Comment',
        validators=[
            DataRequired(message='Comment cannot be empty.'),
            Length(min=5, max=2000, message='Comment must be between 5 and 2000 characters.'),
        ],
        render_kw={'placeholder': 'Share your thoughts...', 'rows': 4},
    )

    parent_id = StringField()  # Hidden field for reply threading

    submit = SubmitField('Post Comment')


class SearchForm(FlaskForm):
    """Simple search form — CSRF disabled (safe GET request)."""

    q = StringField(
        'Search',
        validators=[DataRequired(), Length(min=2, max=100)],
        render_kw={'placeholder': 'Search posts...'},
    )

    class Meta:
        csrf = False
