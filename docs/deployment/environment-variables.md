## deployment/environment-variables.md

```markdown
# Environment Variables Guide

## 필수 환경변수

### Backend (.env)
```bash
# OpenAI API
OPENAI_API_KEY=your_openai_api_key_here

# 규정 자료 DB (PostgreSQL + pgvector)
# Docker Compose로 띄울 때는 이 줄 대신 저장소 폴더의 .env에 POSTGRES_PASSWORD(영문과 숫자)를 적는다
DATABASE_URL=postgresql://user:password@localhost:5432/risk_killer

# 임베딩 모델 (비우면 OpenAI text-embedding-3-small)
# 바꾼 뒤에는 python scripts/load_documents.py를 실행해 그 모델의 벡터를 만든다
EMBED_MODEL=
LOCAL_EMBED_URL=

# 로그인. 비우면 로그인해야 쓸 수 있다. 누구나 쓰는 공개 데모에서만 off로 적는다
LOGIN=

# 선택사항
ENVIRONMENT=development
LOG_LEVEL=INFO
```

### Frontend (.env)
```bash
# API 엔드포인트
REACT_APP_API_URL=http://localhost:8002

# 프로덕션 환경에서는
REACT_APP_API_URL=https://your-backend-domain.com
```

## 첫 관리자 계정
로그인을 쓰면 관리자 계정이 하나 있어야 시작할 수 있다. 서버에서 한 번 실행하고, 비밀번호를 직접 입력한다. 관리자가 비밀번호를 잊었을 때도 같은 명령으로 다시 정한다.

```bash
cd backend && python scripts/create_admin.py

# Docker Compose
docker-compose exec backend python scripts/create_admin.py
```

직원 계정은 관리자가 화면의 "계정 관리"에서 만들고 임시 비밀번호를 전해 준다.

## 환경별 설정

### 개발 환경
- Backend: http://localhost:8002
- Frontend: http://localhost:3000
- DB: PostgreSQL + pgvector

### 프로덕션 환경
- Backend: Docker 컨테이너
- Frontend: Docker 컨테이너
- 환경변수: Docker Compose로 주입

## 보안 주의사항
- .env 파일은 절대 Git에 커밋하지 않음
- localhost가 아닌 주소로 열 때는 반드시 https를 쓴다. http로 열면 비밀번호와 대화가 암호화되지 않은 채 오간다
- 화면과 백엔드는 같은 호스트(또는 같은 도메인)에서 연다. 도메인이 다르면 로그인 쿠키가 가지 않는다
- API 키는 팀원과 안전한 채널로 공유
- 프로덕션에서는 환경변수를 컨테이너 런타임에 주입
```
