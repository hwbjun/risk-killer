# utils/embeddings.py
"""
글과 질문을 벡터로 바꾼다. backend/.env의 EMBED_MODEL로 모델을 고른다.
자료에 붙인 벡터와 질문의 벡터는 같은 모델로 만들어야 하므로, 모델을 바꾸면 scripts/load_documents.py를 다시 실행한다.

- text-embedding-3-small (기본값): OpenAI. 공개 데모에서 쓴다
- local:qwen3-embedding-8b: LOCAL_EMBED_URL의 서버. 질문이 밖으로 나가지 않는다
  요청 형식: POST /api/encode {"texts": ["글", ...]} -> {"embeddings": [[숫자, ...], ...]}
"""
import os
import re
import time
from typing import List

import httpx
from openai import OpenAI

from utils.models import LOCAL_PREFIX

DEFAULT_MODEL = "text-embedding-3-small"

# Qwen3-Embedding은 질문 앞에 안내문을 붙여 쓰게 되어 있다. 제품 질문으로 수입경보를 찾을 때만 붙이지 않는다.
# 붙이면 필요한 경보를 놓쳤다 (DECISIONS.md 결정 18, 20)
QUESTION_INSTRUCTION = (
    "Instruct: Given a question about U.S. food import regulations, "
    "retrieve passages that answer the question\nQuery:"
)


def _setting() -> str:
    return (os.getenv("EMBED_MODEL") or "").strip() or DEFAULT_MODEL


def embed_model() -> str:
    """벡터와 함께 저장하는 모델 이름"""
    return _setting().removeprefix(LOCAL_PREFIX)


def embed_texts(texts: List[str]) -> List[List[float]]:
    """글을 그대로 벡터로 바꾼다."""
    if _setting().startswith(LOCAL_PREFIX):
        return _embed_local(texts)
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), max_retries=5)
    return [d.embedding for d in client.embeddings.create(input=texts, model=embed_model()).data]


def as_question(question: str) -> str:
    """질문을 벡터로 바꾸기 전에 모델에 맞는 안내문을 붙인다."""
    return QUESTION_INSTRUCTION + question if embed_model().startswith("qwen3-embedding") else question


def _embed_local(texts: List[str], tries: int = 3) -> List[List[float]]:
    url = re.sub(r"(/api/.*|/+)$", "", (os.getenv("LOCAL_EMBED_URL") or "").strip())
    if not url:
        raise ValueError("로컬 임베딩을 쓰려면 backend/.env에 LOCAL_EMBED_URL이 필요합니다.")
    for attempt in range(1, tries + 1):
        try:
            r = httpx.post(f"{url}/api/encode", json={"texts": texts}, timeout=120)
            r.raise_for_status()
            vectors = r.json()["embeddings"]
            if len(vectors) == len(texts):
                return vectors
            error = "벡터 수가 다름"
        except (httpx.HTTPError, ValueError, KeyError) as e:
            error = type(e).__name__  # 오류 전문에는 서버 주소가 들어 있어 종류만 남긴다
        if attempt < tries:
            time.sleep(attempt)
    print(f"❌ 임베딩 서버 오류: {error}")
    raise RuntimeError("임베딩 서버에 연결할 수 없습니다. 서버 상태를 확인해 주세요.")
