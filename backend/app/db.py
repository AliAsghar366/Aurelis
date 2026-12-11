"""Database setup: SQLite locally; PostgreSQL / Amazon RDS in the cloud.

Configuration, first match wins:
  AURELIS_DB_SECRET_ARN + AURELIS_DB_HOST   Amazon RDS; password read from Secrets Manager at connect time (Vercel)
  AURELIS_DB_URL       full SQLAlchemy URL (e.g. postgresql+psycopg://user:pass@host:5432/aurelis)
  AURELIS_DB_SECRET    JSON {"username", "password"} as stored by RDS in AWS Secrets Manager, combined with
                       AURELIS_DB_HOST, AURELIS_DB_PORT (5432) and AURELIS_DB_NAME (aurelis); TLS is required
  on Vercel            sqlite:////tmp/aurelis.db (temporary; use AURELIS_DB_URL for lasting data)
  otherwise            sqlite:///./data/aurelis.db
"""
import json
import os
from urllib.parse import quote_plus

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, DeclarativeBase


def _rds_connect():
    """Connect to Amazon RDS with the password from Secrets Manager (fetched with temporary AWS credentials)."""
    import psycopg
    from .aws import secret_json
    s = secret_json(os.environ["AURELIS_DB_SECRET_ARN"])
    return psycopg.connect(host=os.environ["AURELIS_DB_HOST"], port=int(os.environ.get("AURELIS_DB_PORT", "5432")),
                           dbname=os.environ.get("AURELIS_DB_NAME", "aurelis"), user=s["username"], password=s["password"],
                           sslmode="require", connect_timeout=10,
                           # serverless instances freeze while holding connections; the server closes idle ones so slots are not leaked
                           options="-c idle_session_timeout=20000 -c idle_in_transaction_session_timeout=60000")


def _db_url() -> str:
    if os.environ.get("AURELIS_DB_SECRET_ARN") and os.environ.get("AURELIS_DB_HOST"):
        return "postgresql+psycopg://"
    if os.environ.get("AURELIS_DB_URL"):
        return os.environ["AURELIS_DB_URL"]
    if os.environ.get("AURELIS_DB_SECRET") and os.environ.get("AURELIS_DB_HOST"):
        s = json.loads(os.environ["AURELIS_DB_SECRET"])
        return (f"postgresql+psycopg://{quote_plus(s['username'])}:{quote_plus(s['password'])}"
                f"@{os.environ['AURELIS_DB_HOST']}:{os.environ.get('AURELIS_DB_PORT', '5432')}"
                f"/{os.environ.get('AURELIS_DB_NAME', 'aurelis')}?sslmode=require")
    if os.environ.get("VERCEL"):  # Vercel Functions: only /tmp is writable; data lives per instance
        return "sqlite:////tmp/aurelis.db"
    return "sqlite:///./data/aurelis.db"


DB_URL = _db_url()

if DB_URL.startswith("sqlite"):
    engine = create_engine(DB_URL, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):  # enforce foreign keys (blueprint: data integrity)
        dbapi_conn.execute("PRAGMA foreign_keys=ON")
elif DB_URL == "postgresql+psycopg://":  # RDS via Secrets Manager (Vercel)
    engine = create_engine(DB_URL, creator=_rds_connect, pool_pre_ping=True, pool_size=2, max_overflow=2, pool_recycle=120, pool_timeout=8)  # each serverless instance holds few connections; RDS micro has ~100 slots
else:
    engine = create_engine(DB_URL, pool_pre_ping=True, pool_size=10, max_overflow=10, pool_recycle=1800, pool_timeout=8)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
