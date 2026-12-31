# 프로젝트 관리 시스템

## 현재 구조
App.js에서 프로젝트별 대화 관리 시스템 구현

## 주요 기능

### 1. 프로젝트 생성
- 새 프로젝트 버튼 클릭 시 프롬프트로 이름 입력
- 프로젝트가 없을 때 첫 메시지 전송 시 질문을 이름으로 자동 생성

### 2. 프로젝트 선택
- 사이드바에서 프로젝트 클릭 시 해당 프로젝트로 전환
- 각 프로젝트는 독립적인 대화 기록 유지
- 처음 열 때 서버에서 저장된 대화를 불러와 `projectMessages`에 보관
- 보던 프로젝트 번호를 `sessionStorage`에 남겨 새로고침해도 다시 연다. 새 탭은 첫 화면으로 시작한다

### 3. 프로젝트 삭제
- 삭제 버튼 클릭 시 확인 후 삭제
- 서버의 기록까지 지워지며 되돌릴 수 없음
- 마지막 프로젝트 삭제 시 빈 상태로 전환
- 활성 프로젝트 삭제 시 첫 번째 남은 프로젝트 자동 활성화

### 4. 프로젝트 이름 변경
- 프로젝트 이름 옆 연필 아이콘 클릭
- 프롬프트로 새 이름 입력

## 상태 관리
- `projects`: 프로젝트 목록 배열
- `projectMessages`: 프로젝트별 메시지 저장 객체 `{[projectId]: messages[]}`
- `messages`: `projectMessages`에서 지금 프로젝트의 것만 꺼낸 값 (따로 저장하지 않음)
- `updateMessages(projectId, change)`: 메시지를 바꾸는 유일한 방법. 답변 도중 다른 프로젝트로 옮겨도 제자리에 들어간다
- 각 프로젝트는 고유 ID(타임스탬프)로 식별

## 백엔드 연동
- API 호출 시 `project_id` 전달
- 목록, 이름, 대화는 `/api/projects`와 `/api/project/{project_id}`에 저장 (`docs/backend/api-endpoints.md`)
- `/api/project/{project_id}` DELETE 엔드포인트로 프로젝트 삭제
- `/api/project/{project_id}/reset` POST 엔드포인트로 대화 초기화

## 향후 개발 가능한 탭 시스템 (현재 미구현)
- `certificates`: 인증서 분석 탭
- `documents`: 서류 준비 탭
- `checklist`: 최종 체크리스트 탭

탭 시스템 추가 시 고려사항:
1. `activeTab` state 추가
2. `progressSteps` 배열로 탭 정보 관리
3. `renderTabContent()` 함수로 탭별 컨텐츠 렌더링
4. 각 탭별 독립된 상태 관리