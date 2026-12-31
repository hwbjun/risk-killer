import React from 'react';
import { X } from 'lucide-react';

// 로그인과 계정 화면이 함께 쓰는 조각들

// onClose가 있으면 쓰던 화면 위에 뜨고, 없으면 화면 전체를 차지한다. onSubmit이 있으면 전체가 입력 양식이다
export const Card = ({ title, wide = false, onClose, onSubmit, children }) => {
  const Box = onSubmit ? 'form' : 'div';
  return (
    <div className={onClose
      ? 'fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4'
      : 'min-h-screen bg-gray-100 flex items-center justify-center p-4'}
    >
      <Box onSubmit={onSubmit} className={`bg-white rounded-xl shadow-lg w-full max-h-[90vh] overflow-y-auto p-6 space-y-4 ${wide ? 'max-w-3xl' : 'max-w-sm'}`}>
        <div className="flex items-start justify-between gap-3">
          <div>
            {!onClose && <p className="text-xs text-gray-500 mb-1">🏛️ FDA Export Assistant</p>}
            <h1 className="text-lg font-bold text-gray-900">{title}</h1>
          </div>
          {onClose && (
            <button type="button" onClick={onClose} aria-label="닫기" className="p-1 text-gray-400 hover:text-gray-700">
              <X className="w-5 h-5" />
            </button>
          )}
        </div>
        {children}
      </Box>
    </div>
  );
};

export const Field = ({ label, value, onChange, type = 'text', ...rest }) => (
  <label className="block">
    <span className="text-sm text-gray-700">{label}</span>
    <input
      type={type}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="mt-1 w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-400"
      {...rest}
    />
  </label>
);

export const SubmitButton = ({ busy = false, disabled = false, children }) => (
  <button
    type="submit"
    disabled={busy || disabled}
    className="w-full bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-sm font-medium rounded-lg px-4 py-2.5 transition-colors"
  >
    {busy ? '잠시만요...' : children}
  </button>
);

export const ErrorText = ({ children }) => (children ? <p role="alert" className="text-sm text-red-600">{children}</p> : null);
