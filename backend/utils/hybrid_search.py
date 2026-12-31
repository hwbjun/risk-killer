# utils/hybrid_search.py
"""
벡터 검색과 키워드 검색(BM25) 결과를 등수로 합친다 (Reciprocal Rank Fusion).

두 검색은 점수 단위가 달라 점수를 바로 더할 수 없다. 전에는 컬렉션마다 점수를 0~1로 맞춰 더했는데,
질문과 무관한 컬렉션의 1등도 만점을 받아 맞는 글을 밀어냈다 (DECISIONS.md 결정 20).
"""
from typing import Dict, List

RANK_CONSTANT = 60  # 흔히 쓰는 값. 클수록 등수 차이가 점수에 덜 반영된다


def merge_by_rank(rankings: List[List[Dict]]) -> List[Dict]:
    """
    순위 여러 개를 하나로 합친다. 여러 순위에서 앞에 있는 글일수록 위로 간다.
    
    점수는 모든 순위에서 1등이면 1.0이다. 본문이 같은 글은 한 번만 센다.
    """
    scores, items = {}, {}
    for ranking in rankings:
        unique = {}
        for item in ranking:
            unique.setdefault(item['text'], item)
        for rank, (text, item) in enumerate(unique.items(), 1):
            scores[text] = scores.get(text, 0) + (RANK_CONSTANT + 1) / (RANK_CONSTANT + rank) / len(rankings)
            items.setdefault(text, item)
    
    ordered = sorted(scores, key=scores.get, reverse=True)
    return [{**items[text], 'score': scores[text]} for text in ordered]
