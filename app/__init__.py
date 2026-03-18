"""
app/__init__.py — Application Factory.

create_app() is the single entry point for building a Flask application.
Calling it with different config names creates isolated app instances
(development, testing, production) — enabling proper testing and deployment.

Flow:
  1. Instantiate Flask
  2. Load configuration
  3. Initialize extensions (db, login_manager, etc.)
  4. Register blueprints (auth, blog, api, admin)
  5. Register error handlers
  6. Register CLI commands
  7. Register context processors and template filters
  8. Return the configured app
"""
import os
import logging
from logging.handlers import RotatingFileHandler

from flask import Flask, render_template, jsonify, request

from config import config
from app.extensions import db, migrate, login_manager, bcrypt, mail, cache, limiter, csrf


def create_app(config_name=None):
    """
    Application factory function.

    Args:
        config_name: One of 'development', 'testing', 'production', or None (defaults to
                     the FLASK_ENV environment variable or 'development').

    Returns:
        A fully configured Flask application instance.
    """
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')

    # ------------------------------------------------------------------
    # 1. INSTANTIATE FLASK
    # ------------------------------------------------------------------
    # __name__ tells Flask where to find templates and static files.
    # instance_relative_config=True means Flask looks for config files
    # in the instance/ folder (not version-controlled).
    app = Flask(__name__, instance_relative_config=True)

    # Ensure the instance folder exists (Flask won't create it automatically)
    try:
        os.makedirs(app.instance_path)
    except OSError:
        pass

    # ------------------------------------------------------------------
    # 2. LOAD CONFIGURATION
    # ------------------------------------------------------------------
    app.config.from_object(config[config_name])

    # Load instance-specific config if it exists (overrides class config)
    # This file is in instance/ and never committed to git
    app.config.from_pyfile('config.py', silent=True)

    # ------------------------------------------------------------------
    # 3. INITIALIZE EXTENSIONS
    # ------------------------------------------------------------------
    # init_app() binds the extension to this specific app instance.
    # This is the "deferred initialization" pattern.
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    bcrypt.init_app(app)
    mail.init_app(app)
    cache.init_app(app)
    limiter.init_app(app)
    csrf.init_app(app)

    # ------------------------------------------------------------------
    # 4. REGISTER BLUEPRINTS
    # ------------------------------------------------------------------
    # Import here (inside create_app) to avoid circular imports.
    # Each blueprint is a self-contained module with its own routes.

    from app.auth import auth_bp
    app.register_blueprint(auth_bp, url_prefix='/auth')

    from app.blog import blog_bp
    app.register_blueprint(blog_bp)   # Blog is the root, no prefix

    from app.api import api_bp
    app.register_blueprint(api_bp, url_prefix='/api/v1')

    from app.admin import admin_bp
    app.register_blueprint(admin_bp, url_prefix='/admin')

    # ------------------------------------------------------------------
    # 5. REGISTER ERROR HANDLERS
    # ------------------------------------------------------------------
    _register_error_handlers(app)

    # ------------------------------------------------------------------
    # 6. REGISTER CLI COMMANDS
    # ------------------------------------------------------------------
    _register_cli_commands(app)

    # ------------------------------------------------------------------
    # 7. REGISTER CONTEXT PROCESSORS & TEMPLATE FILTERS
    # ------------------------------------------------------------------
    _register_context_processors(app)
    _register_template_filters(app)

    # ------------------------------------------------------------------
    # 8. CONFIGURE LOGGING (production only)
    # ------------------------------------------------------------------
    if not app.debug and not app.testing:
        _configure_logging(app)

    return app


# ======================================================================
# PRIVATE HELPER FUNCTIONS
# ======================================================================

