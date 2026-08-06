"""API e servidor do GymRat dos Estudos."""

from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Iterator

from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, db, stats

WEB_DIR = Path(__file__).resolve().parent / "web"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="GymRat dos Estudos", docs_url="/api/docs", redoc_url=None, lifespan=lifespan
)


def get_conn() -> Iterator[sqlite3.Connection]:
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# identidade
# --------------------------------------------------------------------------- #


class Identity:
    def __init__(self, league: dict, member: dict) -> None:
        self.league = league
        self.member = member


def current_identity(
    gr_id: str | None = Cookie(default=None, alias=auth.COOKIE_NAME),
    conn: sqlite3.Connection = Depends(get_conn),
) -> Identity:
    parsed = auth.verify(gr_id)
    if parsed is None:
        raise HTTPException(status_code=401, detail="entre em uma liga para continuar")

    league_id, member_id = parsed
    try:
        member = db.get_member(conn, member_id)
        league = db.get_league_by_id(conn, league_id)
    except KeyError:
        raise HTTPException(status_code=401, detail="sessão expirada, entre de novo")

    if member["league_id"] != league["id"]:
        raise HTTPException(status_code=401, detail="sessão inválida")

    db.touch_member(conn, member_id)
    return Identity(league, member)


def _set_cookie(response: Response, league_id: int, member_id: int) -> None:
    response.set_cookie(
        auth.COOKIE_NAME,
        auth.issue(league_id, member_id),
        max_age=auth.COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
    )


# --------------------------------------------------------------------------- #
# schemas
# --------------------------------------------------------------------------- #


class LeagueIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    daily_min_min: int = Field(default=25, ge=1, le=600)


class JoinIn(BaseModel):
    name: str = Field(min_length=1, max_length=24)


class SubjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class SessionIn(BaseModel):
    subject_id: int
    minutes: int = Field(ge=1, le=24 * 60)
    day: str | None = None
    focus: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=280)
    source: str = "manual"


class SessionPatch(BaseModel):
    subject_id: int | None = None
    minutes: int | None = Field(default=None, ge=1, le=24 * 60)
    day: str | None = None
    focus: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=280)


class MemberPatch(BaseModel):
    weekly_goal_min: int = Field(ge=1, le=100 * 60)


class LeaguePatch(BaseModel):
    name: str | None = Field(default=None, max_length=40)
    daily_min_min: int | None = Field(default=None, ge=1, le=600)


# --------------------------------------------------------------------------- #
# entrada
# --------------------------------------------------------------------------- #


@app.post("/api/leagues")
def create_league(
    body: LeagueIn, response: Response, conn: sqlite3.Connection = Depends(get_conn)
) -> dict:
    league = db.create_league(conn, body.name, body.daily_min_min)
    return {"league": league}


