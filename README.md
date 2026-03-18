# FlaskBlog — Complete Flask Learning Platform

A full-featured blog platform that demonstrates **every core Flask concept**:
Application Factory, Blueprints, SQLAlchemy ORM, Flask-Login, WTForms,
REST API, Marshmallow, Flask-Caching, Rate Limiting, Testing, and deployment.

---

## 📁 Project Structure

```
flask_blog/
├── app/
│   ├── __init__.py          # Application Factory (create_app)
│   ├── extensions.py        # Extension instances (db, login_manager, etc.)
│   ├── models/
│   │   ├── user.py          # User model + Flask-Login integration
│   │   ├── post.py          # Post, Category, Tag models + relationships
│   │   └── comment.py       # Comment model (threaded)
│   ├── auth/                # Authentication blueprint
│   │   ├── routes.py        # register, login, logout, password reset, profile
│   │   ├── forms.py         # WTForms form classes with validators
│   │   └── utils.py         # Email sending, image processing
│   ├── blog/                # Blog blueprint
│   │   ├── routes.py        # CRUD posts, comments, search, categories, tags
│   │   └── forms.py         # PostForm, CommentForm, SearchForm
│   ├── api/                 # REST API blueprint (/api/v1/)
│   │   ├── routes.py        # JSON endpoints for posts, comments, users
│   │   └── schemas.py       # Marshmallow serialization schemas
│   ├── admin/               # Admin blueprint (/admin/)
│   │   └── routes.py        # Dashboard, moderation, user management
│   ├── templates/           # Jinja2 HTML templates
│   └── static/              # CSS, JS, uploaded images
├── tests/
│   ├── conftest.py          # pytest fixtures (app, db, client, factories)
│   ├── test_auth.py         # Authentication tests
│   ├── test_blog.py         # Blog CRUD tests
│   ├── test_api.py          # REST API tests
│   └── test_models.py       # Model unit tests
├── config.py                # Config classes (Dev, Testing, Production)
├── run.py                   # Entry point
├── Dockerfile               # Multi-stage Docker build
├── docker-compose.yml       # Full dev stack (Flask + Postgres + Redis)
└── nginx.conf               # Production Nginx configuration
```

---

## 🚀 Quick Start

### 1. Clone and set up environment

```bash
git clone <repo-url>
cd flask_blog

# Create and activate virtual environment
python -m venv venv
source venv/bin/activate        # Linux/Mac
# venv\Scripts\activate         # Windows

# Install dependencies
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env — at minimum set SECRET_KEY
```

### 3. Initialize database

```bash
export FLASK_APP=run.py
flask db init          # Initialize migrations folder (once)
flask db migrate -m "Initial schema"
flask db upgrade       # Create tables

# OR for development, skip migrations:
flask create-db
```

### 4. Seed with sample data

```bash
flask seed-db
# Creates:
#   admin@example.com  / admin123  (admin role)
#   john@example.com   / password123  (author role)
#   Sample posts, categories, tags, comments
```

### 5. Run development server

```bash
flask run
# Open: http://localhost:5000
```

---

## 🐳 Docker Development

```bash
# Start everything (Flask + PostgreSQL + Redis + MailHog)
docker-compose up

# In another terminal, initialize the database
docker-compose exec web flask db upgrade
docker-compose exec web flask seed-db

# View caught emails at: http://localhost:8025 (MailHog)
```

---

## 🧪 Running Tests

```bash
# Run all tests
pytest

# Run with coverage report
pytest --cov=app --cov-report=term-missing

# Run only model tests (fast, no HTTP)
pytest tests/test_models.py -v

# Run only API tests
pytest tests/test_api.py -v

# Run a specific test
pytest tests/test_blog.py::TestCreatePost::test_create_post_valid -v
```

---

## 🔑 Flask Concepts Demonstrated

| File | Concepts |
|---|---|
| `app/__init__.py` | Application Factory, Blueprint registration, error handlers, CLI commands, context processors, template filters |
| `config.py` | Configuration classes, environment-based config, dotenv |
| `app/extensions.py` | Deferred extension initialization, breaking circular imports |
| `app/models/user.py` | SQLAlchemy model, UserMixin, bcrypt hashing, itsdangerous tokens, `@login_manager.user_loader` |
| `app/models/post.py` | Many-to-many (PostTag), self-referential (Category), Enum columns, database indexes, model methods |
| `app/models/comment.py` | Self-referential FK, threaded comments, cascade delete |
| `app/auth/routes.py` | `@login_required`, `login_user/logout_user`, rate limiting, Post-Redirect-Get, open redirect prevention |
| `app/auth/forms.py` | FlaskForm, validators, custom `validate_<field>` methods, CSRF |
| `app/auth/utils.py` | Flask-Mail, Jinja2 email templates, Pillow image processing, secure file upload |
| `app/blog/routes.py` | `db.paginate()`, `request.args`, `abort()`, file upload, tag parsing, view counter |
| `app/api/routes.py` | REST design, status codes, `request.get_json()`, token auth, `@csrf.exempt` |
| `app/api/schemas.py` | Marshmallow Schema, `fields.*`, `dump_only`, `load_only`, nested schemas |
| `app/admin/routes.py` | Custom decorators, `func.count()`, bulk operations |
| `tests/conftest.py` | Application Factory in tests, `db` fixture isolation, factory fixtures |
| `tests/test_*.py` | AAA pattern, HTTP-level testing, database state assertions |

---

## 🌐 API Reference

Base URL: `http://localhost:5000/api/v1`

### Authentication
```
POST /auth/token
Body: {"email": "...", "password": "..."}
Returns: {"token": "...", "user": {...}}

All protected endpoints: Authorization: Bearer <token>
```

### Posts
```
GET    /posts              List published posts (?page, ?tag, ?category, ?q)
GET    /posts/<slug>       Get post detail
POST   /posts              Create post (auth required, author role)
PATCH  /posts/<slug>       Update post fields (auth + ownership)
DELETE /posts/<slug>       Delete post (auth + ownership) → 204

GET    /posts/<slug>/comments   List approved comments
POST   /posts/<slug>/comments   Add comment (auth required)
```

### Other
```
GET  /tags                 List all tags
GET  /users/<username>     User public profile
GET  /health               Health check
```

---

## 🔐 User Roles

| Role | Permissions |
|---|---|
| `user` | Read posts, submit comments |
| `author` | + Create/edit/delete own posts |
| `moderator` | + Approve comments, publish any post |
| `admin` | Full access, user management |

---

## 🚢 Production Deployment

### 1. Set environment variables
```bash
export FLASK_ENV=production
export SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
export DATABASE_URL=postgresql://user:pass@host:5432/flaskblog
export REDIS_URL=redis://localhost:6379/0
```

### 2. Apply migrations
```bash
flask db upgrade
```

### 3. Run with Gunicorn
```bash
gunicorn --workers 4 --bind 0.0.0.0:8000 run:app
```

### 4. Configure Nginx
```bash
sudo cp nginx.conf /etc/nginx/sites-available/flaskblog
sudo nginx -t && sudo systemctl reload nginx
```

### 5. SSL with Let's Encrypt
```bash
sudo certbot --nginx -d yourdomain.com
```

---

## 🛠 CLI Commands

```bash
flask create-db       # Create all tables
flask drop-db         # Drop all tables (DESTRUCTIVE)
flask seed-db         # Populate with sample data
flask create-admin    # Interactively create an admin user
flask db migrate -m "message"  # Generate migration
flask db upgrade      # Apply migrations
flask shell           # Python REPL with app context
```
