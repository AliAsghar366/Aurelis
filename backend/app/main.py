"""AURELIS application entrypoint: API + static frontend."""
import logging
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import threading
from sqlalchemy.exc import DataError as SADataError, TimeoutError as SATimeout, OperationalError as SAOperational

from sqlalchemy import select, text
from starlette.concurrency import run_in_threadpool

from .db import Base, engine, SessionLocal
from .aws import set_request_token
from .api import router
from .api_extra import router as extra_router
from .api_teams import router as teams_router
from . import models as m

log = logging.getLogger("aurelis")
logging.basicConfig(level=logging.INFO)

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def init_db() -> None:
    """Create tables and load the starting workspace once (safe to call repeatedly and concurrently)."""
    lock = None
    if engine.dialect.name == "postgresql":  # several serverless instances may start at once
        lock = engine.connect()
        lock.execute(text("SELECT pg_advisory_lock(424242)"))
    try:
        Base.metadata.create_all(engine)
        _add_missing_columns()
        with SessionLocal() as db:
            empty = db.scalar(select(m.User).limit(1)) is None
        if empty:
            from .seed import seed_database
            seed_database(reset=False)
            log.info("Seeded initial workspace data")
    finally:
        if lock is not None:
            lock.execute(text("SELECT pg_advisory_unlock(424242)"))
            lock.close()


def _add_missing_columns() -> None:
    """Databases created before a column existed get it added (create_all only creates missing tables)."""
    from sqlalchemy import inspect as sa_inspect
    cols = {c["name"] for c in sa_inspect(engine).get_columns("users")}
    if "email" not in cols:
        with engine.begin() as c:
            c.execute(text("ALTER TABLE users ADD COLUMN email VARCHAR(120)"))
            c.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)"))
    for table in ("employees", "projects"):
        if "team_id" not in {c["name"] for c in sa_inspect(engine).get_columns(table)}:
            with engine.begin() as c:
                c.execute(text(f"ALTER TABLE {table} ADD COLUMN team_id INTEGER REFERENCES teams(id)"))
    with SessionLocal() as db:  # databases created before teams existed get the default teams once
        if db.scalar(select(m.Team).limit(1)) is None and db.scalar(select(m.User).limit(1)) is not None:
            from .seed_extra import seed_teams
            seed_teams(db)
            db.commit()


CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
_ready = {"done": False}
_init_lock = threading.Lock()


def init_db_once() -> None:
    with _init_lock:
        if not _ready["done"]:
            init_db()
            _ready["done"] = True


def create_app() -> FastAPI:
    try:
        os.makedirs("data", exist_ok=True)
    except OSError:  # read-only filesystem (e.g. Vercel); the database then lives in /tmp
        pass
    public = bool(os.environ.get("VERCEL"))  # no interactive API docs or schema on the public site
    app = FastAPI(title="AURELIS", description="Intelligent operating system for AI companies",
                  docs_url=None if public else "/docs", redoc_url=None if public else "/redoc", openapi_url=None if public else "/openapi.json")
    app.include_router(router)
    app.include_router(extra_router)
    app.include_router(teams_router)

    @app.on_event("startup")
    def _startup():
        if not os.environ.get("VERCEL"):
            init_db()

    @app.middleware("http")
    async def _vercel_aws(request: Request, call_next):
        set_request_token(request.headers.get("x-vercel-oidc-token"))
        if os.environ.get("VERCEL") and not _ready["done"] and request.url.path.startswith("/api"):
            try:
                await run_in_threadpool(init_db_once)
            except Exception as exc:  # database full or unreachable: tell the client to retry instead of failing hard
                log.warning("Database not ready: %s", type(exc).__name__)
                return JSONResponse({"detail": "The server is busy. Please retry in a moment."}, status_code=503, headers={"Retry-After": "2"})
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        resp.headers.setdefault("Content-Security-Policy", CSP)
        if request.url.path.startswith("/api"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.exception_handler(SAOperational)
    @app.exception_handler(SATimeout)
    async def _busy(request: Request, exc: Exception):
        log.warning("Database busy or unavailable on %s: %s", request.url.path, type(exc).__name__)  # overload: say so quickly instead of hanging
        return JSONResponse({"detail": "The server is busy. Please retry in a moment."}, status_code=503, headers={"Retry-After": "2"})

    @app.exception_handler(OverflowError)
    @app.exception_handler(SADataError)
    async def _bad_value(request: Request, exc: Exception):
        return JSONResponse({"detail": "A value is out of range."}, status_code=422)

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
