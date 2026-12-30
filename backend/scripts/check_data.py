# backend/scripts/check_data.py
"""컬렉션 JSON을 업로드하기 전에 검사한다. 문제가 있으면 종료 코드 1을 반환한다.

조항 번호가 서로 다른데 본문이 같은 경우는 법령 원문이 같은 것이므로 참고로만 표시한다.

사용법 (backend 폴더에서):
    python scripts/check_data.py data/ecfr_current.json
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

NOTICE = "참고: 다른 조항과 본문이 같음"
MIN_BODY = 40  # 이보다 짧은 본문은 비어 있는 것으로 본다
BOILERPLATE = ("Website Feedback", "Page Not Found", "Enable JavaScript")


def body(doc):
    """머리말(Regulation, Title 등)을 뺀 본문"""
    text = doc.get("text") or ""
    return text.split("Content:", 1)[1].strip() if "Content:" in text else text.strip()


def check(docs):
    found = defaultdict(list)
    ids, bodies = set(), {}
    for i, d in enumerate(docs):
        name = f"{d.get('section') or d.get('id', i)} {d.get('title') or ''}".strip()
        b = body(d)
        if len(b) < MIN_BODY:
            found["본문 없음"].append(name)
        elif b in bodies:
            other, section = bodies[b]
            same_law_text = d.get("section") and section and d["section"] != section
            found[NOTICE if same_law_text else "본문 중복"].append(f"{name} = {other}")
        else:
            bodies[b] = (name, d.get("section"))
        if any(p in b for p in BOILERPLATE):
            found["사이트 안내 문구"].append(name)
        if not d.get("title"):
            found["제목 없음"].append(name)
        if not d.get("url"):
            found["링크 없음"].append(name)
        if d.get("id") in ids:
            found["id 중복"].append(name)
        ids.add(d.get("id"))
    return found


def main():
    failed = False
    for path in map(Path, sys.argv[1:]):
        docs = json.loads(path.read_text(encoding="utf-8"))
        found = check(docs)
        bad = not docs or any(kind != NOTICE for kind in found)
        print(f"{path.name}: {len(docs)}건, {'문제 있음' if bad else '통과'}")
        for kind, names in found.items():
            print(f"  {kind} {len(names)}건: {', '.join(names[:3])}")
        failed |= bad
    return 1 if failed or len(sys.argv) < 2 else 0


if __name__ == "__main__":
    sys.exit(main())
