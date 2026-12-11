"""AURELIS application entrypoint: API + static frontend."""
import logging
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from .db import Base, engine, SessionLocal
from .api import router
from .api_extra import router as extra_router
from . import models as m

log = logging.getLogger("aurelis")
logging.basicConfig(level=logging.INFO)

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def init_db() -> None:
    """Create tables and load the starting workspace once (safe to call repeatedly)."""
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        empty = db.scalar(select(m.User).limit(1)) is None
    if empty:
        from .seed import seed_database
        seed_database(reset=False)
        log.info("Seeded initial workspace data")


def create_app() -> FastAPI:
    try:
        os.makedirs("data", exist_ok=True)
    except OSError:  # read-only filesystem (e.g. Vercel); the database then lives in /tmp
        pass
    app = FastAPI(title="AURELIS", description="Intelligent operating system for AI companies")
    app.include_router(router)
    app.include_router(extra_router)

    @app.on_event("startup")
    def _startup():
        init_db()

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.exception("Unhandled error on %s", request.url.path)  # logged server-side; no internals leaked
        return JSONResponse({"detail": "Internal error. It has been logged."}, status_code=500)

    app.mount("/static", StaticFiles(directory=FRONTEND), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(FRONTEND / "index.html")

    return app


app = create_app()
if os.environ.get("VERCEL"):  # serverless: lifespan hooks may not run, so prepare the database on load
    init_db()
