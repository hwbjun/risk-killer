// frontend/src/api.js
// 서버를 부르는 함수들

// API URL 가져오기 헬퍼 함수
const getApiUrl = () => {
  // 빌드 시점 REACT_APP_API_URL이 있으면 그대로 사용 (로컬 개발용)
  if (process.env.REACT_APP_API_URL) {
    return process.env.REACT_APP_API_URL;
  }

  // 런타임 window.location 기반 동적 판단 (EC2 프로덕션 등)
  const origin = window.location.origin;

  // IP 직접 접속: :3001 → :8002 (docker-compose 포트 매핑과 일치)
  if (origin.includes(':3001')) {
    return origin.replace(':3001', ':8002');
  }

  // 도메인 접속: Nginx 리버스 프록시 뒤에 있다고 가정 → origin 그대로
  return origin;
};

// 로그인이 끝났다는 신호. LoginGate가 듣고 로그인 화면을 보여 준다
export const SIGNED_OUT = 'signed-out';

// 서버는 쿠키로 사람을 구분하므로 요청마다 쿠키를 함께 보낸다
const request = async (path, options) => {
  const response = await fetch(`${getApiUrl()}${path}`, { credentials: 'include', ...options });
  if (response.ok) return response;

  const { detail } = await response.json().catch(() => ({}));
  const error = new Error(`HTTP error! status: ${response.status}, message: ${JSON.stringify(detail)}`);
  error.status = response.status;
  error.detail = typeof detail === 'string' ? detail : null;  // 사람에게 보여 줄 수 있는 설명
  if (response.status === 401 && path !== '/api/login') {
    window.dispatchEvent(new Event(SIGNED_OUT));
  }
  throw error;
};

export const callApi = async (path, options) => (await request(path, options)).json();

export const sendJson = (method, body) => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body)
});

// 질문을 보내고 답변을 오는 대로 받는다(SSE). EventSource는 질문을 주소에 실어야 해서 쓰지 않는다.
// 연결이 끊기거나 거절되면 data 없는 error 이벤트를 보낸다. close()를 부른 뒤에는 아무 이벤트도 보내지 않는다.
export const openStream = (path, body) => {
  const controller = new AbortController();
  const listeners = {};
  const emit = (name, event) => {
    if (!controller.signal.aborted && listeners[name]) listeners[name](event);
  };

  const read = async () => {
    const response = await request(path, { ...sendJson('POST', body), signal: controller.signal });
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    for (;;) {
      const { done, value } = await reader.read();
      if (done) throw new Error('답변이 끝나기 전에 연결이 끊겼습니다.');
      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split(/\r?\n\r?\n/);
      buffer = events.pop();  // 아직 다 오지 않은 이벤트
      events.forEach(event => {
        const field = (name) => event.split(/\r?\n/)
          .filter(line => line.startsWith(`${name}:`))
          .map(line => line.slice(name.length + 1).replace(/^ /, ''))
          .join('\n');
        if (field('event')) emit(field('event'), { data: field('data') });
      });
    }
  };
  read().catch(error => emit('error', { error }));

  return {
    addEventListener: (name, listener) => { listeners[name] = listener; },
    close: () => controller.abort()
  };
};
