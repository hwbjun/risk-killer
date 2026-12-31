# API Endpoints

## 로그인
`GET /`, `GET /api/me`, `POST /api/login`을 뺀 모든 엔드포인트는 로그인해야 쓸 수 있다. 계정은 관리자만 만든다. 만드는 법은 `docs/deployment/environment-variables.md`에 있다.

- 로그인하면 `risk_killer_login` 쿠키를 준다(HttpOnly, SameSite=Strict, 8시간). 화면에서 부를 때는 `fetch(url, { credentials: 'include' })`로 쿠키를 함께 보낸다
- 로그인하지 않았으면 401, 임시 비밀번호를 아직 바꾸지 않았거나 관리자가 아니면 403을 보낸다
- 대화는 만든 계정만 다룰 수 있다. 관리자도 다른 사람의 대화를 볼 수 없다
- https 앞단(리버스 프록시)을 둘 때는 `X-Forwarded-Proto` 헤더를 넘겨야 쿠키에 `Secure`가 붙는다
- `LOGIN=off`로 켜면 로그인하지 않는다. 브라우저마다 `risk_killer_visitor` 쿠키(HttpOnly, 1년)를 주고 그 브라우저의 대화만 보여 준다. 아래의 계정 관련 엔드포인트는 404를 보낸다

| 엔드포인트 | 하는 일 | 요청 본문 |
|---|---|---|
| `GET /api/me` | 지금 로그인한 사람. 로그인하지 않았으면 `user`가 null이다 | |
| `POST /api/login` | 로그인. 틀리면 이유를 구별하지 않고 401 | `{ "login", "password" }` |
| `POST /api/logout` | 이 브라우저의 로그인을 끝낸다 | |
| `PUT /api/password` | 내 비밀번호를 바꾼다. 다른 곳의 로그인은 끊긴다 | `{ "current", "new" }` |
| `POST /api/browser-conversations` | 로그인을 붙이기 전에 이 브라우저에서 한 대화를 내 계정으로 옮긴다 | |
| `GET /api/accounts` | 계정 목록 (관리자) | |
| `POST /api/accounts` | 계정을 만들고 임시 비밀번호를 한 번 돌려준다 (관리자) | `{ "login", "name", "is_admin" }` |
| `POST /api/accounts/{id}/reset-password` | 임시 비밀번호를 새로 준다. 로그인은 끊긴다 (관리자) | |
| `PUT /api/accounts/{id}/active` | 계정을 끄거나 켠다. 끄면 로그인이 바로 끊긴다 (관리자) | `{ "active" }` |

## Chat Endpoint
### POST /api/chat
채팅 메시지를 받아 ReAct Agent를 통해 FDA 규제 답변을 생성합니다. 화면은 `POST /api/chat/stream`(SSE)이 실패했을 때만 씁니다.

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

### POST /api/chat/stream
요청 본문은 `POST /api/chat`과 같고, 답변을 SSE로 조금씩 보냅니다. 질문이 서버 접속 기록에 남지 않도록 주소가 아니라 본문으로 받습니다. 이벤트의 종류는 `sse-implementation.md`에 있습니다.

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