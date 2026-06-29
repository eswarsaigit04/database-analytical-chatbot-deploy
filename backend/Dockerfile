FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libpq-dev \
        libgomp1 \
        curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Pre-download the ChromaDB embedding model to prevent runtime timeouts in production
COPY download_model.py .
RUN python download_model.py

COPY . .

RUN mkdir -p \
        storage/chroma_db \
        dataset_storage \
        user_data \
        logs \
        token_logs \
        token_traces \
        pipeline/schema_data

EXPOSE 5000

CMD ["sh", "-c", "python init_db.py && gunicorn --worker-class gthread --workers 1 --threads 4 --bind 0.0.0.0:5000 --timeout 120 --access-logfile - --error-logfile - app:app"]
