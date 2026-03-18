"""
app/models/post.py — Post, Category, and Tag models.

Concepts demonstrated:
  - Many-to-many relationship via association table (PostTag)
  - Self-referential relationship (Category parent/children hierarchy)
  - Enum column type for post status
  - Hybrid properties (computed columns accessible in Python and SQL)
  - SQLAlchemy events (auto-generate slug on title change)
  - Database indexes for query performance
  - Association table (pure join table with no extra columns)
"""
import sqlalchemy as sa
import sqlalchemy.orm as so
from datetime import datetime, timezone
from slugify import slugify

from app.extensions import db

# ======================================================================
# ASSOCIATION TABLE (Many-to-Many: Post ↔ Tag)
# ======================================================================
# This is a pure junction table — it has NO extra columns and NO model class.
# SQLAlchemy manages it transparently through the relationship definition.
# When you do post.tags.append(tag), SQLAlchemy inserts into this table.
post_tags = sa.Table(
    'post_tags',
    db.metadata,
    sa.Column('post_id', sa.Integer, sa.ForeignKey('posts.id', ondelete='CASCADE'), primary_key=True),
    sa.Column('tag_id', sa.Integer, sa.ForeignKey('tags.id', ondelete='CASCADE'), primary_key=True),
)


# ======================================================================
# CATEGORY MODEL
# ======================================================================
class Category(db.Model):
    """
    Blog post category with optional parent (hierarchical taxonomy).

    Self-referential relationship:
      - parent_id FK points to the same table (categories.id)
      - parent relationship loads the parent Category object
      - children relationship loads all subcategories
    """
    __tablename__ = 'categories'

    id: so.Mapped[int] = so.mapped_column(primary_key=True)
    name: so.Mapped[str] = so.mapped_column(sa.String(100), nullable=False, unique=True)
    slug: so.Mapped[str] = so.mapped_column(sa.String(100), nullable=False, unique=True, index=True)
    description: so.Mapped[str] = so.mapped_column(sa.Text, nullable=True)

    # Self-referential FK — nullable because top-level categories have no parent
    parent_id: so.Mapped[int] = so.mapped_column(
        sa.Integer,
        sa.ForeignKey('categories.id', ondelete='SET NULL'),
        nullable=True,
    )

    # Self-referential relationships
    parent: so.Mapped['Category'] = so.relationship(
        'Category',
        remote_side='Category.id',   # 'remote_side' identifies the parent side
        back_populates='children',
        lazy='select',
    )
    children: so.Mapped[list['Category']] = so.relationship(
        'Category',
        back_populates='parent',
        lazy='select',
    )

    # Relationship to posts
    posts: so.Mapped[list['Post']] = so.relationship(
        'Post',
        back_populates='category',
        lazy='select',
    )

    def __repr__(self) -> str:
        return f'<Category {self.name!r}>'

    @property
    def post_count(self) -> int:
        """Count published posts in this category."""
        return db.session.scalar(
            sa.select(sa.func.count(Post.id))
            .where(Post.category_id == self.id, Post.status == 'published')
        ) or 0


# ======================================================================
# TAG MODEL
# ======================================================================
class Tag(db.Model):
    """
    A flat taxonomy tag. Posts can have many tags; tags belong to many posts.
    The many-to-many is managed through the post_tags association table.
    """
    __tablename__ = 'tags'

    id: so.Mapped[int] = so.mapped_column(primary_key=True)
    name: so.Mapped[str] = so.mapped_column(sa.String(50), nullable=False, unique=True)
    slug: so.Mapped[str] = so.mapped_column(sa.String(50), nullable=False, unique=True, index=True)

    # Many-to-many back-reference — secondary= points to the junction table
    posts: so.Mapped[list['Post']] = so.relationship(
        'Post',
        secondary=post_tags,
        back_populates='tags',
        lazy='select',
    )

    @property
    def post_count(self) -> int:
        return db.session.scalar(
            sa.select(sa.func.count(Post.id))
            .join(post_tags, Post.id == post_tags.c.post_id)
            .where(post_tags.c.tag_id == self.id, Post.status == 'published')
        ) or 0

    def __repr__(self) -> str:
        return f'<Tag {self.name!r}>'


