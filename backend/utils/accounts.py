# utils/accounts.py
"""
계정과 로그인 기록을 저장한다. 계정은 관리자만 만든다.

- 비밀번호는 Argon2id로 바꿔 저장한다. 원래 비밀번호로 되돌릴 수 없다
- 로그인하면 임의의 값(토큰)을 하나 준다. DB에는 토큰도 바꿔서 저장하므로 DB를 봐도 남의 로그인을 쓸 수 없다
- 계정을 끄거나 비밀번호를 초기화하면 그 계정의 로그인이 바로 끊긴다
"""
import hashlib
import re
import secrets
import threading
import unicodedata
from typing import Dict, List, Optional

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import text

from utils.database import connect

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    login          text NOT NULL UNIQUE,
    name           text NOT NULL,
    password_hash  text NOT NULL,
    is_admin       boolean NOT NULL DEFAULT false,
    active         boolean NOT NULL DEFAULT true,
    must_change    boolean NOT NULL DEFAULT true,
    failures       int NOT NULL DEFAULT 0,
    locked_until   timestamptz,
    created_at     timestamptz NOT NULL DEFAULT now(),
    last_login_at  timestamptz
);
CREATE TABLE IF NOT EXISTS logins (
    token_hash  text PRIMARY KEY,
    user_id     bigint NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS logins_user ON logins (user_id)
"""

LOGIN_HOURS = 8
PASSWORD_LENGTH = (15, 128)
FREE_FAILURES = 4   # 다섯 번째로 틀리면 1분, 그 뒤로 2분, 4분, 8분씩 막는다
LOCK_MINUTES = 15   # 남이 일부러 틀려 오래 막아 두지 못하게 여기까지만 늘어난다

LOGIN_PATTERN = re.compile(r"[a-z0-9][a-z0-9._@+-]{2,63}")
TEMPORARY_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # 헷갈리는 0, o, 1, l, i는 뺐다

# OWASP가 권하는 최소 설정. 한 번에 19MB를 쓰므로 동시에 네 개까지만 계산한다
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_hashing = threading.BoundedSemaphore(4)


class AccountError(ValueError):
    """화면에 그대로 보여 줄 수 있는 오류"""


def _normalize(password: str) -> str:
    """같은 한글도 맥과 윈도우가 다르게 보내므로 한 가지로 맞춘다"""
    return unicodedata.normalize("NFKC", password)


def _hash(password: str) -> str:
    with _hashing:
        return _hasher.hash(_normalize(password))


def _matches(password_hash: str, password: str) -> bool:
    try:
        with _hashing:
            return _hasher.verify(password_hash, _normalize(password))
    except VerifyMismatchError:
        return False


_NOBODY = _hash(secrets.token_urlsafe(16))  # 없는 아이디도 똑같이 계산해 걸리는 시간으로 구별하지 못하게 한다


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _temporary_password() -> str:
    return "-".join("".join(secrets.choice(TEMPORARY_LETTERS) for _ in range(4)) for _ in range(4))


def clean_login(login: str) -> str:
    login = login.strip().lower()
    if not LOGIN_PATTERN.fullmatch(login):
        raise AccountError("아이디는 영문 소문자와 숫자, . _ @ + - 로 3~64자여야 합니다.")
    return login


def clean_name(name: str) -> str:
    name = name.replace("\x00", "").strip()
    if not 1 <= len(name) <= 50:
        raise AccountError("이름은 1~50자여야 합니다.")
    return name


def check_new_password(login: str, password: str):
    password = _normalize(password)
    shortest, longest = PASSWORD_LENGTH
    if not shortest <= len(password) <= longest:
        raise AccountError(f"비밀번호는 {shortest}~{longest}자여야 합니다. 문장처럼 길게 만들면 외우기 쉽습니다.")
    if len(set(password.lower())) < 5 or (len(login) >= 4 and login in password.lower()):
        raise AccountError("같은 글자를 되풀이하거나 아이디가 든 비밀번호는 쓸 수 없습니다.")


class AccountStore:
    def __init__(self):
        self.engine = connect()
        with self.engine.begin() as c:
            for statement in SCHEMA.split(";"):
                c.execute(text(statement))

    def _run(self, sql: str, **values) -> List[dict]:
        with self.engine.begin() as c:
            result = c.execute(text(sql), values)
            return [dict(r) for r in result.mappings()] if result.returns_rows else []

    # --- 로그인 ---

    def _check_password(self, column: str, value, password: str) -> Optional[dict]:
        """
        비밀번호가 맞으면 계정을, 아니면 None을 돌려준다. column은 login 또는 id다.

        먼저 틀린 것으로 세고, 맞으면 0으로 되돌린다. 여러 요청이 한꺼번에 와도 정한 횟수만 시도할 수 있다.
        """
        found = self._run(
            "UPDATE users SET failures = failures + 1, locked_until = CASE WHEN failures >= :free "
            "THEN now() + least(power(2, least(failures - :free, 10)), :minutes) * interval '1 minute' END "
            f"WHERE {column} = :value AND (locked_until IS NULL OR locked_until <= now()) "
            "RETURNING id, login, password_hash, active",
            value=value, free=FREE_FAILURES, minutes=LOCK_MINUTES)
        user = found[0] if found else None
        matched = _matches(user["password_hash"] if user else _NOBODY, password)
        if not (user and matched and user["active"]):
            return None
        self._run("UPDATE users SET failures = 0, locked_until = NULL WHERE id = :id", id=user["id"])
        return user

    def _start(self, user_id: int, password_hash: str) -> Optional[str]:
        """새 토큰을 준다. 확인하는 사이에 계정이 꺼지거나 비밀번호가 바뀌었으면 주지 않는다"""
        token = secrets.token_urlsafe(32)
        self._run("DELETE FROM logins WHERE expires_at <= now()")
        started = self._run(
            "INSERT INTO logins (token_hash, user_id, expires_at) "
            "SELECT :token, id, now() + :hours * interval '1 hour' FROM users "
            "WHERE id = :id AND active AND password_hash = :password_hash RETURNING user_id",
            token=_token_hash(token), id=user_id, password_hash=password_hash, hours=LOGIN_HOURS)
        return token if started else None

    def sign_in(self, login: str, password: str) -> Optional[str]:
        """맞으면 토큰, 아니면 None. 아이디가 없는지, 비밀번호가 틀렸는지, 막혔는지는 알려 주지 않는다"""
        user = self._check_password("login", login.replace("\x00", "").strip().lower(), password)
        if not user:
            return None
        self._run("UPDATE users SET last_login_at = now() WHERE id = :id", id=user["id"])
        return self._start(user["id"], user["password_hash"])

    def current(self, token: str) -> Optional[dict]:
        """토큰의 주인. 로그인이 끝났거나 계정이 꺼졌으면 None"""
        found = self._run(
            "SELECT u.id, u.login, u.name, u.is_admin, u.must_change FROM logins l JOIN users u ON u.id = l.user_id "
            "WHERE l.token_hash = :token AND l.expires_at > now() AND u.active", token=_token_hash(token))
        return found[0] if found else None

    def sign_out(self, token: str):
        self._run("DELETE FROM logins WHERE token_hash = :token", token=_token_hash(token))

    def change_password(self, user_id: int, current: str, new: str) -> str:
        """본인이 비밀번호를 바꾼다. 다른 곳의 로그인은 모두 끊고 새 토큰을 준다"""
        user = self._check_password("id", user_id, current)
        if not user:
            raise AccountError("지금 비밀번호가 맞지 않습니다. 여러 번 틀리면 잠시 바꿀 수 없습니다.")
        check_new_password(user["login"], new)
        if _matches(user["password_hash"], new):
            raise AccountError("지금과 다른 비밀번호를 정해 주세요.")
        password_hash = _hash(new)
        self._set_password(user_id, password_hash, must_change=False)
        token = self._start(user_id, password_hash)
        if not token:
            raise AccountError("비밀번호를 바꾸는 사이에 계정이 달라졌습니다. 다시 로그인해 주세요.")
        return token

    def _set_password(self, user_id: int, password_hash: str, must_change: bool) -> bool:
        with self.engine.begin() as c:
            changed = c.execute(text(
                "UPDATE users SET password_hash = :hash, must_change = :must_change, failures = 0, locked_until = NULL WHERE id = :id"),
                {"hash": password_hash, "must_change": must_change, "id": user_id}).rowcount
            c.execute(text("DELETE FROM logins WHERE user_id = :id"), {"id": user_id})
        return bool(changed)

    # --- 계정 관리 ---

    def has_users(self) -> bool:
        return self._run("SELECT EXISTS (SELECT 1 FROM users) AS found")[0]["found"]

    def list(self) -> List[Dict]:
        """계정 목록. 비밀번호와 대화는 넣지 않는다"""
        return self._run(
            "SELECT id, login, name, is_admin, active, must_change, last_login_at, "
            "coalesce(locked_until > now(), false) AS locked FROM users ORDER BY active DESC, login")

    def create(self, login: str, name: str, is_admin: bool = False) -> str:
        """계정을 만들고 임시 비밀번호를 돌려준다. 첫 로그인 때 바꿔야 쓸 수 있다"""
        password = _temporary_password()
        made = self._run(
            "INSERT INTO users (login, name, password_hash, is_admin) VALUES (:login, :name, :hash, :is_admin) "
            "ON CONFLICT (login) DO NOTHING RETURNING id",
            login=clean_login(login), name=clean_name(name), hash=_hash(password), is_admin=is_admin)
        if not made:
            raise AccountError("이미 있는 아이디입니다.")
        return password

    def reset_password(self, user_id: int) -> str:
        """비밀번호를 잊은 사람에게 줄 임시 비밀번호. 로그인도 모두 끊긴다"""
        password = _temporary_password()
        if not self._set_password(user_id, _hash(password), must_change=True):
            raise AccountError("없는 계정입니다.")
        return password

    def set_active(self, user_id: int, active: bool):
        """계정을 끄거나 켠다. 끄면 로그인이 바로 끊기고, 대화는 남는다"""
        with self.engine.begin() as c:
            if not c.execute(text("UPDATE users SET active = :active WHERE id = :id"), {"active": active, "id": user_id}).rowcount:
                raise AccountError("없는 계정입니다.")
            if not active:
                c.execute(text("DELETE FROM logins WHERE user_id = :id"), {"id": user_id})

    def exists(self, login: str) -> bool:
        return bool(self._run("SELECT 1 AS found FROM users WHERE login = :login", login=clean_login(login)))

    def save_admin(self, login: str, name: str, password: str):
        """scripts/create_admin.py가 쓴다. 이미 있는 아이디면 그 계정을 관리자로 되살린다"""
        login = clean_login(login)
        check_new_password(login, password)
        user = self._run(
            "INSERT INTO users (login, name, password_hash, is_admin, must_change) VALUES (:login, :name, :hash, true, false) "
            "ON CONFLICT (login) DO UPDATE SET name = excluded.name, password_hash = excluded.password_hash, is_admin = true, "
            "active = true, must_change = false, failures = 0, locked_until = NULL RETURNING id",
            login=login, name=clean_name(name), hash=_hash(password))[0]
        self._run("DELETE FROM logins WHERE user_id = :id", id=user["id"])
