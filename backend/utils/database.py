# utils/database.py
"""PostgreSQL 연결. 규정 자료(document_store.py)와 대화 기록(conversations.py)이 같은 DB를 쓴다."""
import os

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url


def connect() -> Engine:
    url = (os.getenv("DATABASE_URL") or "").strip()
    if not url:
        raise ValueError("backend/.env에 DATABASE_URL이 필요합니다. 예) postgresql://사용자:비밀번호@주소:5432/DB이름")
    # 끊긴 연결은 쓰기 전에 확인해 다시 맺는다
    return create_engine(make_url(url).set(drivername="postgresql+psycopg"), pool_size=10, pool_pre_ping=True)
