"""tests/collect 공용 설정: 같은 폴더의 collect_fixtures를 import할 수 있게 한다.

실행 (backend/ 에서):
    python -m pytest tests/collect                               # DB 없이 도는 테스트
    TEST_DATABASE_URL=postgresql://... python -m pytest tests/collect   # 마이그레이션이 적용된 테스트 DB 포함
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
