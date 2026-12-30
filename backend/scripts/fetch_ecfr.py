# backend/scripts/fetch_ecfr.py
"""eCFR 공식 API에서 21 CFR 조항 본문을 받아 JSON으로 저장한다.

사용법 (backend 폴더에서):
    python scripts/fetch_ecfr.py                  # 전체 파트, 최신 기준일
    python scripts/fetch_ecfr.py --date 2026-12-28
    python scripts/fetch_ecfr.py --parts 101 117 --output /tmp/test.json

공식 목록에 있는 조항이 하나라도 빠지거나 본문이 손실되면 파일을 쓰지 않고 종료 코드 1을 반환한다.
"""
import argparse
import json
import re
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import httpx

API = "https://www.ecfr.gov/api/versioner/v1"
TITLE = 21
BASELINE_ISSUE = "2016-12-31"  # eCFR 버전 기록이 처음 등록된 날. 이날 등록분의 날짜는 실제 개정일이 아니다
DELAY = 0.7  # 요청 사이 간격(초)
DEFAULT_OUTPUT = Path(__file__).parent.parent / "data" / "ecfr_current.json"

# 수집 대상 파트 (docs/data/data-supplement-plan.md 참고)
PARTS = """
1 2 3 4 5 7 10 11 12 13 14 15 16 17 19 20 21 25 50 54 56 58 60 70 71 73 74 80 81 82 99
100 101 102 104 105 106 107 108 109 110 111 112 113 114 115 117 118 119 120 121 123 129
130 131 133 135 136 137 139 145 146 150 155 156 158 160 161 163 164 165 166 168 169 170
171 172 173 174 175 176 177 178 179 180 181 182 184 186 189 190 1210 1230 1240 1250 1271
""".split()

# 본문이 아닌 요소: 제목은 따로 저장하고, CITA는 개정 이력으로 저장한다
NON_BODY = {"HEAD", "CITA"}
BLOCKS = {"P", "FP", "FP-1", "FP-2", "TABLE", "DIV", "EXTRACT", "EDNOTE", "EFFDNOT", "HED", "PSPACE",
          "NOTE", "LI", "UL", "OL", "HD1", "HD2", "HD3", "SCOL2", "CAPTION", "TR"}


def get(client, url, **params):
    """한 번에 하나씩 간격을 두고 요청한다. 요청이 몰리면 API가 안내용 HTML을 돌려주므로 형식도 확인한다."""
    status = None
    for attempt in range(5):
        time.sleep(DELAY if attempt == 0 else 5 * 2 ** attempt)
        try:
            r = client.get(url, params=params)
        except httpx.TransportError as e:
            status = type(e).__name__
            continue
        kind = r.headers.get("content-type", "")
        if r.status_code == 200 and ("xml" in kind or "json" in kind):
            return r
        status = f"HTTP {r.status_code} {kind}"
        if r.status_code in (400, 404):
            break
    raise RuntimeError(f"요청 실패 ({status}): {url} {params}")


def clean(text):
    return re.sub(r"\s+", " ", text).strip()


def inline(el):
    """줄바꿈 없이 이어지는 글자를 모은다. 그림은 글자가 없으므로 자리만 표시한다."""
    out = [el.text or ""]
    for c in el:
        if c.tag == "img":
            out.append(" [image omitted] ")
        elif c.tag == "br":
            out.append(" ")
        elif c.tag == "sup" and not re.match(r"\s*[/⁄]", c.tail or ""):
            # 각주 번호와 지수가 본문 숫자와 섞이지 않게 표시한다 (분수 1/2는 그대로)
            out.append("^" + inline(c).strip())
        else:
            out.append(inline(c))
        out.append(c.tail or "")
    return "".join(out)


def lines(el):
    """문단은 한 줄씩, 표는 행마다 'a | b | c' 한 줄로 바꾼다."""
    if el.tag == "TR":
        return [" | ".join(clean(inline(c)) for c in el)]
    if el.tag == "img":
        return ["[image omitted]"]
    if not any(d.tag in BLOCKS for d in el.iter() if d is not el):
        return [clean(inline(el))]
    out = [clean(el.text or "")]
    for c in el:
        out += lines(c)
        out.append(clean(c.tail or ""))
    return out


def last_amended(history, has_note, versions):
    """최종 개정일. 확인할 수 없으면 None.

    공식 버전 기록에서 최초 등록분 이후의 실질 개정을 찾는다. 없으면 조항 끝의 이력에서 찾되,
    '개정 목록은 따로 보라'는 편집자 주가 있으면 이력이 완전하지 않으므로 쓰지 않는다.
    """
    changed = [v["amendment_date"] for v in versions if v["substantive"] and v["issue_date"] > BASELINE_ISSUE]
    if changed:
        return max(changed)
    if has_note:
        return None
    dates = []
    for m, d, y in re.findall(r"([A-Z][a-z]{2,8})\.? (\d{1,2}), (\d{4})", history):
        try:
            dates.append(datetime.strptime(f"{m[:3]} {d} {y}", "%b %d %Y").strftime("%Y-%m-%d"))
        except ValueError:
            pass
    return max(dates) if dates else None


