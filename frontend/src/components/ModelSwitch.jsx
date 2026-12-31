import React from 'react';

// 사이드바 맨 아래의 작은 답변 모델 스위치. 고를 모델이 하나뿐이면 보이지 않는다.
const ModelSwitch = ({ choices = [], value, onChange }) => {
  if (choices.length < 2) return null;
  const selected = choices.find(choice => choice.id === value);

  return (
    <div className="flex-shrink-0 border-t border-gray-200 px-4 py-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] text-gray-500 whitespace-nowrap">답변 모델</span>
        <div role="radiogroup" aria-label="답변 모델" className="flex bg-gray-100 rounded-md p-0.5">
          {choices.map(choice => (
            <button
              key={choice.id}
              role="radio"
              aria-checked={choice.id === value}
              onClick={() => onChange(choice.id)}
              className={`px-2 py-1 rounded text-[11px] font-medium whitespace-nowrap transition-colors ${
                choice.id === value
                  ? 'bg-white text-indigo-700 shadow-sm'
                  : 'text-gray-500 hover:text-gray-800'
              }`}
            >
              {choice.label}
            </button>
          ))}
        </div>
      </div>
      {selected?.trial && (
        <p className="mt-1.5 text-[11px] text-amber-700">시험용입니다. 실제 회사 정보는 넣지 마세요.</p>
      )}
    </div>
  );
};

export default ModelSwitch;