@app.get("/api/leagues/{code}")
def peek_league(code: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    league = db.get_league_by_code(conn, code)
    if league is None:
        raise HTTPException(status_code=404, detail="liga não encontrada")
    members = db.list_members(conn, league["id"])
    return {
        "league": {"code": league["code"], "name": league["name"]},
        "members": [{"name": m["name"], "color_slot": m["color_slot"]} for m in members],
    }


@app.post("/api/leagues/{code}/join")
def join_league(
    code: str,
    body: JoinIn,
    response: Response,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    league = db.get_league_by_code(conn, code)
    if league is None:
        raise HTTPException(status_code=404, detail="liga não encontrada")
    try:
        member = db.join_league(conn, league["id"], body.name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    _set_cookie(response, league["id"], member["id"])
    return {"league": league, "member": member}


@app.post("/api/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(auth.COOKIE_NAME)
    return {"ok": True}


@app.get("/api/me")
def me(identity: Identity = Depends(current_identity)) -> dict:
    return {"league": identity.league, "member": identity.member}


# --------------------------------------------------------------------------- #
# dashboard
# --------------------------------------------------------------------------- #


@app.get("/api/dashboard")
def dashboard(
    weeks: int = 26,
    identity: Identity = Depends(current_identity),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    weeks = max(4, min(53, weeks))
    league, member = identity.league, identity.member
    daily_min = league["daily_min_min"]
    today = date.today()

    all_sessions = db.list_sessions(conn, league["id"])
    mine = [s for s in all_sessions if s["member_id"] == member["id"]]
    members = db.list_members(conn, league["id"])

    days = stats.counted_days(mine, daily_min)
    week_min = stats.minutes_in_week(mine, today)
    goal = max(1, member["weekly_goal_min"])

    board = stats.ranking(members, all_sessions, daily_min, today)

    # Uma série por membro para o gráfico de volume semanal da liga.
    league_weekly = []
    for m in members[: db.MAX_COLOR_SLOTS]:
        their = [s for s in all_sessions if s["member_id"] == m["id"]]
        league_weekly.append(
            {
                "member_id": m["id"],
                "name": m["name"],
                "color_slot": m["color_slot"],
                "points": stats.weekly_volume(their, today, weeks=12),
            }
        )

    return {
        "today": today.isoformat(),
        "week_start": stats.week_start(today).isoformat(),
        "league": {
            "code": league["code"],
            "name": league["name"],
            "daily_min_min": daily_min,
        },
        "me": {
            "id": member["id"],
            "name": member["name"],
            "color_slot": member["color_slot"],
            "weekly_goal_min": goal,
        },
        "members": members,
        "subjects": db.list_subjects(conn, league["id"]),
        "ranking": board,
        "my": {
            "streak": stats.current_streak(days, today),
            "week_minutes": week_min,
            "week_goal_min": goal,
            "goal_pct": round(100 * week_min / goal),
            "logged_today": sum(
                int(s["minutes"]) for s in mine if s["day"] == today.isoformat()
            ),
            "records": stats.personal_records(mine, daily_min),
            "heatmap": stats.heatmap(mine, today, weeks=weeks),
            "weekly": stats.weekly_volume(mine, today, weeks=12),
            "subjects": stats.subject_split(mine),
        },
        "league_weekly": league_weekly,
        "feed": db.list_sessions(conn, league["id"], limit=40),
        "my_sessions": mine[:60],
    }


# --------------------------------------------------------------------------- #
# escrita
# --------------------------------------------------------------------------- #


@app.post("/api/subjects")
def add_subject(
    body: SubjectIn,
    identity: Identity = Depends(current_identity),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    try:
        return db.create_subject(conn, identity.league["id"], body.name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/sessions")
def add_session(
    body: SessionIn,
    identity: Identity = Depends(current_identity),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    subject = conn.execute(
        "SELECT * FROM subject WHERE id = ? AND league_id = ?",
        (body.subject_id, identity.league["id"]),
    ).fetchone()
    if subject is None:
        raise HTTPException(status_code=404, detail="matéria não encontrada nesta liga")

    day = _validate_day(body.day)
    try:
        return db.create_session(
            conn,
            member_id=identity.member["id"],
            subject_id=body.subject_id,
            day=day,
            minutes=body.minutes,
            focus=body.focus,
            notes=body.notes,
            source=body.source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _owned_session(conn: sqlite3.Connection, session_id: int, member_id: int) -> dict:
    try:
        row = db.get_session(conn, session_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="sessão não encontrada")
    if row["member_id"] != member_id:
        raise HTTPException(status_code=403, detail="essa sessão é de outra pessoa")
    return row


def _validate_day(value: str | None) -> str:
    """Aceita hoje e até 7 dias atrás — retroativo demais mataria a ofensiva como métrica."""
    today = date.today()
    if not value:
        return today.isoformat()
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=400, detail="data inválida")
    if parsed > today:
        raise HTTPException(status_code=400, detail="não dá pra logar estudo no futuro")
    if parsed < today - timedelta(days=7):
        raise HTTPException(
            status_code=400, detail="só dá pra registrar até 7 dias atrás"
        )
    return parsed.isoformat()


@app.patch("/api/sessions/{session_id}")
def edit_session(
    session_id: int,
    body: SessionPatch,
    identity: Identity = Depends(current_identity),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    _owned_session(conn, session_id, identity.member["id"])
    patch = body.model_dump(exclude_none=True)
    if "day" in patch:
        patch["day"] = _validate_day(patch["day"])
    try:
        return db.update_session(conn, session_id, patch)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/sessions/{session_id}")
def remove_session(
    session_id: int,
    identity: Identity = Depends(current_identity),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    _owned_session(conn, session_id, identity.member["id"])
    db.delete_session(conn, session_id)
    return {"ok": True}


@app.patch("/api/me")
def edit_me(
    body: MemberPatch,
    identity: Identity = Depends(current_identity),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    return db.update_member(conn, identity.member["id"], body.model_dump())


@app.patch("/api/league")
def edit_league(
    body: LeaguePatch,
    identity: Identity = Depends(current_identity),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    return db.update_league(
        conn, identity.league["id"], body.model_dump(exclude_none=True)
    )


# --------------------------------------------------------------------------- #
# páginas
# --------------------------------------------------------------------------- #

class RevalidatingStatics(StaticFiles):
    """`no-cache` = usa o cache, mas confere o ETag antes.

    Sem isso o navegador serve CSS/JS antigos depois de um deploy e a pessoa vê uma
    versão quebrada até limpar o cache na mão. A revalidação custa um 304.
    """

    def file_response(self, *args, **kwargs):  # type: ignore[override]
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/static", RevalidatingStatics(directory=WEB_DIR), name="static")

_NO_CACHE = {"Cache-Control": "no-cache"}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html", headers=_NO_CACHE)


@app.get("/l/{code}")
def league_page(code: str) -> FileResponse:
    return FileResponse(WEB_DIR / "app.html", headers=_NO_CACHE)


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}
