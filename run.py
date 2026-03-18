"""
run.py — Application entry point.

This file is the entry point for running the Flask development server
and for Gunicorn in production.

Usage:
  Development:  flask run  (Flask reads FLASK_APP=run.py from .env)
  Production:   gunicorn run:app
  Direct:       python run.py  (only for development)
"""
import os
from app import create_app

# create_app() reads FLASK_ENV from the environment
# Defaults to 'development' if not set
app = create_app(os.environ.get('FLASK_ENV', 'development'))

if __name__ == '__main__':
    # Only use Flask's built-in dev server for local development.
    # In production, Gunicorn calls the 'app' object directly.
    app.run(
        host='0.0.0.0',
        port=int(os.environ.get('PORT', 5000)),
        debug=app.config.get('DEBUG', False),
    )
