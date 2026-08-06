"""Identidade por cookie assinado.

Não há senha: entrar na liga é ter o código dela. O cookie serve para o app lembrar
quem você é entre visitas e para impedir que uma pessoa apague sessão de outra pelo
navegador — não é uma barreira de segurança. Se um dia o grupo crescer, o ponto de
plugar senha é aqui: guardar um hash em `member` e exigi-lo em `issue`.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets

from .db import DB_PATH

COOKIE_NAME = "gr_id"
COOKIE_MAX_AGE = 60 * 60 * 24 * 365  # 1 ano

# Fica ao lado do banco: no volume em produção, na raiz do projeto localmente.
# Se o segredo sumir, todo mundo é deslogado — nada de dado é perdido.
_SECRET_FILE = DB_PATH.parent / ".secret"


def _load_secret() -> bytes:
    """Segredo do ambiente (produção) ou de um arquivo local gerado uma vez."""
    env = os.environ.get("GYMRAT_SECRET")
    if env:
        return env.encode()

    if _SECRET_FILE.exists():
        return _SECRET_FILE.read_bytes().strip()

    generated = secrets.token_hex(32).encode()
    _SECRET_FILE.write_bytes(generated)
    _SECRET_FILE.chmod(0o600)
    return generated


_SECRET = _load_secret()


def _sign(payload: str) -> str:
    digest = hmac.new(_SECRET, payload.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{payload}.{digest}"


def issue(league_id: int, member_id: int) -> str:
    return _sign(f"{league_id}:{member_id}")


def verify(cookie: str | None) -> tuple[int, int] | None:
    """Devolve (league_id, member_id) ou None se o cookie for inválido/ausente."""
    if not cookie or "." not in cookie:
        return None

    payload, _, digest = cookie.rpartition(".")
    expected = hmac.new(_SECRET, payload.encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(digest, expected):
        return None

    try:
        league_id, member_id = (int(part) for part in payload.split(":", 1))
    except ValueError:
        return None
    return league_id, member_id
