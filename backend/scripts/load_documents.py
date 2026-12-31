# backend/scripts/load_documents.py
"""data 폴더의 규정 자료를 PostgreSQL(pgvector)에 넣고 벡터를 만든다. 자료나 EMBED_MODEL을 바꾸면 다시 실행한다.

바뀐 글만 넣고, 벡터가 없는 글만 새로 만든다. 도중에 멈춰도 다시 실행하면 이어서 한다.
DATABASE_URL과 EMBED_MODEL은 backend/.env에서 읽는다. 벡터를 만들 때 OpenAI 모델이면 요금이 든다(전체 약 0.06달러).

사용법 (backend 폴더에서):
    python scripts/load_documents.py
    python scripts/load_documents.py --no-vectors    # 글만 넣는다
"""
import json
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import tiktoken
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
from scripts.chunk_data import chunk_all
from utils.database import connect
from utils.document_store import replace_documents, save_vectors, texts_without_vector
from utils.embeddings import embed_model, embed_texts

# 컬렉션마다 쓰는 파일과, 검색용 조각으로 나눌지 여부
SOURCES = {
    "ecfr": ("ecfr_current.json", True),
    "usc": ("usc_export.json", True),
    "dwpe": ("dwpe_export.json", False),
    "fsvp": ("fsvp_export.json", False),
    "gras": ("gras_export.json", False),
    "guidance": ("guidance_export.json", False),
    "rpm": ("rpm_export.json", False),
}
# FDA 안내서가 옛 번호로 인용하는 조항과 지금 번호. 내용과 항 번호는 그대로다
# 101.105 -> 101.7: 2016-08-29 관보 81 FR 59129
RENUMBERED = {"101.105": "101.7"}
MAX_TOKENS = 8191  # 임베딩 모델이 한 번에 읽는 길이. 넘는 글은 앞부분만 벡터에 담긴다


def add_current_number(text):
    """옛 조항 번호를 지금 번호로 바꾸고 옛 번호를 덧붙인다. 예) 101.105(a) -> 101.7(a) [formerly 101.105(a)]"""
    for old, new in RENUMBERED.items():
        text = re.sub(rf"(?<![\d.]){re.escape(old)}(?!\d)((?:\([a-z0-9]+\))*)", rf"{new}\1 [formerly {old}\1]", text)
    return text


def read_documents():
    """모든 컬렉션을 읽는다. 글, 제목, 주소가 모두 같은 것은 하나만 남긴다."""
    docs, seen = [], set()
    for collection, (name, split) in SOURCES.items():
        rows = json.loads((BACKEND / "data" / name).read_text(encoding="utf-8"))
        for r in chunk_all(rows) if split else rows:
            if collection == "guidance":
                r = {**r, "text": add_current_number(r["text"])}
            key = (collection, r["text"], r["title"], r["url"])
            if key in seen:
                continue
            seen.add(key)
            meta = {k: v for k, v in r.items() if k not in ("id", "text", "title", "url", "collection")}
            docs.append({"id": f"{collection}:{r['id']}", "collection": collection, "title": r["title"],
                         "url": r["url"] or "", "text": r["text"], "meta": meta})
    return docs


def make_batches(texts):
    """길이가 비슷한 글끼리 묶는다. 한 묶음은 32개, 약 9,000토큰까지."""
    encoding = tiktoken.get_encoding("cl100k_base")
    sized = []
    for t in texts:
        tokens = encoding.encode_ordinary(t)
        sized.append((t, encoding.decode(tokens[:MAX_TOKENS]) if len(tokens) > MAX_TOKENS else t, min(len(tokens), MAX_TOKENS)))
    batch = []
    for item in sorted(sized, key=lambda x: x[2]):
        if batch and (len(batch) >= 32 or (len(batch) + 1) * item[2] > 9000):
            yield batch
            batch = []
        batch.append(item)
    if batch:
        yield batch


def main():
    load_dotenv(BACKEND / ".env")
    engine = connect()
    docs = read_documents()
    added, removed = replace_documents(engine, docs)
    print(f"글 {len(docs)}개 {dict(Counter(d['collection'] for d in docs))} | 넣음 {added}, 지움 {removed}", flush=True)
    if "--no-vectors" in sys.argv:
        return

    model = embed_model()
    missing = texts_without_vector(engine, model)
    batches = list(make_batches(missing))
    print(f"{model}: 벡터를 만들 글 {len(missing)}개, 묶음 {len(batches)}개", flush=True)

    def run(batch):
        vectors = embed_texts([short for _, short, _ in batch])
        save_vectors(engine, model, [(i, v) for (full, _, _), v in zip(batch, vectors) for i in missing[full]])

    with ThreadPoolExecutor(2) as pool:  # 임베딩 서버를 함께 쓰므로 동시에 2개까지만 보낸다
        for n, job in enumerate(as_completed([pool.submit(run, b) for b in batches]), 1):
            job.result()
            if n % 50 == 0 or n == len(batches):
                print(f"  {n}/{len(batches)} 묶음", flush=True)
    print("완료")


if __name__ == "__main__":
    main()
