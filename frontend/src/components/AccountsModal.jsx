import React, { useCallback, useEffect, useState } from 'react';
import { callApi, sendJson } from '../api';
import { Card, ErrorText, Field, SubmitButton } from './FormParts';

const statusOf = (account) => {
  if (!account.active) return ['꺼짐', 'bg-gray-100 text-gray-500'];
  if (account.locked) return ['여러 번 틀려 잠시 막힘', 'bg-amber-50 text-amber-700'];
  if (account.must_change) return ['임시 비밀번호', 'bg-amber-50 text-amber-700'];
  return ['사용 중', 'bg-green-50 text-green-700'];
};

const lastLogin = (account) => (account.last_login_at
  ? new Date(account.last_login_at).toLocaleString('ko-KR', { dateStyle: 'short', timeStyle: 'short' })
  : '로그인한 적 없음');

// 관리자가 계정을 만들고, 끄고, 비밀번호를 초기화하는 창. 다른 사람의 대화는 보여 주지 않는다
const AccountsModal = ({ me, onClose }) => {
  const [accounts, setAccounts] = useState([]);
  const [login, setLogin] = useState('');
  const [name, setName] = useState('');
  const [isAdmin, setIsAdmin] = useState(false);
  const [given, setGiven] = useState(null);  // 방금 만든 임시 비밀번호
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => setAccounts(await callApi('/api/accounts')), []);

  // 서버에 요청하고 목록을 다시 불러온다
  const run = useCallback(async (action) => {
    setBusy(true);
    setError('');
    try {
      await action();
      await load();
    } catch (err) {
      setError(err.detail || '처리하지 못했습니다. 잠시 후 다시 시도해 주세요.');
    } finally {
      setBusy(false);
    }
  }, [load]);

  useEffect(() => {
    run(async () => {});
  }, [run]);

  const give = (target, password) => {
    setGiven({ target, password });
    setCopied(false);
  };

  const create = (e) => {
    e.preventDefault();
    run(async () => {
      const { password } = await callApi('/api/accounts', sendJson('POST', { login, name, is_admin: isAdmin }));
      give(name.trim(), password);
      setLogin('');
      setName('');
      setIsAdmin(false);
    });
  };

  const resetPassword = (account) => {
    if (!window.confirm(`${account.name}님에게 새 임시 비밀번호를 줄까요?\n지금 비밀번호는 더 쓸 수 없고 로그인이 바로 끊깁니다.`)) return;
    run(async () => {
      const { password } = await callApi(`/api/accounts/${account.id}/reset-password`, { method: 'POST' });
      give(account.name, password);
    });
  };

  const setActive = (account, active) => {
    if (!active && !window.confirm(`${account.name}님의 계정을 끌까요?\n로그인이 바로 끊기고 다시 켤 때까지 들어올 수 없습니다. 대화는 지워지지 않습니다.`)) return;
    run(() => callApi(`/api/accounts/${account.id}/active`, sendJson('PUT', { active })));
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(given.password);
      setCopied(true);
    } catch (err) {
      alert('복사하지 못했습니다. 비밀번호를 직접 선택해 복사해 주세요.');  // https가 아니면 브라우저가 막는다
    }
  };

  const smallButton = 'text-xs text-gray-600 border border-gray-300 hover:border-gray-400 disabled:opacity-50 rounded px-2 py-1 whitespace-nowrap';

  return (
    <Card title="계정 관리" wide onClose={onClose}>
      {given && (
        <div className="bg-indigo-50 border border-indigo-200 rounded-lg p-4 space-y-2">
          <p className="text-sm text-indigo-900">{given.target}님의 임시 비밀번호입니다. 이 창을 닫으면 다시 볼 수 없으니 지금 전해 주세요.</p>
          <div className="flex items-center gap-3">
            <code className="bg-white border border-indigo-200 rounded px-3 py-1.5 text-sm select-all">{given.password}</code>
            <button type="button" onClick={copy} className={smallButton}>{copied ? '복사했습니다' : '복사'}</button>
          </div>
        </div>
      )}
      <ErrorText>{error}</ErrorText>

      <ul className="divide-y divide-gray-100 border border-gray-200 rounded-lg">
        {accounts.map(account => {
          const [status, color] = statusOf(account);
          return (
            <li key={account.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
              <div className="flex-1 min-w-[10rem]">
                <p className="text-sm font-medium text-gray-800">
                  {account.name}
                  {account.is_admin && <span className="ml-2 text-xs text-indigo-600">관리자</span>}
                </p>
                <p className="text-xs text-gray-500">{account.login} · {lastLogin(account)}</p>
              </div>
              <span className={`text-xs rounded px-2 py-1 ${color}`}>{status}</span>
              {account.id === me.id ? (
                <span className="text-xs text-gray-400">내 계정</span>
              ) : (
                <div className="flex gap-2">
                  {account.active && <button type="button" disabled={busy} onClick={() => resetPassword(account)} className={smallButton}>비밀번호 초기화</button>}
                  <button type="button" disabled={busy} onClick={() => setActive(account, !account.active)} className={smallButton}>
                    {account.active ? '계정 끄기' : '계정 켜기'}
                  </button>
                </div>
              )}
            </li>
          );
        })}
      </ul>

      <form onSubmit={create} className="space-y-3 border-t border-gray-200 pt-4">
        <h2 className="text-sm font-semibold text-gray-800">새 계정 만들기</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="아이디 (영문 소문자, 숫자)" value={login} onChange={setLogin} autoComplete="off" />
          <Field label="이름" value={name} onChange={setName} autoComplete="off" />
        </div>
        <label className="flex items-center gap-2 text-sm text-gray-700">
          <input type="checkbox" checked={isAdmin} onChange={(e) => setIsAdmin(e.target.checked)} />
          관리자로 만들기 (계정을 만들고 끌 수 있습니다. 남의 대화는 볼 수 없습니다)
        </label>
        <SubmitButton busy={busy} disabled={!login.trim() || !name.trim()}>계정 만들고 임시 비밀번호 받기</SubmitButton>
      </form>
    </Card>
  );
};

export default AccountsModal;
