"""Acesso ao SQLite. Sem ORM — o schema é pequeno e as queries são explícitas."""

from __future__ import annotations

import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

# Em produção o banco vive num volume (GYMRAT_DB=/data/estudos.db) para sobreviver
# a deploys; localmente fica na raiz do projeto.
DB_PATH = Path(
    os.environ.get("GYMRAT_DB") or Path(__file__).resolve().parent.parent / "estudos.db"
)

# Slots categóricos da paleta. O app nunca gera cor nova: passou de 8, reaproveita
# o último slot. Cor segue a entidade — atribuída na criação, nunca recalculada.
MAX_COLOR_SLOTS = 8

# Alfabeto sem caracteres ambíguos (0/O, 1/I/L) — o código é ditado por voz.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LEN = 6

SCHEMA = """
CREATE TABLE IF NOT EXISTS league (
    id              INTEGER PRIMARY KEY,
    code            TEXT    NOT NULL UNIQUE,
    name            TEXT    NOT NULL,
    daily_min_min   INTEGER NOT NULL DEFAULT 25,
    created_at      TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS member (
    id              INTEGER PRIMARY KEY,
    league_id       INTEGER NOT NULL REFERENCES league(id) ON DELETE CASCADE,
    name            TEXT    NOT NULL,
    color_slot      INTEGER NOT NULL,
    weekly_goal_min INTEGER NOT NULL DEFAULT 600,
    created_at      TEXT    NOT NULL,
    last_seen       TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_member_name
    ON member (league_id, name COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS subject (
    id          INTEGER PRIMARY KEY,
    league_id   INTEGER NOT NULL REFERENCES league(id) ON DELETE CASCADE,
    name        TEXT    NOT NULL,
    color_slot  INTEGER NOT NULL,
    created_at  TEXT    NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_subject_name
    ON subject (league_id, name COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS session (
    id          INTEGER PRIMARY KEY,
    member_id   INTEGER NOT NULL REFERENCES member(id) ON DELETE CASCADE,
    subject_id  INTEGER NOT NULL REFERENCES subject(id) ON DELETE CASCADE,
    day         TEXT    NOT NULL,
    minutes     INTEGER NOT NULL CHECK (minutes > 0),
    focus       INTEGER CHECK (focus BETWEEN 1 AND 5),
    notes       TEXT,
    source      TEXT    NOT NULL DEFAULT 'manual',
    created_at  TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_session_member_day ON session (member_id, day);
CREATE INDEX IF NOT EXISTS ix_session_created ON session (created_at);
"""


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def session_scope(path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(path: Path | str | None = None) -> None:
    with session_scope(path) as conn:
        conn.executescript(SCHEMA)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _next_color_slot(conn: sqlite3.Connection, table: str, league_id: int) -> int:
    used = {
        r["color_slot"]
        for r in conn.execute(
            f"SELECT color_slot FROM {table} WHERE league_id = ?", (league_id,)
        ).fetchall()
    }
    return next((s for s in range(1, MAX_COLOR_SLOTS + 1) if s not in used), MAX_COLOR_SLOTS)


# --------------------------------------------------------------------------- #
# ligas
# --------------------------------------------------------------------------- #


def create_league(conn: sqlite3.Connection, name: str, daily_min_min: int = 25) -> dict:
    name = name.strip()
    if not name:
        raise ValueError("a liga precisa de um nome")
    daily_min_min = max(1, int(daily_min_min))

    for _ in range(20):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))
        if conn.execute("SELECT 1 FROM league WHERE code = ?", (code,)).fetchone() is None:
            break
    else:  # pragma: no cover - espaço de códigos é gigante, isso não acontece
        raise RuntimeError("não consegui gerar um código de liga único")

    cur = conn.execute(
        "INSERT INTO league (code, name, daily_min_min, created_at) VALUES (?, ?, ?, ?)",
        (code, name, daily_min_min, now_iso()),
    )
    conn.commit()
    return get_league_by_id(conn, cur.lastrowid)


def get_league_by_id(conn: sqlite3.Connection, league_id: int) -> dict:
    row = conn.execute("SELECT * FROM league WHERE id = ?", (league_id,)).fetchone()
    if row is None:
        raise KeyError(league_id)
    return dict(row)


def get_league_by_code(conn: sqlite3.Connection, code: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM league WHERE code = ? COLLATE NOCASE", (code.strip(),)
    ).fetchone()
    return dict(row) if row else None


def update_league(conn: sqlite3.Connection, league_id: int, patch: dict) -> dict:
    if patch.get("daily_min_min") is not None:
        conn.execute(
            "UPDATE league SET daily_min_min = ? WHERE id = ?",
            (max(1, int(patch["daily_min_min"])), league_id),
        )
    if patch.get("name"):
        conn.execute(
            "UPDATE league SET name = ? WHERE id = ?", (patch["name"].strip(), league_id)
        )
    conn.commit()
    return get_league_by_id(conn, league_id)


# --------------------------------------------------------------------------- #
# membros
# --------------------------------------------------------------------------- #


