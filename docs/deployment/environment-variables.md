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
- API 키는 팀원과 안전한 채널로 공유
- 프로덕션에서는 환경변수를 컨테이너 런타임에 주입
```
