"""Railway entrypoint: FastAPI app + static web/ files in one process.

The Tencent deployment serves web/ via nginx and proxies /api/* to uvicorn.
Railway runs a single container, so this wrapper mounts web/ as static files
on the same FastAPI app and serves everything from one uvicorn process.

Run: uvicorn railway_entry:app --host 0.0.0.0 --port $PORT
Env: RP_DB, RP_ADMIN_TOKEN (set a NEW one for the mirror, never reuse Tencent's),
     RP_SMTP_* (leave unset until the domain chain finishes).
"""
import os
from pathlib import Path

from fastapi.staticfiles import StaticFiles

from api.main import app

WEB_DIR = Path(__file__).resolve().parent / "web"
DATA_DIR = Path(__file__).resolve().parent / "data"
if DATA_DIR.is_dir():
    # /data/*.json (servers.json, models.json, tools.json, tutorials.json)
    # live in the top-level data/ dir, not web/data/ — mount them at /data/.
    app.mount("/data", StaticFiles(directory=str(DATA_DIR)), name="data")
if WEB_DIR.is_dir():
    # Serve index.html at / and all static assets; /api/* routes take precedence
    # because they are registered on the app before this mount.
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
