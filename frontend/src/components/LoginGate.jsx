import React, { useCallback, useEffect, useRef, useState } from 'react';
import { KeyRound, LogOut, Users } from 'lucide-react';
import { callApi, sendJson, SIGNED_OUT } from '../api';
import AccountsModal from './AccountsModal';
import PasswordForm from './PasswordForm';
import { Card, ErrorText, Field, SubmitButton } from './FormParts';

const LATER = 'moveConversationsLater';  // '나중에'를 고르면 이 탭에서는 다시 묻지 않는다

const LoginForm = ({ expired, onDone }) => {
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      onDone(await callApi('/api/login', sendJson('POST', { login, password })));
    } catch (err) {
      setError(err.detail || '서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.');
      setPassword('');
      setBusy(false);
    }
  };

  return (
    <Card title="로그인" onSubmit={submit}>
      {expired && <p className="text-sm text-amber-700">로그인이 끝났습니다. 다시 로그인해 주세요.</p>}
      <Field label="아이디" value={login} onChange={setLogin} autoComplete="username" autoFocus />
      <Field label="비밀번호" type="password" value={password} onChange={setPassword} autoComplete="current-password" />
      <ErrorText>{error}</ErrorText>
      <SubmitButton busy={busy} disabled={!login.trim() || !password}>로그인</SubmitButton>
      <p className="text-xs text-gray-500">계정이 없거나 비밀번호를 잊었으면 관리자에게 알려 주세요.</p>
    </Card>
  );
};

// 로그인을 붙이기 전에 이 브라우저에서 한 대화가 남아 있을 때 한 번 묻는다
const MoveConversations = ({ count, onMoved, onLater }) => {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await callApi('/api/browser-conversations', { method: 'POST' });
      onMoved();
    } catch (err) {
      setError('대화를 옮기지 못했습니다. 잠시 후 다시 시도해 주세요.');
      setBusy(false);
    }
  };

  return (
    <Card title={`로그인 전에 한 대화 ${count}개가 있습니다`} onSubmit={submit}>
      <p className="text-sm text-gray-600">
        이 브라우저에서 한 대화를 내 계정으로 옮기면 다른 PC에서도 볼 수 있습니다. 여럿이 쓰는 PC라면 본인이 한 대화일 때만 옮겨 주세요.
      </p>
      <ErrorText>{error}</ErrorText>
      <SubmitButton busy={busy}>내 계정으로 옮기기</SubmitButton>
      <button type="button" onClick={onLater} className="w-full text-sm text-gray-500 hover:text-gray-800">나중에</button>
    </Card>
  );
};

const AccountMenu = ({ user, onAccounts, onPassword, onLogout }) => {
  const button = 'flex items-center gap-1 text-[11px] text-gray-500 hover:text-indigo-700 whitespace-nowrap transition-colors';
  return (
    <div className="flex-shrink-0 border-t border-gray-200 px-4 py-2.5">
      <p className="text-xs font-medium text-gray-700 truncate" title={user.login}>{user.name}</p>
      <div className="mt-1.5 flex items-center justify-between">
        {user.is_admin && <button onClick={onAccounts} className={button}><Users className="w-3.5 h-3.5" />계정 관리</button>}
        <button onClick={onPassword} className={button}><KeyRound className="w-3.5 h-3.5" />비밀번호 변경</button>
        <button onClick={onLogout} className={button}><LogOut className="w-3.5 h-3.5" />로그아웃</button>
      </div>
    </div>
  );
};

