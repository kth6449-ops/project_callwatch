"""Supabase DB 접속 점검 (읽기 전용, DB를 바꾸지 않는다).

실행 (저장소 최상위 폴더에서):
    python backend/scripts/check_db.py

.env의 DATABASE_URL로 접속해 다음을 출력한다.
  1. 접속 성공 여부, 서버 버전, 접속 사용자
  2. pgvector 확장: 설치 가능 여부와 설치 여부
  3. public 스키마의 테이블 목록
  4. document_chunk 테이블이 있으면 컬럼과 벡터 차원
"""

import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def main() -> None:
    url = os.getenv("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL이 비어 있습니다. .env에 Session pooler 주소를 넣으세요.")
    if "[YOUR-PASSWORD]" in url:
        sys.exit("주소에 [YOUR-PASSWORD]가 그대로 있습니다. 실제 DB 비밀번호로 바꾸세요.")

    try:
        conn = psycopg.connect(url, connect_timeout=10, sslmode="require")
    except psycopg.OperationalError as e:
        print("접속 실패:")
        print(f"  {str(e).strip().splitlines()[0]}")
        print("\n흔한 원인:")
        print("  - password authentication failed → 비밀번호가 틀림. 특수문자는 URL 인코딩 필요(@ → %40, # → %23)")
        print("  - could not translate host name → 주소 오타, 또는 Direct 주소를 IPv4 망에서 사용")
        print("  - timeout → 포트 확인. Session pooler는 5432")
        sys.exit(1)

    with conn, conn.cursor() as cur:
        cur.execute("select current_user, split_part(version(), ' ', 2)")
        user, ver = cur.fetchone()
        print(f"1. 접속 성공: 사용자 {user}, PostgreSQL {ver}")

        cur.execute(
            "select default_version, installed_version from pg_available_extensions where name = 'vector'"
        )
        row = cur.fetchone()
        if row is None:
            print("2. pgvector: 이 서버에서 사용할 수 없음")
        elif row[1] is None:
            print(f"2. pgvector: 사용 가능(v{row[0]}), 아직 설치 안 됨 → A파트가 create extension vector 필요")
        else:
            print(f"2. pgvector: 설치됨 (v{row[1]})")

        cur.execute(
            "select table_name from information_schema.tables "
            "where table_schema = 'public' order by table_name"
        )
        tables = [r[0] for r in cur.fetchall()]
        print(f"3. public 테이블 {len(tables)}개: {', '.join(tables) if tables else '(없음)'}")

        if "document_chunk" in tables:
            cur.execute(
                "select a.attname, format_type(a.atttypid, a.atttypmod) "
                "from pg_attribute a where a.attrelid = 'public.document_chunk'::regclass "
                "and a.attnum > 0 and not a.attisdropped order by a.attnum"
            )
            cols = cur.fetchall()
            print("4. document_chunk 컬럼:")
            for name, typ in cols:
                print(f"     {name:<12} {typ}")
            cur.execute("select count(*) from document_chunk")
            print(f"   행 수: {cur.fetchone()[0]}")
        else:
            print("4. document_chunk 테이블 없음 → COLLAB.md R-002 (A파트에 생성 요청)")


if __name__ == "__main__":
    main()
