"""
app/auth/__init__.py — Authentication Blueprint.

The auth blueprint handles all user identity operations:
  - Registration (with email verification)
  - Login / Logout
  - Password reset via email
  - Profile management

URL prefix '/auth' is applied in create_app() when registering this blueprint.
So routes defined as '/login' here are accessible at '/auth/login'.
"""
from flask import Blueprint

# Blueprint name 'auth' is its namespace.
# Use 'auth.login', 'auth.register' in url_for() calls.
auth_bp = Blueprint(
    'auth',
    __name__,
    template_folder='../templates/auth',  # Blueprint-specific template folder
)

# Import routes after blueprint creation to avoid circular imports.
# The routes module registers its view functions on auth_bp.
from app.auth import routes  # noqa: F401, E402