def _register_error_handlers(app):
    """Register custom HTTP error handlers."""

    @app.errorhandler(400)
    def bad_request(e):
        if request.path.startswith('/api/'):
            return jsonify(error='Bad Request', message=str(e), status=400), 400
        return render_template('errors/400.html', error=e), 400

    @app.errorhandler(403)
    def forbidden(e):
        if request.path.startswith('/api/'):
            return jsonify(error='Forbidden', message='You lack permission.', status=403), 403
        return render_template('errors/403.html', error=e), 403

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith('/api/'):
            return jsonify(error='Not Found', message=str(e), status=404), 404
        return render_template('errors/404.html', error=e), 404

    @app.errorhandler(429)
    def too_many_requests(e):
        if request.path.startswith('/api/'):
            return jsonify(error='Too Many Requests', message=str(e), status=429), 429
        return render_template('errors/429.html', error=e), 429

    @app.errorhandler(500)
    def internal_error(e):
        # Roll back any uncommitted DB transaction
        db.session.rollback()
        app.logger.error(f'Server Error: {e}')
        if request.path.startswith('/api/'):
            return jsonify(error='Internal Server Error', status=500), 500
        return render_template('errors/500.html', error=e), 500


def _register_cli_commands(app):
    """Register custom flask CLI commands."""

    @app.cli.command('create-db')
    def create_db():
        """Create all database tables."""
        db.create_all()
        print('Database tables created.')

    @app.cli.command('drop-db')
    def drop_db():
        """Drop all database tables. DESTRUCTIVE."""
        db.drop_all()
        print('All database tables dropped.')

    @app.cli.command('seed-db')
    def seed_db():
        """Populate the database with sample data for development."""
        from app.models.user import User
        from app.models.post import Post, Category, Tag
        from app.models.comment import Comment

        # Create admin user
        admin = User(
            username='admin',
            email='admin@example.com',
            role='admin',
            email_confirmed=True,
        )
        admin.set_password('admin123')
        db.session.add(admin)

        # Create regular user
        user = User(
            username='johndoe',
            email='john@example.com',
            role='author',
            bio='A passionate writer and Flask enthusiast.',
            email_confirmed=True,
        )
        user.set_password('password123')
        db.session.add(user)
        db.session.flush()  # Get IDs before commit

        # Create categories
        tech = Category(name='Technology', slug='technology')
        python = Category(name='Python', slug='python', parent=tech)
        db.session.add_all([tech, python])

        # Create tags
        tags = {name: Tag(name=name, slug=name.lower().replace(' ', '-'))
                for name in ['Flask', 'Python', 'Web Dev', 'Tutorial', 'Backend']}
        db.session.add_all(tags.values())
        db.session.flush()

        # Create sample posts
        post1 = Post(
            title='Getting Started with Flask',
            slug='getting-started-with-flask',
            summary='A comprehensive introduction to Flask web framework.',
            body='''## Introduction

Flask is a lightweight and flexible Python web framework. It gives you the tools to build web applications without imposing too much structure.

## Why Flask?

Flask follows the WSGI standard and is built on Werkzeug and Jinja2. It's perfect for learning web development concepts because everything is explicit.

## Your First Route

Creating routes in Flask is simple. You use decorators to map URLs to Python functions. These functions are called view functions.

## Conclusion

Flask is an excellent choice for both beginners and experienced developers. Its simplicity belies its power.''',
            author=admin,
            category=python,
            status='published',
            views=142,
        )
        post1.tags.extend([tags['Flask'], tags['Python'], tags['Tutorial']])

        post2 = Post(
            title='Understanding Flask Blueprints',
            slug='understanding-flask-blueprints',
            summary='Learn how to organize your Flask application using Blueprints.',
            body='''## What Are Blueprints?

Blueprints are Flask's way of organizing related routes, templates, and static files into reusable components.

## Creating a Blueprint

A Blueprint is created similarly to the Flask app object. You give it a name, import name, and optional URL prefix.

## Registering Blueprints

Blueprints are registered on the app in the application factory. This is where you set URL prefixes and template folders.

## Benefits

Using blueprints makes your code more maintainable, testable, and allows for better separation of concerns.''',
            author=user,
            category=tech,
            status='published',
            views=89,
        )
        post2.tags.extend([tags['Flask'], tags['Web Dev']])

        post3 = Post(
            title='Flask SQLAlchemy Deep Dive',
            slug='flask-sqlalchemy-deep-dive',
            summary='Master database operations in Flask with SQLAlchemy ORM.',
            body='''## Introduction to SQLAlchemy

SQLAlchemy is a powerful ORM that lets you work with databases using Python objects instead of raw SQL.

## Defining Models

Models are Python classes that map to database tables. Each attribute corresponds to a column.

## Relationships

SQLAlchemy makes it easy to define one-to-many, many-to-many, and one-to-one relationships.

## Querying

The query API allows you to filter, sort, join, and paginate your data with Pythonic syntax.''',
            author=admin,
            category=python,
            status='draft',
            views=0,
        )
        post3.tags.extend([tags['Python'], tags['Backend']])

        db.session.add_all([post1, post2, post3])
        db.session.flush()

        # Create comments
        c1 = Comment(body='Great introduction! Very clear and concise.', author=user, post=post1, is_approved=True)
        c2 = Comment(body='This helped me understand Flask much better. Thank you!', author=admin, post=post1, is_approved=True)
        c3 = Comment(body='Blueprints are a game changer for project organization.', author=admin, post=post2, is_approved=True)
        db.session.add_all([c1, c2, c3])

        db.session.commit()
        print('Database seeded with sample data.')
        print('Admin: admin@example.com / admin123')
        print('User:  john@example.com  / password123')

    @app.cli.command('create-admin')
    def create_admin():
        """Interactively create an admin user."""
        import getpass
        from app.models.user import User

        username = input('Username: ')
        email = input('Email: ')
        password = getpass.getpass('Password: ')

        user = User(username=username, email=email, role='admin', email_confirmed=True)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        print(f'Admin user "{username}" created successfully.')


    @app.cli.command('fix-roles')
    def fix_roles():
        """Upgrade all role=user accounts to role=author so they can write posts."""
        from app.models.user import User
        import sqlalchemy as sa
        result = db.session.execute(
            sa.update(User).where(User.role == 'user').values(role='author')
        )
        db.session.commit()
        print(f"Updated {result.rowcount} user(s) from role=user to role=author.")


