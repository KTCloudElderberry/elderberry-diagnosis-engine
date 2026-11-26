import os

# 테스트 중에는 파일 DB를 만들지 않고, 복구 엔진으로 실제 요청을 보내지 않음
os.environ.setdefault("DB_PATH", ":memory:")
os.environ.setdefault("DRY_RUN", "1")