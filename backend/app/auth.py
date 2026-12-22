from secrets import token_urlsafe
from threading import Lock

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.config import get_settings

router = APIRouter(prefix="/auth", tags=["Авторизация"])
_tokens: dict[str, str] = {}
_tokens_lock = Lock()


class LoginRequest(BaseModel):
    username: str
    password: str


def _accounts() -> dict[str, str]:
    settings = get_settings()
    return {
        "Masha": settings.masha_password,
        "Alisa": settings.alisa_password,
        "Dasha": settings.dasha_password,
    }


@router.post("/login")
def login(payload: LoginRequest):
    accounts = _accounts()
    password = accounts.get(payload.username)
    if not password or payload.password != password:
        raise HTTPException(status_code=401, detail="Неверное имя пользователя или пароль")

    token = token_urlsafe(32)
    with _tokens_lock:
        _tokens[token] = payload.username
    return {"token": token, "username": payload.username}


@router.post("/logout")
def logout(request: Request):
    token = _bearer_token(request)
    with _tokens_lock:
        _tokens.pop(token, None)
    return {"status": "ok"}


@router.get("/me")
def me(request: Request):
    return {"username": _authenticated_username(request)}


def _bearer_token(request: Request) -> str:
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Требуется авторизация")
    return authorization[7:]


def _authenticated_username(request: Request) -> str:
    token = _bearer_token(request)
    with _tokens_lock:
        username = _tokens.get(token)
    if not username:
        raise HTTPException(status_code=401, detail="Сессия истекла или недействительна")
    return username
