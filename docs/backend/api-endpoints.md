# API Endpoints

## 대화의 주인
로그인이 없으므로 서버가 브라우저마다 `risk_killer_visitor` 쿠키를 준다(HttpOnly, 1년). 아래 엔드포인트는 모두 이 쿠키의 주인이 만든 대화만 다룬다.

- 화면에서 부를 때는 쿠키를 함께 보내야 한다: `fetch(url, { credentials: 'include' })`, `new EventSource(url, { withCredentials: true })`
- https 앞단(리버스 프록시)을 둘 때는 `X-Forwarded-Proto` 헤더를 넘겨야 쿠키에 `Secure`가 붙는다

## Chat Endpoint
### POST /api/chat
채팅 메시지를 받아 ReAct Agent를 통해 FDA 규제 답변을 생성합니다. 화면은 `GET /api/chat/stream`(SSE)이 실패했을 때만 씁니다.

`project_id`를 보내면 앞 대화를 이어서 답하고 기록을 저장합니다. 보내지 않으면 저장하지 않습니다.

**Request:**
```json
{
  "message": "김치 수출 규제에 대해 알려주세요",
  "project_id": 1,
  "language": "ko"
}
```

**Response:**
```json
{
  "content": "김치는 발효식품으로 분류되어...",
  "keywords": ["kimchi", "fermented food"],
  "cfr_references": [
    {
      "title": "21 CFR 101 - Food Labeling",
      "description": "관련 규정/자료",
      "url": "https://www.ecfr.gov/current/title-21/chapter-I/subchapter-B/part-101"
    }
  ],
  "sources": ["21 CFR 101 - Food Labeling"],
  "citations": [],
  "responseTime": 1234.56,
  "agentResponseTime": 1100.23,
  "timestamp": "2024-10-24T14:30:00.000000"
}
```

## Project Management Endpoints

### GET /api/projects
저장된 프로젝트 목록. 최근에 만든 것부터 보냅니다.

```json
[{ "id": 1767168000000, "name": "김치 수출" }]
```

### PUT /api/project/{project_id}
프로젝트를 만들거나 이름을 바꿉니다. 요청 본문은 `{ "name": "김치 수출" }`입니다. 이름은 100자까지 저장합니다.

### GET /api/project/{project_id}/messages
저장된 질문과 답변. 오래된 것부터 보냅니다. 출처의 본문은 DB에만 있고 여기에는 넣지 않습니다.

```json
[
  {
    "id": 1,
    "question": "김치 라벨에 무엇을 적나요?",
    "answer": "...",
    "status": "done",
    "model": "gpt-6.2-sol",
    "citations": [{ "index": 1, "collection": "ecfr", "title": "...", "url": "...", "score": 0.9 }]
  }
]
```

`status`: `running`(만드는 중), `done`(끝남), `stopped`(중지), `error`(오류)

### DELETE /api/project/{project_id}
프로젝트와 그 안의 질문, 답변을 DB에서 지웁니다.

### POST /api/project/{project_id}/reset
프로젝트는 남기고 질문과 답변만 지웁니다.

## Health Check
### GET /
서버 상태 확인용 엔드포인트

**Response:**
```json
{
  "message": "FDA Export Assistant API - ReAct Agent"
}
```

## 주요 특징
- **질문마다 새 에이전트**: 저장된 최근 문답 10개를 불러와 이어서 답변
- **대화 기록 저장**: PostgreSQL의 `conversations`, `turns` 표 (`backend/utils/conversations.py`)
- **응답 시간 측정**: 총 응답 시간과 Agent 실행 시간 별도 제공
- **에러 처리**: 사용자 친화적인 에러 메시지 반환