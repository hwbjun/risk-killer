# utils/bm25.py
"""
키워드 검색(BM25). 드문 단어가 들어 있는 글일수록 높은 점수를 준다.

글이 수천 개라 DB에 맡기지 않고 메모리에서 계산한다. Elasticsearch의 기본 설정과 같은 식이다(k1=1.2, b=0.75).
글이 수십만 개로 늘거나 챗봇을 여러 대로 나누면 PostgreSQL의 pg_textsearch 확장으로 옮긴다.
"""
import math
from collections import Counter, defaultdict
from typing import List, Tuple

import regex

K1, B = 1.2, 0.75
_WORD_BOUNDARY = regex.compile(r"(?V1w)\b")


def tokenize(text: str) -> List[str]:
    """유니코드 규칙으로 단어를 나누고 소문자로 바꾼다."""
    return [t.lower() for t in _WORD_BOUNDARY.split(text) if any(ch.isalnum() for ch in t)]


class Bm25Index:
    def __init__(self, texts: List[str]):
        self.lengths = []
        self.found_in = defaultdict(list)  # 단어 -> [(글 번호, 나온 횟수)]
        for i, text in enumerate(texts):
            tokens = tokenize(text)
            self.lengths.append(len(tokens))
            for token, count in Counter(tokens).items():
                self.found_in[token].append((i, count))
        self.average = sum(self.lengths) / max(len(self.lengths), 1)

    def search(self, query: str) -> List[Tuple[int, float]]:
        """단어가 하나라도 든 글의 (번호, 점수). 점수가 높은 것부터"""
        scores = defaultdict(float)
        for token in tokenize(query):
            found = self.found_in.get(token)
            if not found:
                continue
            rarity = math.log(1 + (len(self.lengths) - len(found) + 0.5) / (len(found) + 0.5))
            for i, count in found:
                length = 1 - B + B * self.lengths[i] / self.average
                scores[i] += rarity * (K1 + 1) * count / (count + K1 * length)
        return sorted(scores.items(), key=lambda x: (-x[1], x[0]))
