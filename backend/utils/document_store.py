# utils/document_store.py
"""
규정 자료를 보관하고 찾는다. 저장소를 다른 것으로 바꿀 때는 이 파일만 고치면 된다.

- 글과 벡터: PostgreSQL + pgvector. 주소는 DATABASE_URL, 자료는 scripts/load_documents.py로 넣는다
- 벡터는 모델별로 따로 저장한다. 회사용(Qwen)과 공개 데모용(OpenAI)을 함께 두고 EMBED_MODEL로 고른다
- 벡터 색인은 만들지 않고 전부 비교한다. 글이 수천 개라 충분히 빠르고 빠뜨리는 글이 없다.
  4,096칸 벡터는 pgvector의 색인을 쓸 수도 없다(최대 4,000칸)
- 키워드 검색은 시작할 때 글을 읽어 메모리에서 계산한다(utils/bm25.py)
"""
import json
import os
from itertools import islice
from typing import Dict, Iterable, List, Tuple

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

from utils.bm25 import Bm25Index
from utils.embeddings import embed_model

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS documents (
    id          text PRIMARY KEY,
    collection  text NOT NULL,
    title       text NOT NULL,
    url         text NOT NULL,
    text        text NOT NULL,
    meta        jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS documents_collection ON documents (collection);
CREATE TABLE IF NOT EXISTS document_vectors (
    document_id text NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    model       text NOT NULL,
    embedding   vector NOT NULL,
    PRIMARY KEY (document_id, model)
)
"""

VECTOR_SEARCH = text("""
SELECT d.text, d.title, d.url, 1 - (v.embedding <=> CAST(:vector AS vector)) AS score
FROM document_vectors v JOIN documents d ON d.id = v.document_id
WHERE v.model = :model AND d.collection = :collection
ORDER BY v.embedding <=> CAST(:vector AS vector), d.id
LIMIT :limit
""")


def connect() -> Engine:
    url = (os.getenv("DATABASE_URL") or "").strip()
    if not url:
        raise ValueError("backend/.env에 DATABASE_URL이 필요합니다. 예) postgresql://사용자:비밀번호@주소:5432/DB이름")
    # 끊긴 연결은 쓰기 전에 확인해 다시 맺는다
    return create_engine(make_url(url).set(drivername="postgresql+psycopg"), pool_size=10, pool_pre_ping=True)


def to_vector(values: Iterable[float]) -> str:
    return "[" + ",".join("%.9g" % v for v in values) + "]"


class DocumentStore:
    """챗봇이 쓰는 검색"""

    def __init__(self):
        self.engine = connect()
        self.model = embed_model()
        with self.engine.connect() as c:
            if not c.scalar(text("SELECT to_regclass('document_vectors')")):
                raise RuntimeError("DB에 규정 자료가 없습니다. scripts/load_documents.py를 먼저 실행하세요.")
            rows = c.execute(text("SELECT collection, title, url, text FROM documents ORDER BY collection, id")).mappings().all()
            missing = len(rows) - c.scalar(text("SELECT count(*) FROM document_vectors WHERE model = :m"), {"m": self.model})
        if not rows or missing:
            raise RuntimeError(f"글 {len(rows)}개 중 {missing}개에 {self.model} 벡터가 없습니다. scripts/load_documents.py를 실행하세요.")

        self.all_documents = [dict(r) for r in rows]
        self.documents: Dict[str, List[dict]] = {}
        for d in self.all_documents:
            self.documents.setdefault(d["collection"], []).append(d)
        self.keyword_index = Bm25Index([d["text"] for d in self.all_documents])

    def vector_search(self, collection: str, vector: List[float], limit: int = 5) -> List[Dict]:
        """뜻이 가까운 글. 점수는 코사인 유사도"""
        with self.engine.connect() as c:
            rows = c.execute(VECTOR_SEARCH, {
                "vector": to_vector(vector), "model": self.model, "collection": collection, "limit": limit
            }).mappings()
            return [dict(r) for r in rows]

    def keyword_search(self, collections: List[str], query: str, limit: int = 20) -> List[Dict]:
        """고른 컬렉션 전체에서 같은 단어가 든 글. 점수는 BM25"""
        found = ({**self.all_documents[i], "score": score} for i, score in self.keyword_index.search(query))
        return list(islice((d for d in found if d["collection"] in collections), limit))


# --- 자료 넣기 (scripts/load_documents.py에서 쓴다) ---

def replace_documents(engine: Engine, docs: List[dict]) -> Tuple[int, int]:
    """
    DB의 글을 docs와 똑같이 맞춘다. (넣은 수, 지운 수)를 돌려준다.

    바뀌지 않은 글은 벡터까지 그대로 두고, 바뀐 글은 지웠다가 다시 넣어 벡터를 새로 만들게 한다.
    """
    new = {d["id"]: d for d in docs}
    if len(new) != len(docs):
        raise ValueError("id가 겹치는 글이 있습니다.")
    with engine.begin() as c:
        for statement in SCHEMA.split(";"):
            c.execute(text(statement))
        old = {r["id"]: dict(r) for r in c.execute(text("SELECT id, collection, title, url, text, meta FROM documents")).mappings()}
        gone = [i for i in old if old[i] != new.get(i)]
        added = [d for i, d in new.items() if old.get(i) != d]
        if gone:
            c.execute(text("DELETE FROM documents WHERE id = ANY(:ids)"), {"ids": gone})
        if added:
            c.execute(
                text("INSERT INTO documents (id, collection, title, url, text, meta) "
                     "VALUES (:id, :collection, :title, :url, :text, CAST(:meta AS jsonb))"),
                [{**d, "meta": json.dumps(d["meta"], ensure_ascii=False)} for d in added],
            )
    return len(added), len(gone)


def texts_without_vector(engine: Engine, model: str) -> Dict[str, List[str]]:
    """아직 벡터가 없는 글과 그 글의 id들. 내용이 같은 글은 벡터를 한 번만 만든다."""
    query = text("SELECT id, text FROM documents d WHERE NOT EXISTS "
                 "(SELECT 1 FROM document_vectors v WHERE v.document_id = d.id AND v.model = :m) ORDER BY id")
    found: Dict[str, List[str]] = {}
    with engine.connect() as c:
        for r in c.execute(query, {"m": model}).mappings():
            found.setdefault(r["text"], []).append(r["id"])
    return found


def save_vectors(engine: Engine, model: str, vectors: List[Tuple[str, Iterable[float]]]):
    """(글 id, 벡터) 목록을 저장한다."""
    with engine.begin() as c:
        c.execute(
            text("INSERT INTO document_vectors (document_id, model, embedding) VALUES (:id, :model, CAST(:vector AS vector))"),
            [{"id": i, "model": model, "vector": to_vector(v)} for i, v in vectors],
        )
