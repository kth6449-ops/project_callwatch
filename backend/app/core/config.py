"""공용 설정: 저장소 최상위의 .env를 읽는다.

다른 파트도 `from app.core.config import ROOT, env` 로 쓴다. 값은 os.getenv로만 읽고,
비밀값을 코드에 적지 않는다.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[3]          # project_callwatch/
BACKEND = ROOT / "backend"
DATA = ROOT / "data"                                 # .gitignore 대상 (내려받은 원문·캐시)

load_dotenv(ROOT / ".env")


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def database_url() -> str:
    return env("DATABASE_URL")


def sec_user_agent() -> str:
    # Secrets에 따옴표·앞뒤 공백·줄바꿈이 섞여 들어가는 경우가 있어 정리한다
    return " ".join((env("SEC_USER_AGENT") or "").strip().strip("\"'").split())


def sec_cache_dir() -> Path:
    return Path(env("SEC_CACHE_DIR") or DATA / "sec_cache")
