# utils/login.py
"""
누가 요청했는지 확인하고, 로그인과 계정 관리 API를 만든다.

- 대화의 주인(owner)은 로그인을 쓰면 계정, LOGIN=off면 브라우저다
- 관리자도 다른 사람의 대화는 볼 수 없다. 그런 API를 만들지 않았다
"""
import os
import re
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from utils.accounts import LOGIN_HOURS, AccountError

# "off"라고 정확히 적었을 때만 끈다. 비우거나 잘못 적으면 로그인이 필요하다
LOGIN_REQUIRED = (os.getenv("LOGIN") or "").strip().lower() != "off"

VISITOR_COOKIE = "risk_killer_visitor"
LOGIN_COOKIE = "risk_killer_login"
WRONG_LOGIN = "아이디 또는 비밀번호가 맞지 않습니다. 여러 번 틀리면 잠시 로그인할 수 없습니다."

router = APIRouter()


def _set_cookie(request: Request, response: Response, name: str, value: str, seconds: int, samesite: str):
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(name, value, max_age=seconds, httponly=True, samesite=samesite, secure=https)


def _visitor_id(request: Request) -> Optional[str]:
    """브라우저에 준 값. 계정 주인(user:번호)과 섞이지 않게 형식이 맞는 것만 받는다"""
    value = request.cookies.get(VISITOR_COOKIE, "")
    return value if re.fullmatch(r"[\w-]{43}", value, re.ASCII) else None


def _user_owner(user: dict) -> str:
    return f"user:{user['id']}"


# --- 요청한 사람 확인 ---

def signed_in(request: Request) -> dict:
    """로그인한 계정. 임시 비밀번호를 아직 바꾸지 않은 사람도 포함한다"""
    accounts = request.app.state.accounts
    if not LOGIN_REQUIRED:
        raise HTTPException(status_code=404, detail="로그인을 쓰지 않는 서버입니다.")
    if not accounts:
        raise HTTPException(status_code=500, detail="Agent is not available.")
    user = accounts.current(request.cookies.get(LOGIN_COOKIE, ""))
    if not user:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    return user


def member(user: dict = Depends(signed_in)) -> dict:
    if user["must_change"]:
        raise HTTPException(status_code=403, detail="임시 비밀번호를 먼저 바꿔 주세요.")
    return user


def admin(user: dict = Depends(member)) -> dict:
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="관리자만 할 수 있습니다.")
    return user


def check_member(request: Request):
    """로그인만 확인하고 쿠키는 건드리지 않는다"""
    if LOGIN_REQUIRED:
        member(signed_in(request))


def owner_of(request: Request, response: Response) -> str:
    """
    대화의 주인. 질문과 대화를 다루는 API는 모두 이것으로 확인한다.

    로그인을 쓰지 않으면 브라우저마다 추측할 수 없는 값을 하나 준다. 쓸 때마다 1년씩 늘어나고,
    쿠키를 지우면 저장된 대화를 다시 볼 수 없다.
    """
    if LOGIN_REQUIRED:
        return _user_owner(member(signed_in(request)))
    value = _visitor_id(request) or secrets.token_urlsafe(32)
    _set_cookie(request, response, VISITOR_COOKIE, value, 365 * 24 * 3600, "lax")
    return value


# --- 로그인 ---

class SignIn(BaseModel):
    login: str = Field(max_length=200)
    password: str = Field(max_length=1000)


class NewPassword(BaseModel):
    current: str = Field(max_length=1000)
    new: str = Field(max_length=1000)


def _about(request: Request, user: Optional[dict]) -> dict:
    """화면이 무엇을 보여 줄지 정하는 데 쓴다"""
    visitor = _visitor_id(request)
    return {
        "login_required": LOGIN_REQUIRED,
        "user": user,
        "has_users": request.app.state.accounts.has_users() if LOGIN_REQUIRED else None,
        # 로그인을 붙이기 전에 이 브라우저에서 한 대화의 수
        "browser_conversations": len(request.app.state.conversations.list(visitor)) if user and visitor else 0,
    }


