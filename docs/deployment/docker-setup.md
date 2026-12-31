# Docker Setup Guide

## 프로젝트 구조
```
PROJECT_FDA_1021/
├── docker-compose.yml
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py
│   ├── utils/
│   │   ├── agent.py
│   │   ├── tools.py
│   │   ├── orchestrator.py
│   │   ├── memory.py
│   │   ├── collection_strategy.py
│   │   ├── document_store.py
│   │   ├── embeddings.py
│   │   ├── accounts.py (계정과 로그인 기록)
│   │   ├── login.py (로그인 확인과 API)
│   │   └── bm25.py
│   └── evaluation/
│       ├── evaluator.py
│       ├── run_evaluation.py
│       └── test_dataset.py
└── frontend/
    ├── Dockerfile
    ├── package.json
    ├── public/
    │   ├── index.html
    │   ├── manifest.json
    │   └── sw.js (Service Worker)
    └── src/
        ├── App.js
        └── components/
```

## Docker Compose 실행
저장소 폴더의 `.env`에 `POSTGRES_PASSWORD`(영문과 숫자)와 `OPENAI_API_KEY`를 적는다. 처음 한 번은 규정 자료를 DB에 넣어야 백엔드가 켜진다.

```bash
# 처음 한 번: 규정 자료 넣기 (OpenAI 임베딩 요금 약 0.06달러)
docker-compose run --rm backend python scripts/load_documents.py

# 빌드 및 실행
docker-compose up --build

# 처음 한 번: 관리자 계정 만들기 (백엔드가 켜진 상태에서)
docker-compose exec backend python scripts/create_admin.py

# 백그라운드 실행
docker-compose up -d

# 로그 확인
docker-compose logs -f backend
docker-compose logs -f frontend

# 서비스 중지
docker-compose down
```

## 개별 컨테이너 관리
```bash
# 특정 서비스만 재시작
docker-compose restart backend

# 컨테이너 접속
docker-compose exec backend bash
docker-compose exec frontend sh
```

## 트러블슈팅
- 포트 충돌: 다른 서비스가 3000/8002 포트 사용 중인지 확인
- 빌드 실패: requirements.txt, package.json 의존성 확인
- 네트워크 문제: docker network ls로 네트워크 상태 확인
```