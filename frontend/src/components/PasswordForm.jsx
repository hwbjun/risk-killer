import React, { useState } from 'react';
import { callApi, sendJson } from '../api';
import { ErrorText, Field, SubmitButton } from './FormParts';

const SHORTEST = 15;  // 서버(utils/accounts.py)와 같은 값

const PasswordForm = ({ login, currentLabel = '지금 비밀번호', onDone }) => {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    if (next !== again) {
      setError('새 비밀번호 두 개가 서로 다릅니다.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      onDone(await callApi('/api/password', sendJson('PUT', { current, new: next })));
    } catch (err) {
      setError(err.detail || '비밀번호를 바꾸지 못했습니다. 잠시 후 다시 시도해 주세요.');
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      {/* 브라우저의 비밀번호 저장 기능이 어느 아이디인지 알 수 있게 한다 */}
      <input type="text" value={login} readOnly autoComplete="username" className="hidden" />
      <Field label={currentLabel} type="password" value={current} onChange={setCurrent} autoComplete="current-password" autoFocus />
      <Field label="새 비밀번호" type="password" value={next} onChange={setNext} autoComplete="new-password" />
      <p className="text-xs text-gray-500">{SHORTEST}자 이상. 특수문자는 없어도 됩니다. 나만 아는 문장처럼 길게 만들면 외우기 쉽습니다.</p>
      <Field label="새 비밀번호 한 번 더" type="password" value={again} onChange={setAgain} autoComplete="new-password" />
      <ErrorText>{error}</ErrorText>
      <SubmitButton busy={busy} disabled={!current || next.length < SHORTEST || !again}>비밀번호 바꾸기</SubmitButton>
    </form>
  );
};

export default PasswordForm;
