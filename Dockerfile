# ── Dockerfile ───────────────────────────────────────────────────────────
# Multi-stage build:
#   Stage 1 (builder): Install all dependencies including build tools
#   Stage 2 (production): Copy only what's needed — no dev dependencies
#
# Why multi-stage?
#   Production image stays lean. Build tools (gcc, etc.) needed for some
#   packages aren't included in the final image.
# ─────────────────────────────────────────────────────────────────────────

# ── Stage 1: Builder ─────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /build

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first (Docker layer caching: only re-run pip install
# if requirements.txt changes, not when application code changes)
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


# ── Stage 2: Production ───────────────────────────────────────────────────
FROM python:3.11-slim

WORKDIR /app

# Runtime system dependencies (smaller set than build stage)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder stage
COPY --from=builder /install /usr/local

# Create a non-root user (security best practice)
RUN addgroup --system flask && adduser --system --ingroup flask flask
USER flask

# Copy application code
COPY --chown=flask:flask . .

# Create upload directories
RUN mkdir -p app/static/uploads/avatars app/static/uploads/covers

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health')"

# Run with Gunicorn
# --workers: 2*CPU+1 is the standard formula
# --bind: listen on all interfaces port 8000
# --timeout: kill workers that don't respond within 60s
# --access-logfile/-: log to stdout (Docker captures it)
CMD ["gunicorn", \
     "--workers", "4", \
     "--bind", "0.0.0.0:8000", \
     "--timeout", "60", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "run:app"]