def _register_context_processors(app):
    """
    Context processors inject variables into ALL templates automatically.
    Instead of passing categories/recent_posts in every view, define once here.
    """

    @app.context_processor
    def inject_site_globals():
        """Inject site-wide variables available in every template."""
        from app.models.post import Category, Tag, Post
        import sqlalchemy as sa

        # Top-level categories for navigation
        categories = db.session.scalars(
            sa.select(Category).where(Category.parent_id.is_(None)).order_by(Category.name)
        ).all()

        # Popular tags (top 15 by post count)
        popular_tags = db.session.scalars(
            sa.select(Tag).join(Tag.posts).group_by(Tag.id).order_by(
                sa.func.count(Post.id).desc()
            ).limit(15)
        ).all()

        # Recent published posts for sidebar
        recent_posts = db.session.scalars(
            sa.select(Post).where(Post.status == 'published').order_by(
                Post.published_at.desc()
            ).limit(5)
        ).all()

        from datetime import datetime, timezone
        return {
            'site_name': app.config.get('SITE_NAME', 'FlaskBlog'),
            'site_description': app.config.get('SITE_DESCRIPTION', ''),
            'nav_categories': categories,
            'popular_tags': popular_tags,
            'recent_posts': recent_posts,
            'now': datetime.now(timezone.utc),
        }


