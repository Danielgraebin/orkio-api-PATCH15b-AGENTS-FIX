from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from app.core.config import settings

class Base(DeclarativeBase):
    pass

def _normalize_db_url(url: str) -> str:
    # Railway sometimes provides postgres:// which SQLAlchemy doesn't like without driver
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://"):]
    if url.startswith("postgresql://") and "+psycopg2" not in url:
        return "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url

def _get_engine():
    if not settings.DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured")
    url = _normalize_db_url(settings.DATABASE_URL)
    return create_engine(url, pool_pre_ping=True)

engine = _get_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