// 로그인한 사람에게만 children을 보여 준다. LOGIN=off인 서버에서는 바로 보여 준다
const LoginGate = ({ children }) => {
  const [me, setMe] = useState(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(null);  // 'accounts' 또는 'password'
  const [later, setLater] = useState(sessionStorage.getItem(LATER) === 'yes');
  const signedInRef = useRef(false);  // 로그아웃을 누르지 않았는데 로그인 화면이 나오면 끝났다고 알린다

  const latestRef = useRef(0);  // 늦게 온 대답이 새 화면을 덮지 않게 순서를 센다

  const show = useCallback((next) => {
    latestRef.current += 1;
    if (next.user) signedInRef.current = true;
    else setOpen(null);
    setFailed(false);
    setMe(next);
  }, []);

  const refresh = useCallback(async () => {
    latestRef.current += 1;
    const turn = latestRef.current;
    try {
      const next = await callApi('/api/me');
      if (turn === latestRef.current) show(next);
    } catch (error) {
      setFailed(true);  // 이미 쓰고 있던 화면은 그대로 둔다
    }
  }, [show]);

  // 탭으로 돌아왔을 때도 확인한다. 그 사이에 로그인이 끝났거나 다른 사람이 로그인했을 수 있다
  useEffect(() => {
    refresh();
    window.addEventListener('focus', refresh);
    window.addEventListener(SIGNED_OUT, refresh);
    return () => {
      window.removeEventListener('focus', refresh);
      window.removeEventListener(SIGNED_OUT, refresh);
    };
  }, [refresh]);

  const logout = async () => {
    try {
      await callApi('/api/logout', { method: 'POST' });
    } catch (error) {
      if (error.status !== 401) {
        alert('로그아웃하지 못했습니다. 잠시 후 다시 시도해 주세요.');
        return;
      }
    }
    signedInRef.current = false;
    sessionStorage.removeItem('activeProject');
    sessionStorage.removeItem(LATER);
    setLater(false);
    refresh();
  };

  if (!me) {
    if (!failed) return null;
    return (
      <Card title="서버에 연결하지 못했습니다" onSubmit={(e) => { e.preventDefault(); refresh(); }}>
        <p className="text-sm text-gray-600">잠시 후 다시 시도해 주세요.</p>
        <SubmitButton>다시 시도</SubmitButton>
      </Card>
    );
  }

  const { user } = me;
  if (!me.login_required) return children({ user: null, accountMenu: null });

  if (!user && !me.has_users) {
    return (
      <Card title="아직 계정이 없습니다">
        <p className="text-sm text-gray-600">
          서버에서 <code className="bg-gray-100 px-1 rounded">python scripts/create_admin.py</code>를 실행해 첫 관리자 계정을 만든 뒤 새로고침해 주세요.
        </p>
      </Card>
    );
  }
  if (!user) return <LoginForm expired={signedInRef.current} onDone={show} />;

  if (user.must_change) {
    return (
      <Card title="새 비밀번호를 정해 주세요">
        <p className="text-sm text-gray-600">{user.name}님, 받은 임시 비밀번호는 한 번만 씁니다. 앞으로 쓸 비밀번호로 바꾸면 시작할 수 있습니다.</p>
        <PasswordForm login={user.login} currentLabel="임시 비밀번호" onDone={show} />
        <button type="button" onClick={logout} className="w-full text-sm text-gray-500 hover:text-gray-800">로그아웃</button>
      </Card>
    );
  }

  if (me.browser_conversations > 0 && !later) {
    return (
      <MoveConversations
        count={me.browser_conversations}
        onMoved={() => setMe({ ...me, browser_conversations: 0 })}
        onLater={() => {
          sessionStorage.setItem(LATER, 'yes');
          setLater(true);
        }}
      />
    );
  }

  return (
    <>
      {children({
        user,
        accountMenu: (
          <AccountMenu user={user} onAccounts={() => setOpen('accounts')} onPassword={() => setOpen('password')} onLogout={logout} />
        )
      })}
      {open === 'accounts' && <AccountsModal me={user} onClose={() => setOpen(null)} />}
      {open === 'password' && (
        <Card title="비밀번호 변경" onClose={() => setOpen(null)}>
          <PasswordForm
            login={user.login}
            onDone={(next) => {
              show(next);
              setOpen(null);
              alert('비밀번호를 바꿨습니다. 다른 곳의 로그인은 끊겼습니다.');
            }}
          />
        </Card>
      )}
    </>
  );
};

export default LoginGate;