def _give_login(request: Request, response: Response, token: str):
    # Strict: 다른 사이트의 링크나 화면에서 온 요청에는 로그인이 따라가지 않는다
    _set_cookie(request, response, LOGIN_COOKIE, token, LOGIN_HOURS * 3600, "strict")


@router.get("/api/me")
def me(request: Request):
    """지금 로그인한 사람. 로그인하지 않았으면 user가 null이다"""
    if LOGIN_REQUIRED and not request.app.state.accounts:
        raise HTTPException(status_code=500, detail="Agent is not available.")
    user = request.app.state.accounts.current(request.cookies.get(LOGIN_COOKIE, "")) if LOGIN_REQUIRED else None
    return _about(request, user)


@router.post("/api/login")
def sign_in(body: SignIn, request: Request, response: Response):
    accounts = request.app.state.accounts
    if not LOGIN_REQUIRED:
        raise HTTPException(status_code=404, detail="로그인을 쓰지 않는 서버입니다.")
    if not accounts:
        raise HTTPException(status_code=500, detail="Agent is not available.")
    token = accounts.sign_in(body.login, body.password)
    if not token:
        raise HTTPException(status_code=401, detail=WRONG_LOGIN)
    accounts.sign_out(request.cookies.get(LOGIN_COOKIE, ""))  # 이 브라우저의 앞 로그인은 끝낸다
    _give_login(request, response, token)
    return _about(request, accounts.current(token))


@router.post("/api/logout")
def sign_out(request: Request, response: Response, user: dict = Depends(signed_in)):
    request.app.state.accounts.sign_out(request.cookies[LOGIN_COOKIE])
    response.delete_cookie(LOGIN_COOKIE)
    return {"message": "로그아웃했습니다."}


@router.put("/api/password")
def change_password(body: NewPassword, request: Request, response: Response, user: dict = Depends(signed_in)):
    accounts = request.app.state.accounts
    try:
        token = accounts.change_password(user["id"], body.current, body.new)
    except AccountError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _give_login(request, response, token)
    return _about(request, accounts.current(token))


@router.post("/api/browser-conversations")
def move_browser_conversations(request: Request, user: dict = Depends(member)):
    """로그인을 붙이기 전에 이 브라우저에서 한 대화를 내 계정으로 옮긴다"""
    visitor = _visitor_id(request)
    return {"moved": request.app.state.conversations.move(visitor, _user_owner(user)) if visitor else 0}


# --- 계정 관리 (관리자) ---

class NewAccount(BaseModel):
    login: str = Field(max_length=200)
    name: str = Field(max_length=200)
    is_admin: bool = False


class Active(BaseModel):
    active: bool


@router.get("/api/accounts")
def list_accounts(request: Request, user: dict = Depends(admin)):
    return request.app.state.accounts.list()


@router.post("/api/accounts")
def create_account(body: NewAccount, request: Request, user: dict = Depends(admin)):
    """계정을 만든다. 임시 비밀번호는 이 응답에만 있고 다시 볼 수 없다"""
    try:
        return {"password": request.app.state.accounts.create(body.login, body.name, body.is_admin)}
    except AccountError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _other(user_id: int, user: dict):
    """관리자가 실수로 자기 계정을 막지 못하게 한다"""
    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="자기 계정에는 할 수 없습니다.")


@router.post("/api/accounts/{user_id}/reset-password")
def reset_account_password(user_id: int, request: Request, user: dict = Depends(admin)):
    _other(user_id, user)
    try:
        return {"password": request.app.state.accounts.reset_password(user_id)}
    except AccountError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.put("/api/accounts/{user_id}/active")
def set_account_active(user_id: int, body: Active, request: Request, user: dict = Depends(admin)):
    _other(user_id, user)
    try:
        request.app.state.accounts.set_active(user_id, body.active)
    except AccountError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"message": "저장했습니다."}
