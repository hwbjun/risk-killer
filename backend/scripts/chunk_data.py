# backend/scripts/chunk_data.py
"""조항 단위 JSON을 검색용 조각으로 나눈다. load_documents.py가 자료를 넣을 때 쓴다.

답변을 만들 때 문서당 앞 3,000자만 LLM에 전달하므로 조각도 3,000자를 넘지 않게 한다.
문단과 표의 행 중간에서는 자르지 않고, 조각마다 조항 번호·제목과 상위 항목을 붙인다.

사용법 (backend 폴더에서):
    python scripts/chunk_data.py data/ecfr_current.json 결과파일.json
    python scripts/chunk_data.py data/usc_export.json 결과파일.json
"""
import json
import re
import sys
import uuid
from pathlib import Path

LIMIT = 3000
CONTEXT = 160  # 상위 항목을 몇 글자까지 보여 줄지


def split_long(line, size):
    """한 문단이 너무 길면 문장 단위로, 그래도 길면 단어 단위로 나눈다."""
    out, cur = [], ""
    for piece in re.split(r"(?<=[.;:]) ", line):
        while len(piece) > size:
            cut = piece.rfind(" ", 0, size)
            cut = cut if cut > 0 else size
            if cur:
                out.append(cur)
                cur = ""
            out.append(piece[:cut])
            piece = piece[cut:].strip()
        if cur and len(cur) + 1 + len(piece) > size:
            out.append(cur)
            cur = piece
        else:
            cur = f"{cur} {piece}".strip()
    return out + ([cur] if cur else [])


def top_items(lines):
    """줄마다 속한 최상위 항목 '(a) ...' 줄 번호. (i)는 로마 숫자일 수 있어 뒤에 (ii)가 먼저 나오면 하위로 본다."""
    owner, current, expected = [], None, "a"
    for i, line in enumerate(lines):
        m = re.match(r"\(([a-z])\)", line)
        if m and m.group(1) == expected:
            following = next((x for x in lines[i + 1:] if re.match(r"\((ii|j)\)", x)), "")
            if expected != "i" or not following.startswith("(ii)"):
                current, expected = i, chr(ord(expected) + 1)
        owner.append(current)
    return owner


def chunk(doc):
    head, content = doc["text"].split("\n\nContent:\n", 1)
    first, rest = head.split("\n", 1)
    lines = content.split("\n")
    owner = top_items(lines)
    room = LIMIT - len(head) - CONTEXT - 60

    pieces, cur, start = [], [], 0  # pieces: (첫 줄 번호, 앞에 반복할 표 머리글, 줄 목록)
    repeat, table = [], None
    for i, line in enumerate(lines):
        is_row = " | " in line
        table = (table if table is not None else i) if is_row else None
        for part in split_long(line, room // 2) if len(line) > room // 2 else [line]:
            if cur and sum(len(x) + 1 for x in repeat + cur) + len(part) > room:
                pieces.append((start, repeat, cur))
                # 표 중간에서 나뉘면 머리글 두 줄을 다음 조각에 반복한다
                header = lines[table:table + 2] if is_row and i >= table + 2 else []
                cur, repeat, start = [], header if sum(map(len, header)) < room // 3 else [], i
            cur.append(part)
    pieces.append((start, repeat, cur))

    out = []
    for n, (start, repeat, body) in enumerate(pieces, 1):
        title_line = first if len(pieces) == 1 else f"{first} [{n}/{len(pieces)}]"
        text = f"{title_line}\n{rest}\n"
        up = owner[start]
        if up is not None and up != start:
            text += f"Under: {lines[up][:CONTEXT]}\n"
        text += "\nContent:\n" + "\n".join(repeat + body)
        out.append({**{k: v for k, v in doc.items() if k != "history"}, "text": text, "chunk": n, "chunks": len(pieces),
                    "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{doc['id']}:{n}")), "_repeat": len(repeat)})
    return out


def chunk_all(docs):
    """모든 문서를 나누고, 나눈 조각을 이어 붙이면 원문과 같은지 확인한다."""
    chunks = []
    for d in docs:
        # 기존 export 파일은 "Content: 본문"처럼 한 줄로 이어져 있어 형식을 맞춘다
        d = {**d, "text": re.sub(r"\n\nContent:\s", "\n\nContent:\n", d["text"], count=1)}
        parts = chunk(d)
        joined = "".join("\n".join(p["text"].split("\nContent:\n", 1)[1].split("\n")[p["_repeat"]:]) for p in parts)
        if re.sub(r"\s", "", joined) != re.sub(r"\s", "", d["text"].split("\n\nContent:\n", 1)[1]):
            raise SystemExit(f"{d.get('section') or d['title']}: 나누는 중 내용이 달라짐")
        chunks += parts
    for c in chunks:
        del c["_repeat"]
    longest = max(len(c["text"]) for c in chunks)
    if longest > LIMIT:
        raise SystemExit(f"{longest}자 조각이 있음 (제한 {LIMIT}자)")
    return chunks


def main():
    source, target = map(Path, sys.argv[1:3])
    docs = json.loads(source.read_text(encoding="utf-8"))
    chunks = chunk_all(docs)
    target.write_text(json.dumps(chunks, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(docs)}건 -> 조각 {len(chunks)}개 (가장 긴 조각 {max(len(c['text']) for c in chunks)}자) -> {target}")


if __name__ == "__main__":
    main()
