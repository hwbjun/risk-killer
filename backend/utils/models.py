# utils/models.py
"""
챗봇이 쓰는 LLM을 한곳에서 정한다. backend/.env에서 바꿀 수 있고, 비워 두면 기본값을 쓴다.

- HELPER_MODEL: 보조 작업 (제품명, 제품 분해, 검색어, 영어 확장, 수입경보 판정)
- ROUTER_MODEL: 질문에 맞는 컬렉션 고르기
- AGENT_MODEL:  추가 검색 단계 (기본값 off = 쓰지 않음, 켜려면 gpt-6-luna. 도구 호출이 필요해 로컬 서버로는 안 됨)
- ANSWER_MODEL: 답변 쓰기

앞에 "local:"을 붙이면 LOCAL_LLM_URL의 서버를 쓴다. 예) HELPER_MODEL=local:qwen36-27b-awq
"""
import os

import httpx
from llama_index.llms.openai import OpenAI
from llama_index.llms.openai.utils import ALL_AVAILABLE_MODELS, CHAT_MODELS, O1_MODELS
from llama_index.llms.openai_like import OpenAILike

LOCAL_PREFIX = "local:"
DEFAULTS = {
    "HELPER": "gpt-6-luna",
    "ROUTER": "gpt-6-luna",
    "AGENT": "off",
    "ANSWER": "gpt-6.2-sol",
}

# OpenAI 추론 모델이 답하기 전에 생각하는 정도. 다른 모델에는 적용되지 않는다.
# 보조 작업은 none으로 하면 필요한 수입경보를 놓치는 때가 있다. 추가 검색 단계는 none이어야 도구를 부를 수 있다.
REASONING = {"HELPER": "low", "ROUTER": "low", "AGENT": "none", "ANSWER": "low"}

# llama-index-llms-openai 0.9.1이 아직 모르는 OpenAI 모델. 등록하지 않으면 "Unknown model" 오류가 난다.
# 값은 입력 길이(토큰)다. 272K를 넘으면 요금이 올라 거기까지만 적었다.
NEW_OPENAI_MODELS = {"gpt-6.2-sol": 272000, "gpt-6.1-terra": 272000}
for _table in (O1_MODELS, ALL_AVAILABLE_MODELS, CHAT_MODELS):
    for _name, _context in NEW_OPENAI_MODELS.items():
        _table.setdefault(_name, _context)


MODEL_LABELS = {"local:qwen36-27b-awq": "Qwen 3.6 27B"}

# 로컬 서버가 무관한 글을 3만 자 넘게 보낸 적이 있어 답변 길이를 막는다. 정상 답변은 이 절반을 넘지 않는다.
LOCAL_ANSWER_TOKENS = 3000


def model_name(role: str) -> str:
    return (os.getenv(f"{role}_MODEL") or "").strip() or DEFAULTS[role]


def extra_search_enabled() -> bool:
    return model_name("AGENT").lower() != "off"


def _local_url() -> str:
    url = (os.getenv("LOCAL_LLM_URL") or "").strip().rstrip("/")
    if not url:
        raise ValueError("로컬 모델을 쓰려면 backend/.env에 LOCAL_LLM_URL이 필요합니다.")
    return url


def _local_key() -> str:
    # 키가 없는 서버라도 빈 값이면 openai 라이브러리가 오류를 낸다
    return (os.getenv("LOCAL_LLM_KEY") or "").strip() or "EMPTY"


def create_llm(role: str, max_tokens: int = None, name: str = None, **openai_options):
    """역할에 맞는 LLM을 만든다. openai_options는 OpenAI 모델에만 적용한다."""
    name = name or model_name(role)
    if name.startswith(LOCAL_PREFIX):
        return OpenAILike(
            model=name[len(LOCAL_PREFIX):],
            api_base=_local_url(),
            api_key=_local_key(),
            is_chat_model=True,
            context_window=49152,
            temperature=0,
            max_tokens=max_tokens,
            timeout=120.0,
            max_retries=2,
            # 생각하는 과정이 답변에 섞여 나오지 않게 끈다
            additional_kwargs={"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}},
        )
    return OpenAI(
        model=name,
        temperature=0,
        api_key=os.getenv("OPENAI_API_KEY"),
        max_tokens=max_tokens,
        **{"reasoning_effort": REASONING[role], **openai_options},
    )


def model_label(name: str) -> str:
    """화면에 보여 줄 모델 이름"""
    return MODEL_LABELS.get(name, name.removeprefix(LOCAL_PREFIX))


def answer_choices() -> list:
    """
    화면에서 고를 수 있는 답변 모델. 첫 번째가 기본값이다.

    로컬 모델은 보조 작업에 이미 쓰고 있을 때만 넣는다. 없으면 하나뿐이라 화면이 스위치를 숨긴다.
    """
    names = [model_name("ANSWER")]
    helper = model_name("HELPER")
    if helper.startswith(LOCAL_PREFIX) and helper not in names:
        names.append(helper)
    return [{"id": n, "label": model_label(n), "trial": n != names[0]} for n in names]


def create_answer_llm(name: str = None):
    """답변을 쓰는 LLM. name을 주지 않으면 ANSWER_MODEL을 쓴다."""
    name = name or model_name("ANSWER")
    max_tokens = LOCAL_ANSWER_TOKENS if name.startswith(LOCAL_PREFIX) else 8000
    return create_llm("ANSWER", max_tokens=max_tokens, name=name)


def check_local_server():
    """
    로컬 모델을 쓰는데 서버가 응답하지 않으면 오류를 낸다.

    보조 작업은 실패해도 기본값으로 넘어가므로, 확인하지 않으면 엉뚱한 자료로 답하게 된다.
    회사 정보가 모르는 사이에 나가지 않도록 OpenAI로 자동 전환하지 않는다.
    """
    if not any(model_name(role).startswith(LOCAL_PREFIX) for role in DEFAULTS):
        return
    try:
        httpx.get(
            f"{_local_url()}/models", headers={"Authorization": f"Bearer {_local_key()}"}, timeout=5
        ).raise_for_status()
    except httpx.HTTPError as e:
        print(f"❌ 로컬 모델 서버 확인 실패: {type(e).__name__}")
        raise RuntimeError("로컬 모델 서버에 연결할 수 없습니다. 서버 상태를 확인해 주세요.") from None
