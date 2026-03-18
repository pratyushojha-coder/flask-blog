"""
app/blog/__init__.py — Blog Blueprint
"""
from flask import Blueprint

blog_bp = Blueprint('blog', __name__, template_folder='../templates/blog')

from app.blog import routes  # noqa: F401, E402
