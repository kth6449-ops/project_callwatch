"""backend/db/migrations/ 의 SQL을 번호순으로 DB에 적용한다.

파일 NNN_이름.sql 하나가 트랜잭션 하나로 한 번만 실행되고, schema_migrations에
sha256과 함께 기록된다. 이미 적용한 파일은 고치지 않는다. 바꿀 것이 있으면 다음 번호
파일을 새로 만든다.

    cd backend
    python -m app.core.migrate            # 적용 안 된 파일 적용
    python -m app.core.migrate --status   # 목록만 보기
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

from .config import BACKEND
from .db import DatabaseUrlMissing, connect

MIGRATIONS = BACKEND / "db" / "migrations"
_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")


class MigrationMismatch(RuntimeError):
    """schema_migrations의 sha256과 파일 내용이 다르다."""


def files(folder: Path = MIGRATIONS) -> list[Path]:
    found = sorted(p for p in folder.glob("*.sql") if _NAME.match(p.name))
    nums = [p.name[:3] for p in found]
    if len(nums) != len(set(nums)):
        sys.exit(f"마이그레이션 번호가 중복됩니다: {folder}")
    return found


def apply(conn, status_only: bool = False, folder: Path = MIGRATIONS, log=print) -> int:
    """적용한 파일 수를 돌려준다."""
    conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
        version TEXT PRIMARY KEY, name TEXT NOT NULL, sha256 TEXT NOT NULL,
        applied_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    applied = {v: h for v, h in conn.execute("SELECT version, sha256 FROM schema_migrations").fetchall()}
    paths = files(folder)
    changed = [p.name for p in paths if p.name[:3] in applied
               and applied[p.name[:3]] != hashlib.sha256(p.read_text(encoding="utf-8").encode()).hexdigest()]
    if changed and not status_only:
        raise MigrationMismatch("이미 적용된 마이그레이션 파일이 바뀌었습니다: " + ", ".join(changed)
                                + " — 파일을 되돌리고, 바꿀 내용은 다음 번호 파일로 추가하세요. 아무것도 적용하지 않았습니다.")
    done = 0
    for path in paths:
        ver, sql = path.name[:3], path.read_text(encoding="utf-8")
        digest = hashlib.sha256(sql.encode()).hexdigest()
        if ver in applied:
            log(f"  {path.name:<40} " + ("applied" if applied[ver] == digest else "APPLIED BUT FILE CHANGED (새 번호로 추가할 것)"))
            continue
        if status_only:
            log(f"  {path.name:<40} pending")
            continue
        with conn.transaction():
            conn.execute(sql)
            conn.execute("INSERT INTO schema_migrations (version, name, sha256) VALUES (%s, %s, %s)",
                         (ver, path.name, digest))
        log(f"  {path.name:<40} applied now")
        done += 1
    if done == 0 and not status_only:
        log("  nothing to apply")
    return done


def main(argv: list[str]) -> int:
    try:
        with connect() as conn:
            apply(conn, status_only="--status" in argv)
    except DatabaseUrlMissing as e:
        print(e)
        return 2
    except MigrationMismatch as e:
        print(e)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
