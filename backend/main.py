# main.py
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import iterate_in_threadpool, run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Dict, Optional, List
import os
import re
import secrets
from dotenv import load_dotenv
import logging
import json
import asyncio

from utils.agent import FDAAgent
from utils.conversations import ConversationStore
from utils.models import answer_choices, model_label, model_name
import time
from datetime import datetime
from utils.orchestrator import initialize_global_services
from sse_starlette import EventSourceResponse

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="FDA Export Assistant API - ReAct Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:3000,http://localhost:3001"
    ).split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 검색 DB와 모델 설정이 맞는지 시작할 때 확인한다
try:
    FDAAgent()
    conversations = ConversationStore()
    logger.info("FDA ReAct Agent initialized successfully.")
except Exception as e:
    logger.error(f"Failed to initialize FDA Agent: {e}")
    conversations = None

VISITOR_COOKIE = "risk_killer_visitor"

def visitor(request: Request, response: Response) -> str:
    """
    브라우저마다 추측할 수 없는 값을 하나 준다. 로그인이 없는 동안 대화의 주인을 이 값으로 정한다.
    
    쓸 때마다 1년씩 늘어난다. 쿠키를 지우면 저장된 대화를 다시 볼 수 없다.
    """
    value = request.cookies.get(VISITOR_COOKIE, "")
    if not re.fullmatch(r"[\w-]{43}", value, re.ASCII):
        value = secrets.token_urlsafe(32)
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(VISITOR_COOKIE, value, max_age=365 * 24 * 3600, httponly=True, samesite="lax", secure=https)
    return value

def _begin(owner: str, project_id: Optional[int], question: str, model: Optional[str]):
    """앞 대화를 불러온 에이전트와 저장한 질문의 번호. project_id가 없으면 저장하지 않는다"""
    agent = FDAAgent()
    if project_id is None:
        return agent, None
    agent.load_history(conversations.history(owner, project_id))
    return agent, conversations.start(owner, project_id, question, model_label(model or model_name("ANSWER")))

def _finish(turn_id: Optional[int], status: str, answer: str = "", sources: Optional[List[Dict]] = None):
    """답변을 저장한다. 저장에 실패해도 이미 만든 답변은 보여 준다"""
    if turn_id is None:
        return
    try:
        conversations.finish(turn_id, status, answer, sources)
    except Exception as e:
        logger.error(f"답변 저장 실패: {e}")

class ChatRequest(BaseModel):
    message: str
    project_id: Optional[int] = None
    language: Optional[str] = None
    model: Optional[str] = None  # 화면에서 고른 답변 모델

class ChatResponse(BaseModel):
    content: str
    keywords: List[str] = []
    cfr_references: List[Dict] = []
    sources: List[str] = []
    citations: List[Dict] = []  # ← 이 줄 추가!
    model: Optional[str] = None
    # 시간 정보
    responseTime: float = 0
    agentResponseTime: float = 0
    timestamp: str = ""

@app.on_event("startup")
async def startup_event():
    """서버 시작 시 전역 서비스 초기화"""
    initialize_global_services()
    print("🚀 서버 준비 완료!")

@app.get("/")
async def root():
    return {"message": "FDA Export Assistant API - ReAct Agent"}

@app.get("/api/models")
def list_answer_models():
    """화면의 답변 모델 스위치에 쓸 목록"""
    return {"choices": answer_choices()}

def _check_model(model: Optional[str]):
    """정해 둔 모델만 받는다"""
    if model and model not in [c["id"] for c in answer_choices()]:
        raise HTTPException(status_code=400, detail="고를 수 없는 답변 모델입니다.")

def _extract_citations(text: str) -> Dict[str, List]:
    """Very lightweight citation extractor to surface common CFR links."""
    links = []
    sources = []
    keywords = []

    mapping = [
        ("21 CFR 117", "21 CFR 117 - CGMP, Hazard Analysis, and Risk-Based Preventive Controls", "https://www.ecfr.gov/current/title-21/chapter-I/subchapter-B/part-117", ["HACCP", "preventive controls", "CGMP"]),
        ("FSVP", "21 CFR 1 Subpart L - Foreign Supplier Verification Programs (FSVP)", "https://www.ecfr.gov/current/title-21/chapter-I/subchapter-A/part-1/subpart-L", ["FSVP", "importer verification"]),
        ("21 CFR 101", "21 CFR 101 - Food Labeling", "https://www.ecfr.gov/current/title-21/chapter-I/subchapter-B/part-101", ["labeling", "nutrition facts"]),
        ("GRAS", "GRAS Notice Inventory", "https://www.fda.gov/food/generally-recognized-safe-gras/gras-notice-inventory", ["GRAS"]),
    ]

    lower = text.lower()
    for key, title, url, kws in mapping:
        if key.lower() in lower:
            links.append({"title": title, "description": "관련 규정/자료", "url": url})
            sources.append(title)
            keywords.extend(kws)

    return {"cfr_references": links, "sources": sources, "keywords": list(dict.fromkeys(keywords))}