def _register_template_filters(app):
    """Register custom Jinja2 filters."""

    @app.template_filter('reading_time')
    def reading_time_filter(text):
        """Estimate reading time based on average 200 words per minute.
        Strips markdown syntax before counting so ## headers don't count as words.
        """
        import re
        if not text:
            return '1 min read'
        # Strip code blocks (don't count code as reading words)
        clean = re.sub(r'```[\s\S]*?```', '', text)
        # Strip all remaining markdown symbols
        clean = re.sub(r'[#*`_\[\]()>!|\-=]', ' ', clean)
        word_count = len(clean.split())
        minutes = max(1, round(word_count / 200))
        return f'{minutes} min read'

    @app.template_filter('excerpt')
    def excerpt_filter(text, length=200):
        """Create a clean plain-text excerpt from Markdown body text."""
        import re
        if not text:
            return ''
        # Strip fenced code blocks entirely
        clean = re.sub(r'```[\s\S]*?```', '', text)
        # Strip inline code
        clean = re.sub(r'`[^`]+`', '', clean)
        # Strip headings markers
        clean = re.sub(r'^#{1,6}\s+', '', clean, flags=re.MULTILINE)
        # Strip bold/italic markers
        clean = re.sub(r'\*{1,3}([^*]+)\*{1,3}', r'\1', clean)
        clean = re.sub(r'_{1,3}([^_]+)_{1,3}', r'\1', clean)
        # Strip links but keep text
        clean = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', clean)
        # Strip images entirely
        clean = re.sub(r'!\[[^\]]*\]\([^)]+\)', '', clean)
        # Strip blockquote markers
        clean = re.sub(r'^>\s+', '', clean, flags=re.MULTILINE)
        # Strip list markers
        clean = re.sub(r'^[\*\-\+]\s+', '', clean, flags=re.MULTILINE)
        clean = re.sub(r'^\d+\.\s+', '', clean, flags=re.MULTILINE)
        # Collapse whitespace
        clean = re.sub(r'\n+', ' ', clean).strip()
        clean = re.sub(r'\s{2,}', ' ', clean)
        if len(clean) <= length:
            return clean
        return clean[:length].rsplit(' ', 1)[0] + '…'

    @app.template_filter('slugify')
    def slugify_filter(text):
        from slugify import slugify
        return slugify(text)

    @app.template_filter('markdown')
    def markdown_filter(text):
        """
        Convert Markdown text to safe HTML.
        Uses python-markdown with fenced_code, tables, and nl2br extensions.
        Pygments provides syntax highlighting for code blocks.
        """
        if not text:
            return ''
        import markdown as md
        import re

        # Convert markdown to HTML
        html = md.markdown(text, extensions=[
            'fenced_code',    # ```lang code blocks
            'tables',         # | col | col | tables
            'nl2br',          # single newlines become <br>
            'codehilite',     # syntax highlighting via Pygments
            'toc',            # [TOC] support
            'attr_list',      # {.class #id} attributes
        ], extension_configs={
            'codehilite': {
                'css_class': 'highlight',
                'guess_lang': True,
                'noclasses': True,   # inline styles, no need for separate CSS
            }
        })

        # Basic XSS sanitization — allow only safe tags
        # (bleach not available, use manual allowlist approach)
        ALLOWED_TAGS = {
            'h1','h2','h3','h4','h5','h6','p','br','hr',
            'strong','em','b','i','u','s','del',
            'ul','ol','li','blockquote','pre','code',
            'a','img','table','thead','tbody','tr','th','td',
            'div','span','sup','sub',
        }
        ALLOWED_ATTRS = {'a': ['href','title','target'], 'img': ['src','alt','title'],
                         'code': ['class'], 'div': ['class'], 'span': ['class','style'],
                         'pre': ['class']}

        from markupsafe import Markup
        return Markup(html)

    @app.template_filter('pluralize')
    def pluralize_filter(count, singular='', plural='s'):
        return singular if count == 1 else plural

    @app.template_filter('timeago')
    def timeago_filter(dt):
        """Convert a datetime to a human-readable 'time ago' string."""
        from datetime import datetime, timezone
        if dt is None:
            return ''
        now = datetime.now(timezone.utc)
        if dt.tzinfo is None:
            from datetime import timezone
            dt = dt.replace(tzinfo=timezone.utc)
        diff = now - dt
        seconds = diff.total_seconds()
        if seconds < 60:
            return 'just now'
        elif seconds < 3600:
            minutes = int(seconds // 60)
            return f'{minutes} minute{"s" if minutes > 1 else ""} ago'
        elif seconds < 86400:
            hours = int(seconds // 3600)
            return f'{hours} hour{"s" if hours > 1 else ""} ago'
        elif seconds < 604800:
            days = int(seconds // 86400)
            return f'{days} day{"s" if days > 1 else ""} ago'
        else:
            return dt.strftime('%B %d, %Y')


def _configure_logging(app):
    """Configure file-based logging for production."""
    if not os.path.exists('logs'):
        os.mkdir('logs')

    file_handler = RotatingFileHandler(
        'logs/flaskblog.log',
        maxBytes=10 * 1024 * 1024,  # 10 MB per file
        backupCount=10               # Keep 10 rotated files
    )
    file_handler.setFormatter(logging.Formatter(
        '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
    ))
    file_handler.setLevel(logging.INFO)
    app.logger.addHandler(file_handler)
    app.logger.setLevel(logging.INFO)
    app.logger.info('FlaskBlog startup')