def join_league(conn: sqlite3.Connection, league_id: int, name: str) -> dict:
    """Entra na liga com um apelido. Apelido já existente = é a mesma pessoa voltando."""
    name = name.strip()
    if not name:
        raise ValueError("escolha um apelido")
    if len(name) > 24:
        raise ValueError("apelido muito longo (máx. 24 caracteres)")

    existing = conn.execute(
        "SELECT * FROM member WHERE league_id = ? AND name = ? COLLATE NOCASE",
        (league_id, name),
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE member SET last_seen = ? WHERE id = ?", (now_iso(), existing["id"])
        )
        conn.commit()
        return get_member(conn, existing["id"])

    slot = _next_color_slot(conn, "member", league_id)
    cur = conn.execute(
        """INSERT INTO member (league_id, name, color_slot, created_at, last_seen)
           VALUES (?, ?, ?, ?, ?)""",
        (league_id, name, slot, now_iso(), now_iso()),
    )
    conn.commit()
    return get_member(conn, cur.lastrowid)


def get_member(conn: sqlite3.Connection, member_id: int) -> dict:
    row = conn.execute("SELECT * FROM member WHERE id = ?", (member_id,)).fetchone()
    if row is None:
        raise KeyError(member_id)
    return dict(row)


def list_members(conn: sqlite3.Connection, league_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM member WHERE league_id = ? ORDER BY color_slot, name", (league_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def update_member(conn: sqlite3.Connection, member_id: int, patch: dict) -> dict:
    if patch.get("weekly_goal_min") is not None:
        conn.execute(
            "UPDATE member SET weekly_goal_min = ? WHERE id = ?",
            (max(1, int(patch["weekly_goal_min"])), member_id),
        )
    conn.commit()
    return get_member(conn, member_id)


def touch_member(conn: sqlite3.Connection, member_id: int) -> None:
    conn.execute("UPDATE member SET last_seen = ? WHERE id = ?", (now_iso(), member_id))
    conn.commit()


# --------------------------------------------------------------------------- #
# matérias (catálogo compartilhado da liga)
# --------------------------------------------------------------------------- #


def list_subjects(conn: sqlite3.Connection, league_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM subject WHERE league_id = ? ORDER BY color_slot, name", (league_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def create_subject(conn: sqlite3.Connection, league_id: int, name: str) -> dict:
    name = name.strip()
    if not name:
        raise ValueError("nome da matéria não pode ser vazio")
    if len(name) > 40:
        raise ValueError("nome da matéria muito longo (máx. 40 caracteres)")

    existing = conn.execute(
        "SELECT * FROM subject WHERE league_id = ? AND name = ? COLLATE NOCASE",
        (league_id, name),
    ).fetchone()
    if existing:
        return dict(existing)

    slot = _next_color_slot(conn, "subject", league_id)
    cur = conn.execute(
        "INSERT INTO subject (league_id, name, color_slot, created_at) VALUES (?, ?, ?, ?)",
        (league_id, name, slot, now_iso()),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM subject WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


# --------------------------------------------------------------------------- #
# sessões
# --------------------------------------------------------------------------- #

_SESSION_SELECT = """
SELECT s.*, m.name AS member_name, m.color_slot AS member_slot,
       subj.name AS subject_name, subj.color_slot AS subject_slot
  FROM session s
  JOIN member  m    ON m.id    = s.member_id
  JOIN subject subj ON subj.id = s.subject_id
"""


def create_session(
    conn: sqlite3.Connection,
    member_id: int,
    subject_id: int,
    day: str,
    minutes: int,
    focus: int | None = None,
    notes: str | None = None,
    source: str = "manual",
) -> dict:
    minutes = int(minutes)
    if minutes <= 0:
        raise ValueError("a sessão precisa ter duração positiva")
    if minutes > 24 * 60:
        raise ValueError("duração acima de 24h — confira o valor")
    if focus is not None and not 1 <= int(focus) <= 5:
        raise ValueError("foco deve estar entre 1 e 5")

    cur = conn.execute(
        """INSERT INTO session (member_id, subject_id, day, minutes, focus, notes,
                                source, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            member_id,
            subject_id,
            day,
            minutes,
            focus,
            (notes or "").strip() or None,
            "timer" if source == "timer" else "manual",
            now_iso(),
        ),
    )
    conn.commit()
    return get_session(conn, cur.lastrowid)


def get_session(conn: sqlite3.Connection, session_id: int) -> dict:
    row = conn.execute(_SESSION_SELECT + " WHERE s.id = ?", (session_id,)).fetchone()
    if row is None:
        raise KeyError(session_id)
    return dict(row)


def update_session(conn: sqlite3.Connection, session_id: int, patch: dict) -> dict:
    fields, values = [], []
    for key in ("subject_id", "day", "minutes", "focus", "notes"):
        if key in patch and patch[key] is not None:
            fields.append(f"{key} = ?")
            values.append(patch[key])
    if fields:
        values.append(session_id)
        conn.execute(f"UPDATE session SET {', '.join(fields)} WHERE id = ?", values)
        conn.commit()
    return get_session(conn, session_id)


def delete_session(conn: sqlite3.Connection, session_id: int) -> None:
    conn.execute("DELETE FROM session WHERE id = ?", (session_id,))
    conn.commit()


def list_sessions(
    conn: sqlite3.Connection,
    league_id: int,
    member_id: int | None = None,
    since: str | None = None,
    limit: int | None = None,
) -> list[dict]:
    sql = _SESSION_SELECT + " WHERE m.league_id = ?"
    params: list = [league_id]
    if member_id is not None:
        sql += " AND s.member_id = ?"
        params.append(member_id)
    if since:
        sql += " AND s.day >= ?"
        params.append(since)
    sql += " ORDER BY s.day DESC, s.id DESC"
    if limit:
        sql += " LIMIT ?"
        params.append(int(limit))
    return [dict(r) for r in conn.execute(sql, params).fetchall()]
