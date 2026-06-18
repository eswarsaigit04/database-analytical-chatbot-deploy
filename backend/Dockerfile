# ══════════════════════════════════════════════════════════════════════════════
# Backend — Flask 3.0 + Gunicorn  (Python 3.11)
#
# Stack:  Flask · Gunicorn · PostgreSQL (psycopg2-binary) · MySQL connector
#         ChromaDB 1.5.0 (Rust embedded) · OpenAI SDK → DO GenAI
#         numpy / scipy / pandas / statsmodels · SuperTokens 0.27
#
# Two-stage build:
#   builder  — full build toolchain; compiles C/Rust extensions into a venv
#   runner   — slim image carrying only the venv + runtime system libs
# ══════════════════════════════════════════════════════════════════════════════

# ── Stage 1: build ────────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /build

# Build-time system deps
#   build-essential  — gcc/g++/make for C extensions (chromadb, pydantic-core…)
#   libpq-dev        — PostgreSQL headers (psycopg2-binary build path)
#   pkg-config       — required by some Rust-linked packages
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libpq-dev \
        pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Isolate all Python packages in a venv so we can copy just the venv into runner
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# ── Stage 2: runtime ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS runner

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

# Runtime-only system deps (no compiler needed here)
#   libgomp1    — OpenMP shared library; REQUIRED at runtime by numpy / scipy /
#                 statsmodels — without it you get: libgomp.so.1: cannot open…
#   libssl3     — TLS runtime for ChromaDB 1.5 Rust binary + requests/httpx
#   libstdc++6  — C++ standard lib for ChromaDB Rust binary
#   curl        — used by HEALTHCHECK only
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgomp1 \
        libssl3 \
        libstdc++6 \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Pull in the fully-built venv from builder — no compiler in this image
COPY --from=builder /opt/venv /opt/venv

# Copy application source
COPY . .

# Pre-create all writable runtime dirs so Docker volume mounts land correctly.
# CHROMA_DB_PATH in .env is "storage/chroma_db" → maps to /app/storage/chroma_db
RUN mkdir -p \
        storage/chroma_db \
        dataset_storage \
        user_data \
        logs \
        token_logs \
        token_traces \
        pipeline/schema_data

# Non-root user — prevents container breakout escalation
RUN groupadd --system appgroup && \
    useradd  --system --gid appgroup --no-create-home appuser && \
    chown -R appuser:appgroup /app /opt/venv

USER appuser

EXPOSE 5000

# TCP-level health check — works before any HTTP route is registered
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD python3 -c "import socket; socket.create_connection(('localhost', 5000), timeout=5)" \
    || exit 1

# Gunicorn — production WSGI server
#
#   --workers 1       MUST be 1: ChromaDB PersistentClient, SQLAlchemy pool,
#                     and background schema-sync threads are singletons created
#                     at import time; multiple workers = duplicate state + pool
#                     exhaustion.
#   --threads 4       Handle 4 concurrent requests within the single worker
#                     (safe because singletons are shared within one process).
#   --worker-class    gthread = native-thread worker; bundled with gunicorn,
#   gthread           no extra packages needed.
#   --timeout 120     LLM calls (Claude Sonnet, GPT-OSS-120B) can take >30 s;
#                     default 30 s would kill those requests.
CMD ["gunicorn", \
     "--worker-class", "gthread", \
     "--workers",      "1", \
     "--threads",      "4", \
     "--bind",         "0.0.0.0:5000", \
     "--timeout",      "120", \
     "--access-logfile", "-", \
     "--error-logfile",  "-", \
     "app:app"]
