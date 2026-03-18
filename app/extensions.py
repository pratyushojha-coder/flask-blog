"""
app/extensions.py — Extension instances.

All Flask extensions are instantiated HERE without being bound to an app.
They are initialized in create_app() using extension.init_app(app).

This pattern breaks circular imports:
  extensions.py imports nothing from app/
  models import from extensions (db)
  routes import from models and extensions
  __init__.py (create_app) imports everything and wires it together
"""
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from flask_bcrypt import Bcrypt
from flask_mail import Mail
from flask_caching import Cache
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect

# ---- Database ORM -------------------------------------------------------
db = SQLAlchemy()

# ---- Schema migrations --------------------------------------------------
migrate = Migrate()

# ---- User session management --------------------------------------------
login_manager = LoginManager()
login_manager.login_view = 'auth.login'           # Redirect here if @login_required fails
login_manager.login_message = 'Please log in to access this page.'
login_manager.login_message_category = 'warning'
login_manager.session_protection = 'strong'       # Re-authenticate if session is suspicious

# ---- Password hashing ---------------------------------------------------
bcrypt = Bcrypt()

# ---- Email sending ------------------------------------------------------
mail = Mail()

# ---- Response caching ---------------------------------------------------
cache = Cache()

# ---- Rate limiting ------------------------------------------------------
limiter = Limiter(
    key_func=get_remote_address,   # Rate limit per IP address
    default_limits=["200 per day", "50 per hour"],
)

# ---- CSRF protection ----------------------------------------------------
csrf = CSRFProtect()
