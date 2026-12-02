FROM python:3.12-slim

WORKDIR /app

# System deps (sqlite3 CLI is handy for debugging; keep the image small)
RUN apt-get update && apt-get install -y --no-install-recommends sqlite3 \
    && rm -rf /var/lib/apt/lists/*

COPY api/requirements.txt ./api/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt

# App code + static site + seed data
COPY api/ ./api/
COPY web/ ./web/
COPY data/ ./data/
COPY railway_entry.py ./railway_entry.py

# Railway injects $PORT; uvicorn binds to it.
# RP_DB defaults to ./api/forum.db (writable in the container).
# RP_ADMIN_TOKEN must be set in Railway env vars (generate a NEW one for the mirror).
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "uvicorn railway_entry:app --host 0.0.0.0 --port ${PORT:-8000}"]