@app.post("/api/chat", response_model=ChatResponse)
def chat(request: ChatRequest, owner: str = Depends(visitor)):
    # 요청 시작 시간
    request_start_time = time.time()

    if not conversations:
        raise HTTPException(status_code=500, detail="Agent is not available.")
    _check_model(request.model)
    turn_id = None
    
    try:
        logger.info(f"프로젝트 {request.project_id}에서 질문 처리: {request.message}")
        agent, turn_id = _begin(owner, request.project_id, request.message, request.model)
        
        # 에이전트 실행 시간 측정
        agent_start_time = time.time()
        agent_response = agent.chat(request.message, model=request.model)
        agent_end_time = time.time()
        
        logger.info("Agent generated a response.")
        
        # agent_response is a dict with content and optional citations
        content = agent_response.get("content") if isinstance(agent_response, dict) else str(agent_response)
        keywords = agent_response.get("keywords", []) if isinstance(agent_response, dict) else []
        cfr_references = agent_response.get("cfr_references", []) if isinstance(agent_response, dict) else []
        sources = agent_response.get("sources", []) if isinstance(agent_response, dict) else []
        
        _finish(turn_id, "done", content, agent_response.get("citations", []))
        
        # Fallback simple extractor if missing
        if not cfr_references:
            extracted = _extract_citations(content)
            keywords = keywords or extracted.get("keywords", [])
            cfr_references = extracted.get("cfr_references", [])
            sources = sources or extracted.get("sources", [])
        
        total_response_time = (time.time() - request_start_time) * 1000
        agent_response_time = (agent_end_time - agent_start_time) * 1000
        
        return ChatResponse(
            content=content,
            keywords=keywords,
            cfr_references=cfr_references,
            sources=sources,
            citations=agent_response.get("citations", []),  # ← 이 줄 추가!
            model=agent_response.get("model"),
            responseTime=total_response_time,
            agentResponseTime=agent_response_time,
            timestamp=datetime.now().isoformat(),
        )
        
    except ValueError as e:
        # 에러 발생 시에도 시간 기록
        error_response_time = (time.time() - request_start_time) * 1000
        logger.warning(f"Handled error in agent: {e}")
        _finish(turn_id, "error")
        return ChatResponse(
            content=str(e),
            responseTime=error_response_time,
            timestamp=datetime.now().isoformat(),
        )
        
    except Exception as e:
        error_response_time = (time.time() - request_start_time) * 1000
        logger.error(f"Error processing agent chat request: {e}", exc_info=True)
        _finish(turn_id, "error")
        
        # 사용자 친화적 에러 메시지
        error_message = "죄송합니다. 요청 처리 중 오류가 발생했습니다. 잠시 후 다시 시도해주세요."
        return ChatResponse(
            content=error_message,
            responseTime=error_response_time,
            timestamp=datetime.now().isoformat(),
        )

class ProjectName(BaseModel):
    name: str

@app.get("/api/projects")
def list_projects(owner: str = Depends(visitor)):
    """이 브라우저에서 만든 프로젝트 목록"""
    return conversations.list(owner)

@app.put("/api/project/{project_id}")
def save_project(project_id: int, project: ProjectName, owner: str = Depends(visitor)):
    """프로젝트를 만들거나 이름을 바꾼다"""
    name = project.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="프로젝트 이름이 비어 있습니다.")
    conversations.save_name(owner, project_id, name)
    return {"message": "저장했습니다."}

@app.get("/api/project/{project_id}/messages")
def project_messages(project_id: int, owner: str = Depends(visitor)):
    """저장된 질문과 답변"""
    return conversations.turns(owner, project_id)

@app.delete("/api/project/{project_id}")
def delete_project(project_id: int, owner: str = Depends(visitor)):
    """프로젝트와 답변 기록을 모두 지운다"""
    conversations.delete(owner, project_id)
    return {"message": "프로젝트가 삭제되었습니다."}

@app.post("/api/project/{project_id}/reset")
def reset_project_conversation(project_id: int, owner: str = Depends(visitor)):
    """프로젝트는 남기고 질문과 답변 기록만 지운다"""
    conversations.clear(owner, project_id)
    return {"message": "대화 히스토리가 초기화되었습니다."}

@app.get("/api/chat/stream")
async def chat_stream(response: Response, query: str, project_id: Optional[int] = None, model: Optional[str] = None,
                      owner: str = Depends(visitor)):
    """SSE를 사용한 스트리밍 채팅 엔드포인트"""
    if not conversations:
        raise HTTPException(status_code=500, detail="Agent is not available.")
    _check_model(model)
    
    logger.info(f"SSE 스트리밍 요청: query='{query}', project_id={project_id}")
    
    async def event_generator():
        """SSE 이벤트를 생성하는 비동기 제너레이터"""
        turn_id, status, answer = None, "stopped", ""
        
        try:
            # 모델과 검색을 기다리는 동안 다른 사람의 요청도 받도록 별도 스레드에서 돌린다
            agent, turn_id = await run_in_threadpool(_begin, owner, project_id, query, model)
            async for event in iterate_in_threadpool(agent.chat_stream(query, model=model)):
                event_type = event.get("type", "message")
                event_data = event.get("data", {})
                
                if event_type == "token":
                    answer += event_data["chunk"]
                elif event_type == "result":
                    # 화면은 result를 받으면 연결을 끊으므로 보내기 전에 저장한다
                    await run_in_threadpool(_finish, turn_id, "done", event_data["content"], event_data["citations"])
                    turn_id = None
                elif event_type == "error":
                    status = "error"
                
                # SSE 형식으로 전송
                yield {
                    "event": event_type,
                    "data": json.dumps(event_data, ensure_ascii=False)
                }
                
                # token 이벤트는 지연 없이 즉시 전송, 나머지는 안정성을 위해 소폭 지연
                if event_type != "token":
                    await asyncio.sleep(0.01)
                
        except Exception as e:
            logger.error(f"SSE 스트리밍 오류: {e}", exc_info=True)
            status = "error"
            yield {
                "event": "error",
                "data": json.dumps({
                    "message": f"처리 중 오류가 발생했습니다: {str(e)}"
                }, ensure_ascii=False)
            }
        finally:
            # 사용자가 답변을 멈추거나 화면을 닫으면 그때까지 쓴 글을 남긴다
            _finish(turn_id, status, answer)
    
    return EventSourceResponse(event_generator(), headers=dict(response.headers))  # visitor가 정한 쿠키를 함께 보낸다

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)