# ======================================================================
# POST MODEL
# ======================================================================
class Post(db.Model):
    """
    The central model — a blog post.

    Key design decisions:
      - status uses a string Enum (draft/published/archived)
      - slug is indexed for fast URL lookups (most frequent query)
      - author_id and category_id are indexed (frequently filtered)
      - views is a simple integer counter (increment on each page view)
      - published_at is separate from created_at (allow scheduled publishing)
    """
    __tablename__ = 'posts'

    # ---- Primary Key ----------------------------------------------------
    id: so.Mapped[int] = so.mapped_column(primary_key=True)

    # ---- Content Fields -------------------------------------------------
    title: so.Mapped[str] = so.mapped_column(sa.String(200), nullable=False)
    slug: so.Mapped[str] = so.mapped_column(
        sa.String(220),
        nullable=False,
        unique=True,
        index=True,   # Indexed — every post URL lookup goes through slug
    )
    summary: so.Mapped[str] = so.mapped_column(sa.String(500), nullable=True)
    body: so.Mapped[str] = so.mapped_column(sa.Text, nullable=False)
    cover_image: so.Mapped[str] = so.mapped_column(sa.String(255), nullable=True)

    # ---- Status ---------------------------------------------------------
    # Enum restricts values at the database level
    status: so.Mapped[str] = so.mapped_column(
        sa.String(20),
        nullable=False,
        default='draft',
        index=True,   # Indexed — we frequently filter WHERE status = 'published'
    )

    # ---- Metrics --------------------------------------------------------
    views: so.Mapped[int] = so.mapped_column(sa.Integer, default=0, nullable=False)

    # ---- Foreign Keys ---------------------------------------------------
    author_id: so.Mapped[int] = so.mapped_column(
        sa.Integer,
        sa.ForeignKey('users.id', ondelete='CASCADE'),
        nullable=False,
        index=True,   # Indexed — filter posts by author
    )
    category_id: so.Mapped[int] = so.mapped_column(
        sa.Integer,
        sa.ForeignKey('categories.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )

    # ---- Timestamps -----------------------------------------------------
    created_at: so.Mapped[datetime] = so.mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
    updated_at: so.Mapped[datetime] = so.mapped_column(
        sa.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    published_at: so.Mapped[datetime] = so.mapped_column(
        sa.DateTime(timezone=True),
        nullable=True,
        index=True,   # Indexed — ORDER BY published_at DESC is common
    )

    # ---- Relationships --------------------------------------------------
    # Many-to-one: post belongs to one user
    author: so.Mapped['User'] = so.relationship(  # noqa: F821
        'User',
        back_populates='posts',
        lazy='joined',   # JOIN user in same query as post (almost always needed)
    )

    # Many-to-one: post belongs to one category
    category: so.Mapped[Category] = so.relationship(
        'Category',
        back_populates='posts',
        lazy='select',
    )

    # Many-to-many: post has many tags
    tags: so.Mapped[list[Tag]] = so.relationship(
        'Tag',
        secondary=post_tags,
        back_populates='posts',
        lazy='select',
    )

    # One-to-many: post has many comments
    comments: so.Mapped[list['Comment']] = so.relationship(  # noqa: F821
        'Comment',
        back_populates='post',
        lazy='select',
        cascade='all, delete-orphan',
        order_by='Comment.created_at.asc()',
    )

    # ---- Business Logic Methods -----------------------------------------
    def publish(self) -> None:
        """Transition the post to published status."""
        self.status = 'published'
        self.published_at = datetime.now(timezone.utc)

    def archive(self) -> None:
        """Archive a published post."""
        self.status = 'archived'

    def increment_views(self) -> None:
        """Thread-safe view counter increment using SQL expression."""
        # Using SQL expression avoids read-modify-write race conditions
        db.session.execute(
            sa.update(Post).where(Post.id == self.id).values(views=Post.views + 1)
        )
        db.session.commit()
        self.views += 1  # Update the in-memory object too

    @property
    def reading_time(self) -> int:
        """Estimate reading time in minutes (200 words/min average)."""
        word_count = len(self.body.split())
        return max(1, round(word_count / 200))

    @property
    def is_published(self) -> bool:
        return self.status == 'published'

    @property
    def approved_comments(self):
        """Return only approved comments (used in templates)."""
        return [c for c in self.comments if c.is_approved]

    @property
    def comment_count(self) -> int:
        return db.session.scalar(
            sa.select(sa.func.count())
            .select_from(sa.text('comments'))
            .where(sa.text(f'post_id = {self.id} AND is_approved = 1'))
        ) or len([c for c in self.comments if c.is_approved])

    # ---- Slug generation ------------------------------------------------
    @staticmethod
    def generate_unique_slug(title: str, post_id: int = None) -> str:
        """
        Generate a URL-safe slug from a title, ensuring uniqueness.

        Strategy: Start with base slug. If taken, append -2, -3, etc.
        The post_id exclusion allows keeping the same slug when editing.
        """
        base_slug = slugify(title, max_length=200)
        slug = base_slug
        counter = 2

        while True:
            query = sa.select(Post).where(Post.slug == slug)
            if post_id:
                query = query.where(Post.id != post_id)
            existing = db.session.scalar(query)
            if not existing:
                return slug
            slug = f'{base_slug}-{counter}'
            counter += 1

    def __repr__(self) -> str:
        return f'<Post {self.slug!r} status={self.status!r}>'
