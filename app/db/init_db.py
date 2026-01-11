from __future__ import annotations

from sqlalchemy import text, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import engine, SessionLocal, Base
from app.db import models  # noqa: F401
from app.db.models import Tenant, Agent, Thread

DEFAULT_AGENT_NAME = "Orkio General"
DEFAULT_AGENT_PROMPT = """You are Orkio, PATROAI’s operational copilot.
Be concise, practical, and action-oriented.
If context is missing, ask ONE short question and provide a best-effort first answer.
"""

def _try_exec(conn, sql: str):
    try:
        conn.execute(text(sql))
    except Exception:
        return

def _ensure_schema():
    # Create tables that don't exist (safe).
    Base.metadata.create_all(bind=engine)

    # Online migrations (idempotent, Railway-safe)
    with engine.begin() as conn:
        _try_exec(conn, 'CREATE EXTENSION IF NOT EXISTS "uuid-ossp";')

        # threads.agent_id (for older DBs)
        _try_exec(conn, 'ALTER TABLE threads ADD COLUMN IF NOT EXISTS agent_id uuid NULL;')
        _try_exec(conn, 'CREATE INDEX IF NOT EXISTS ix_threads_agent_id ON threads (agent_id);')

        # agent_documents table (if DB was created before PATCH15)
        _try_exec(conn, '''
        CREATE TABLE IF NOT EXISTS agent_documents (
            id uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
            tenant_id uuid NOT NULL,
            agent_id uuid NOT NULL,
            document_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_agent_documents UNIQUE (tenant_id, agent_id, document_id)
        );
        ''')
        _try_exec(conn, 'CREATE INDEX IF NOT EXISTS ix_agent_docs_agent ON agent_documents (tenant_id, agent_id);')

def _seed_default_agents():
    db: Session = SessionLocal()
    try:
        tenants = db.execute(select(Tenant)).scalars().all()
        for t in tenants:
            agent = db.execute(select(Agent).where(Agent.tenant_id == t.id, Agent.name == DEFAULT_AGENT_NAME)).scalar_one_or_none()
            if not agent:
                agent = Agent(
                    tenant_id=t.id,
                    name=DEFAULT_AGENT_NAME,
                    system_prompt=DEFAULT_AGENT_PROMPT,
                    model=settings.OPENAI_MODEL or "gpt-4o-mini",
                    temperature=0.4,
                    rag_enabled=True,
                )
                db.add(agent)
                db.commit()
                db.refresh(agent)

            # backfill threads missing agent_id
            threads = db.execute(select(Thread).where(Thread.tenant_id == t.id, Thread.agent_id.is_(None))).scalars().all()
            if threads:
                for th in threads:
                    th.agent_id = agent.id
                db.commit()
    finally:
        db.close()

def init_db():
    if not settings.AUTO_MIGRATE:
        return
    _ensure_schema()
    _seed_default_agents()
