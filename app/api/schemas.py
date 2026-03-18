"""
app/api/schemas.py — Marshmallow schemas for API serialization/deserialization.

Concepts demonstrated:
  - Schema class definition (fields to include/exclude)
  - Nested schemas (include related model data)
  - dump_only fields (read-only, never accepted as input)
  - load_only fields (write-only, never returned in output)
  - Validation in schemas
  - many=True for serializing lists
"""
from marshmallow import Schema, fields, validate, pre_load, post_load, validates, ValidationError
import sqlalchemy as sa


class UserSchema(Schema):
    """Schema for serializing User objects in API responses."""

    # dump_only=True means these fields are only included in output (not accepted as input)
    id = fields.Int(dump_only=True)
    username = fields.Str(dump_only=True)
    bio = fields.Str(dump_only=True, allow_none=True)
    avatar_url = fields.Str(dump_only=True)
    created_at = fields.DateTime(dump_only=True, format='iso')
    post_count = fields.Method('get_post_count', dump_only=True)

    def get_post_count(self, obj):
        return len([p for p in obj.posts if p.status == 'published'])


class TagSchema(Schema):
    """Minimal tag representation."""
    id = fields.Int(dump_only=True)
    name = fields.Str()
    slug = fields.Str(dump_only=True)


class CategorySchema(Schema):
    """Category representation."""
    id = fields.Int(dump_only=True)
    name = fields.Str()
    slug = fields.Str(dump_only=True)


class PostListSchema(Schema):
    """
    Schema for post list views — minimal fields for performance.
    Avoids sending the full body (can be very large).
    """
    id = fields.Int(dump_only=True)
    title = fields.Str()
    slug = fields.Str(dump_only=True)
    summary = fields.Str(allow_none=True)
    cover_image_url = fields.Method('get_cover_url', dump_only=True)
    author = fields.Nested(UserSchema, dump_only=True)
    category = fields.Nested(CategorySchema, allow_none=True, dump_only=True)
    tags = fields.List(fields.Nested(TagSchema), dump_only=True)
    reading_time = fields.Int(dump_only=True)
    views = fields.Int(dump_only=True)
    published_at = fields.DateTime(dump_only=True, format='iso', allow_none=True)
    comment_count = fields.Int(dump_only=True)

    def get_cover_url(self, obj):
        if obj.cover_image:
            return f'/static/uploads/covers/{obj.cover_image}'
        return None


class PostDetailSchema(PostListSchema):
    """Full post schema including the body content."""
    body = fields.Str()
    status = fields.Str(dump_only=True)
    created_at = fields.DateTime(dump_only=True, format='iso')
    updated_at = fields.DateTime(dump_only=True, format='iso')
    comments = fields.List(fields.Nested(lambda: CommentSchema()), dump_only=True)

    def dump(self, obj, **kwargs):
        """Override to only include approved comments."""
        result = super().dump(obj, **kwargs)
        if 'comments' in result:
            # Filter to only approved comments
            from app.models.comment import Comment
            result['comments'] = [
                c for c in result['comments']
                if c.get('is_approved')
            ]
        return result


class CommentSchema(Schema):
    """Schema for comment serialization."""
    id = fields.Int(dump_only=True)
    body = fields.Str(validate=validate.Length(min=5, max=2000))
    author = fields.Nested(UserSchema, dump_only=True)
    post_id = fields.Int(dump_only=True)
    parent_id = fields.Int(allow_none=True)
    is_approved = fields.Bool(dump_only=True)
    created_at = fields.DateTime(dump_only=True, format='iso')
    replies = fields.List(fields.Nested(lambda: CommentSchema()), dump_only=True)


class PostCreateSchema(Schema):
    """Schema for validating post creation input."""
    title = fields.Str(required=True, validate=validate.Length(min=5, max=200))
    summary = fields.Str(validate=validate.Length(max=500), load_default=None)
    body = fields.Str(required=True, validate=validate.Length(min=50))
    status = fields.Str(
        validate=validate.OneOf(['draft', 'published']),
        load_default='draft',
    )
    category_id = fields.Int(load_default=None)
    tags = fields.List(fields.Str(), load_default=[])

    @validates('title')
    def validate_title(self, value):
        """Title-specific validation."""
        if not value.strip():
            raise ValidationError('Title cannot be blank.')


# Schema instances (reuse these — schemas are stateless)
user_schema = UserSchema()
tag_schema = TagSchema()
tag_list_schema = TagSchema(many=True)
post_list_schema = PostListSchema(many=True)
post_detail_schema = PostDetailSchema()
post_create_schema = PostCreateSchema()
comment_schema = CommentSchema()
comment_list_schema = CommentSchema(many=True)
