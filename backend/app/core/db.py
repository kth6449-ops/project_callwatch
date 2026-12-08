"""공용 DB 연결 (Supabase PostgreSQL).

    from app.core.db import connect
    with connect() as conn:
        conn.execute("SELECT 1")

Supabase는 Session pooler 주소(IPv4)를 쓴다. prepare_threshold=None은 pooler에서
prepared statement 오류를 피하기 위한 설정이다.
"""
from __future__ import annotations

from .config import database_url


class DatabaseUrlMissing(RuntimeError):
    pass


def connect(url: str | None = None, autocommit: bool = True):
    import psycopg

    url = url or database_url()
    if not url.startswith(("postgres://", "postgresql://")):
        raise DatabaseUrlMissing("DATABASE_URL이 비어 있거나 PostgreSQL 주소가 아닙니다 (.env 확인)")
    return psycopg.connect(url, autocommit=autocommit, prepare_threshold=None, connect_timeout=20)
