# ── Stage: runtime ────────────────────────────────────────────────────────────
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# System deps
#   build-essential  – compiles C extensions (chromadb, pydantic, etc.)
#   libgomp1         – OpenMP shared library required by numpy/scipy at runtime
#   libpq-dev        – PostgreSQL headers (needed even by psycopg2-binary on some builds)
#   curl             – used only by HEALTHCHECK
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libgomp1 \
        libpq-dev \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python deps before copying source (maximises layer cache reuse)
COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install -r requirements.txt

# Copy application source
COPY . .

# Pre-create writable runtime directories
RUN mkdir -p \
        storage/chroma_db \
        dataset_storage \
        user_data \
        logs \
        token_logs \
        token_traces \
        pipeline/schema_data

# Non-root user for security
RUN groupadd --system appgroup && \
    useradd  --system --gid appgroup --no-create-home appuser && \
    chown -R appuser:appgroup /app

USER appuser

EXPOSE 5000

# TCP health-check (works before any HTTP route is registered)
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD python3 -c "import socket; socket.create_connection(('localhost', 5000), timeout=5)" || exit 1

# Production WSGI server
#   1 worker  – required so singleton objects (ChromaDB, connection pools, background
#               threads) are shared rather than duplicated across worker processes
#   4 threads – handle concurrent requests within that single worker
#   gthread   – gunicorn's native-thread worker class (no extra deps needed)
CMD ["gunicorn", \
     "--worker-class", "gthread", \
     "--workers", "1", \
     "--threads", "4", \
     "--bind", "0.0.0.0:5000", \
     "--timeout", "120", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "app:app"]
