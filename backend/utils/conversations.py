# utils/conversations.py
"""
대화와 답변 기록을 저장한다.

- 대화는 주인(owner)에게만 보인다. 주인은 로그인을 쓰면 계정, 쓰지 않으면 브라우저다(utils/login.py)
- 답변마다 그때 쓴 출처 글을 통째로 남긴다. 규정 자료가 바뀐 뒤에도 무엇을 보고 답했는지 확인할 수 있다
- 대화를 지우면 답변 기록도 함께 지워진다
"""
import json
from typing import Dict, List, Optional

from sqlalchemy import text

from utils.database import connect

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    owner       text NOT NULL,
    id          bigint NOT NULL,
    name        text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner, id)
);
CREATE TABLE IF NOT EXISTS turns (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner            text NOT NULL,
    conversation_id  bigint NOT NULL,
    question         text NOT NULL,
    answer           text NOT NULL DEFAULT '',
    status           text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'stopped', 'error')),
    model            text NOT NULL,
    sources          jsonb NOT NULL DEFAULT '[]',
    created_at       timestamptz NOT NULL DEFAULT now(),
    finished_at      timestamptz,
    FOREIGN KEY (owner, conversation_id) REFERENCES conversations (owner, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS turns_conversation ON turns (owner, conversation_id, id)
"""

NAME_LENGTH = 100
HISTORY_TURNS = 10  # 이어서 묻는 질문에 쓰는 앞 대화 수


def _clean(value: str) -> str:
    """PostgreSQL은 NUL 문자를 저장하지 못한다"""
    return value.replace("\x00", "")


class ConversationStore:
    def __init__(self):
        self.engine = connect()
        with self.engine.begin() as c:
            for statement in SCHEMA.split(";"):
                c.execute(text(statement))

    def _run(self, sql: str, **values) -> List[dict]:
        with self.engine.begin() as c:
            result = c.execute(text(sql), values)
            return [dict(r) for r in result.mappings()] if result.returns_rows else []

    # --- 대화 목록 ---

    def list(self, owner: str) -> List[Dict]:
        """최근에 만든 대화부터"""
        return self._run("SELECT id, name FROM conversations WHERE owner = :owner ORDER BY created_at DESC, id DESC", owner=owner)

    def save_name(self, owner: str, conversation_id: int, name: str):
        """대화를 만들거나 이름을 바꾼다"""
        self._run(
            "INSERT INTO conversations (owner, id, name) VALUES (:owner, :id, :name) "
            "ON CONFLICT (owner, id) DO UPDATE SET name = excluded.name",
            owner=owner, id=conversation_id, name=_clean(name)[:NAME_LENGTH])

    def delete(self, owner: str, conversation_id: int):
        self._run("DELETE FROM conversations WHERE owner = :owner AND id = :id", owner=owner, id=conversation_id)

    def clear(self, owner: str, conversation_id: int):
        """대화는 남기고 질문과 답변만 지운다"""
        self._run("DELETE FROM turns WHERE owner = :owner AND conversation_id = :id", owner=owner, id=conversation_id)

    def move(self, old_owner: str, new_owner: str) -> int:
        """대화의 주인을 바꾸고 옮긴 수를 돌려준다"""
        owners = {"old": old_owner, "new": new_owner}
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO conversations (owner, id, name, created_at) "
                           "SELECT :new, id, name, created_at FROM conversations WHERE owner = :old ON CONFLICT DO NOTHING"), owners)
            c.execute(text("UPDATE turns SET owner = :new WHERE owner = :old"), owners)
            return c.execute(text("DELETE FROM conversations WHERE owner = :old"), {"old": old_owner}).rowcount

    # --- 질문과 답변 ---

    def turns(self, owner: str, conversation_id: int) -> List[Dict]:
        """화면에 다시 그릴 질문과 답변. 출처의 본문은 화면에서 쓰지 않아 뺀다"""
        found = self._run(
            "SELECT id, question, answer, status, model, sources FROM turns "
            "WHERE owner = :owner AND conversation_id = :id ORDER BY id",
            owner=owner, id=conversation_id)
        for turn in found:
            turn["citations"] = [{k: v for k, v in s.items() if k != "content"} for s in turn.pop("sources")]
        return found

    def history(self, owner: str, conversation_id: int) -> List[Dict]:
        """이어서 답할 때 쓸 최근 대화. 끝까지 답한 것만, 오래된 것부터"""
        found = self._run(
            "SELECT question, answer, sources FROM turns "
            "WHERE owner = :owner AND conversation_id = :id AND status = 'done' ORDER BY id DESC LIMIT :limit",
            owner=owner, id=conversation_id, limit=HISTORY_TURNS)
        return found[::-1]

    def start(self, owner: str, conversation_id: int, question: str, model: str) -> int:
        """
        질문을 먼저 저장하고 기록 번호를 돌려준다. 대화가 없으면 질문을 이름으로 만든다.

        화면은 오류가 나면 같은 질문을 한 번 더 보내므로, 직전의 같은 질문이 오류로 끝났으면 그 기록을 지운다.
        """
        question = _clean(question)
        key = {"owner": owner, "id": conversation_id, "question": question}
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO conversations (owner, id, name) VALUES (:owner, :id, :name) ON CONFLICT DO NOTHING"),
                      {**key, "name": question[:NAME_LENGTH]})
            c.execute(text("DELETE FROM turns WHERE status = 'error' AND question = :question AND id = "
                           "(SELECT max(id) FROM turns WHERE owner = :owner AND conversation_id = :id)"), key)
            return c.scalar(text("INSERT INTO turns (owner, conversation_id, question, model) "
                                 "VALUES (:owner, :id, :question, :model) RETURNING id"), {**key, "model": model})

    def finish(self, turn_id: int, status: str, answer: str = "", sources: Optional[List[Dict]] = None):
        """답변을 저장한다. 그사이 대화를 지웠으면 아무 일도 하지 않는다"""
        self._run(
            "UPDATE turns SET status = :status, answer = :answer, sources = CAST(:sources AS jsonb), finished_at = now() WHERE id = :id",
            id=turn_id, status=status, answer=_clean(answer), sources=json.dumps(sources or [], ensure_ascii=False))
