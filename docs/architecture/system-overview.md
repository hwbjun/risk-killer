# System Overview

## 전체 구조
```
Frontend (React) → Backend (FastAPI) → ReAct Agent → PostgreSQL (pgvector)
                                    ↓
                            7개 FDA 문서 컬렉션
                                    ↓
                            벡터 검색 + LLM 답변
```

## 핵심 컴포넌트

### Frontend
- **App.js**: 프로젝트 관리, 채팅 UI, PWA 기능
- **Components**: MessageList, InputBar, Sidebar, HelpModal, Citation 관련 컴포넌트 등
- **API 통신**: /api/chat 엔드포인트로 질문 전송

### Backend  
- **main.py**: FastAPI 서버, chat/project 관리 엔드포인트
- **agent.py**: ReAct 프레임워크 기반 자율 판단 에이전트
- **tools.py**: 6개 FDA 문서 컬렉션별 검색 툴 (GRAS, ECFR, DWPE, FSVP, Guidance, USC)
- **orchestrator.py**: 에이전트 오케스트레이션
- **memory.py**: 대화 기록 관리
- **collection_strategy.py**: 컬렉션 선택 전략
- **document_store.py**: 규정 자료 DB(PostgreSQL + pgvector) 검색과 자료 넣기
- **embeddings.py**: 임베딩 모델 선택 (OpenAI 또는 로컬 Qwen)
- **bm25.py**: 키워드 검색

### Data Layer
- **PostgreSQL + pgvector**: 글과 벡터 (7개 컬렉션). `scripts/load_documents.py`로 넣는다
- **모델**: 역할별 설정은 `DECISIONS.md` 2장 참고
- **벡터 검색**: similarity_top_k=5

## 정보 흐름
1. 사용자 질문 입력
2. Agent가 질문 분석 및 적절한 컬렉션 자동 선택
3. 벡터 검색 실행
4. FDA 규제 정보 기반 답변 생성
5. 프론트엔드에 응답 반환 (citations 포함)

## 핵심 특징
- **대화 저장**: 질문, 답변, 그때 쓴 출처를 PostgreSQL에 저장. 브라우저마다 자기 대화만 보임
- **자율적 판단**: Agent가 스스로 적절한 컬렉션 선택
- **한국어 지원**: 한국어 질문을 영어로 변환하여 검색
- **PWA 지원**: 모바일 앱처럼 설치 가능
- **정확성 우선**: 모르면 솔직하게 "모른다" 답변