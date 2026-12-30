# utils/korean_foods.py
"""
AI 모델이 영어 이름이나 어종을 자주 틀리는 한국 식품의 이름표.

질문에 나온 식품만 골라 지시문에 붙인다. 회사가 다루는 제품을 여기에 더하면 된다.
"""

KOREAN_FOODS = {
    "김치": "kimchi (fermented napa cabbage, usually seasoned with fish sauce and salted shrimp)",
    "굴비": "dried yellow croaker (fish)",
    "과메기": "semi-dried Pacific saury or herring (fish)",
    "황태": "freeze-dried Alaska pollock (fish)",
    "북어": "dried Alaska pollock (fish)",
    "명란": "salted Alaska pollock roe (fish)",
    "창난젓": "salted fermented Alaska pollock intestines (fish)",
    "쥐포": "dried seasoned filefish (fish)",
    "멸치액젓": "anchovy fish sauce (fish)",
    "까나리액젓": "sand lance fish sauce (fish)",
    "새우젓": "salted fermented shrimp (crustacean shellfish)",
    "게장": "marinated raw crab (crustacean shellfish)",
    "어묵": "fish cake (surimi, usually with wheat flour)",
    "오징어채": "dried shredded squid (mollusk, not fish or crustacean shellfish)",
    "골뱅이": "whelk (mollusk, not crustacean shellfish)",
    "전복": "abalone (mollusk, not crustacean shellfish)",
    "꼬막": "blood cockle (mollusk, not crustacean shellfish)",
    "매생이": "maesaengi (green seaweed)",
    "조미김": "seasoned roasted seaweed (laver)",
    "도토리묵": "acorn jelly",
    "미숫가루": "roasted multigrain powder",
    "청국장": "fast-fermented soybean paste",
    "유자": "yuzu (citron)",
    "번데기": "silkworm pupae",
}


def food_reference(text: str) -> str:
    """text에 나온 한국 식품의 영어 설명을 지시문에 붙일 형태로 돌려준다. 없으면 빈 문자열."""
    lines = [f"- {name} = {english}" for name, english in KOREAN_FOODS.items() if name in text]
    if not lines:
        return ""
    return "Food reference (always use these names):\n" + "\n".join(lines) + "\n"
