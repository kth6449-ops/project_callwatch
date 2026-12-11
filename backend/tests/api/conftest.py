"""tests/api 공용 설정. 앱을 import하면 B의 Gemini 클라이언트가 만들어지므로, 키가 없는 환경(CI)에서는 자리값을 넣는다.
이 테스트들은 Gemini를 호출하지 않는다."""
import os

os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")