def official_sections(structure, parts):
    """공식 목록에서 대상 파트의 조항을 순서대로 모은다 (예약 조항 제외)."""
    found = {}

    def walk(node, path):
        kind = node.get("type")
        if kind == "section":
            if path.get("part", {}).get("identifier") in parts and not node.get("reserved"):
                found[node["identifier"]] = (node, path)
            return
        for child in node.get("children") or []:
            walk(child, {**path, kind: node})

    walk(structure, {})
    return found


def letters(text):
    return sum(ch.isalnum() for ch in text)


def build(div, node, path, date, versions):
    section = node["identifier"]
    title = node["label_description"].rstrip(".")
    history = clean(" ".join(inline(c) for c in div if c.tag == "CITA"))
    content = []
    for child in div:
        if child.tag not in NON_BODY:
            content += lines(child)
    content = "\n".join(x for x in content if x)

    # 변환하면서 빠진 글자가 없는지 원문과 비교
    source = sum(letters("".join(c.itertext())) for c in div if c.tag not in NON_BODY)
    kept = letters(content.replace("[image omitted]", ""))

    def name(key):
        n = path.get(key)
        return f"{n['identifier']} {n['label_description']}" if n else None

    has_note = any("Federal Register citations affecting" in "".join(c.itertext()) for c in div)
    amended = last_amended(history, has_note, versions)
    header = [f"Regulation: {TITLE} CFR {section}", f"Title: {title}", f"Part: {name('part')}"]
    if name("subpart"):
        header.append(f"Subpart: {name('subpart')}")
    if amended:
        header.append(f"Last Amended: {amended}")

    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"ecfr:title-{TITLE}:section-{section}")),
        "text": "\n".join(header) + "\n\nContent:\n" + content,
        "title": title,
        "url": f"https://www.ecfr.gov/current/title-{TITLE}/section-{section}",
        "collection": "ecfr",
        "section": section,
        "part": name("part"),
        "subpart": name("subpart"),
        "subchapter": name("subchapter"),
        "last_amended": amended,
        "history": history or None,
        "as_of": date,
    }, source, kept


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", help="기준일 (YYYY-MM-DD). 생략하면 최신")
    ap.add_argument("--parts", nargs="+", default=PARTS)
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    ap.add_argument("--raw-dir", type=Path, help="받은 XML 원본을 보관할 폴더")
    args = ap.parse_args()

    with httpx.Client(timeout=90) as client:
        date = args.date or next(t["up_to_date_as_of"] for t in get(client, f"{API}/titles.json").json()["titles"]
                                 if t["number"] == TITLE)
        wanted = official_sections(get(client, f"{API}/structure/{date}/title-{TITLE}.json").json(), set(args.parts))
        print(f"기준일 {date} | 파트 {len(args.parts)}개 | 공식 목록 {len(wanted)}건", flush=True)

        def fetch(name, url, **params):
            """받은 원본을 보관하고, 이미 받은 것은 다시 요청하지 않는다."""
            path = args.raw_dir / date / name if args.raw_dir else None
            if path and path.exists():
                return path.read_bytes()
            content = get(client, url, **params).content
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            return content

        divs, versions = {}, {}
        for n, part in enumerate(args.parts, 1):
            xml = fetch(f"part-{part}.xml", f"{API}/full/{date}/title-{TITLE}.xml", part=part)
            divs.update({d.get("N"): d for d in ET.fromstring(xml).iter("DIV8")})
            log = json.loads(fetch(f"versions-{part}.json", f"{API}/versions/title-{TITLE}.json", part=part))
            for v in log["content_versions"]:
                if v["date"] <= date:
                    versions.setdefault(v["identifier"], []).append(v)
            if n % 10 == 0 or n == len(args.parts):
                print(f"  {n}/{len(args.parts)} 파트", flush=True)

    docs, problems = [], []
    for section, (node, path) in wanted.items():
        if section not in divs:
            problems.append(f"{section}: 공식 목록에는 있으나 본문을 받지 못함")
            continue
        doc, source, kept = build(divs[section], node, path, date, versions.get(section, []))
        if not source:
            problems.append(f"{section}: 공식 본문이 비어 있음")
        elif kept != source:
            problems.append(f"{section}: 변환 중 글자 손실 ({kept}/{source})")
        docs.append(doc)

    if problems:
        print(f"문제 {len(problems)}건, 파일을 쓰지 않음")
        print("\n".join(f"  {p}" for p in problems[:50]))
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_suffix(".tmp")
    tmp.write_text(json.dumps(docs, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(args.output)
    print(f"저장 {len(docs)}건 -> {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
