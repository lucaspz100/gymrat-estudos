"""Regras da competição e agregações.

Tudo aqui é função pura sobre listas de dicts (as linhas que `db.list_sessions`
devolve), sem tocar no banco — é o que torna as regras testáveis.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

DAY = timedelta(days=1)


def parse_day(value: str | date) -> date:
    return value if isinstance(value, date) else date.fromisoformat(value)


def week_start(d: date) -> date:
    """Segunda-feira da semana de `d`."""
    return d - timedelta(days=d.weekday())


# --------------------------------------------------------------------------- #
# ofensiva
# --------------------------------------------------------------------------- #


def minutes_by_day(sessions: list[dict]) -> dict[date, int]:
    total: dict[date, int] = defaultdict(int)
    for s in sessions:
        total[parse_day(s["day"])] += int(s["minutes"])
    return dict(total)


def counted_days(sessions: list[dict], daily_min: int) -> set[date]:
    """Dias que batem o mínimo diário da liga — são os que valem ofensiva."""
    return {d for d, m in minutes_by_day(sessions).items() if m >= daily_min}


def current_streak(days: set[date], today: date) -> int:
    """Dias consecutivos batendo o mínimo, contando de hoje para trás.

    O dia de hoje ainda está em aberto: se ainda não bateu a meta, a ofensiva não
    quebra — ela só é contada a partir de ontem. Quebra de verdade acontece quando
    ontem também ficou em branco.
    """
    if not days:
        return 0

    cursor = today if today in days else today - DAY
    floor = min(days)
    streak = 0
    while cursor >= floor and cursor in days:
        streak += 1
        cursor -= DAY
    return streak


def best_streak(days: set[date]) -> int:
    if not days:
        return 0
    ordered = sorted(days)
    best = run = 1
    for prev, cur in zip(ordered, ordered[1:]):
        run = run + 1 if cur - prev == DAY else 1
        best = max(best, run)
    return best


# --------------------------------------------------------------------------- #
# volume
# --------------------------------------------------------------------------- #


def minutes_in_week(sessions: list[dict], reference: date) -> int:
    start = week_start(reference)
    end = start + timedelta(days=6)
    return sum(
        int(s["minutes"]) for s in sessions if start <= parse_day(s["day"]) <= end
    )


def weekly_volume(sessions: list[dict], today: date, weeks: int = 12) -> list[dict]:
    """Minutos por semana, da mais antiga para a atual. Semanas vazias entram com 0."""
    by_week: dict[date, int] = defaultdict(int)
    for s in sessions:
        by_week[week_start(parse_day(s["day"]))] += int(s["minutes"])

    current = week_start(today)
    out = []
    for i in range(weeks - 1, -1, -1):
        start = current - timedelta(weeks=i)
        out.append({"week_start": start.isoformat(), "minutes": by_week.get(start, 0)})
    return out


def subject_split(sessions: list[dict]) -> list[dict]:
    """Minutos por matéria, do maior para o menor."""
    totals: dict[int, dict] = {}
    for s in sessions:
        entry = totals.setdefault(
            s["subject_id"],
            {
                "subject_id": s["subject_id"],
                "name": s["subject_name"],
                "color_slot": s["subject_slot"],
                "minutes": 0,
                "sessions": 0,
            },
        )
        entry["minutes"] += int(s["minutes"])
        entry["sessions"] += 1
    return sorted(totals.values(), key=lambda e: -e["minutes"])


def heatmap(sessions: list[dict], today: date, weeks: int = 26) -> list[dict]:
    """Uma célula por dia até hoje, alinhado em semanas que começam na segunda."""
    per_day = minutes_by_day(sessions)
    end = week_start(today) + timedelta(days=6)
    start = week_start(today) - timedelta(weeks=weeks - 1)

    cells, cursor = [], start
    while cursor <= end:
        cells.append(
            {
                "day": cursor.isoformat(),
                "minutes": per_day.get(cursor, 0),
                "future": cursor > today,
            }
        )
        cursor += DAY
    return cells


# --------------------------------------------------------------------------- #
# recordes pessoais
# --------------------------------------------------------------------------- #


def personal_records(sessions: list[dict], daily_min: int) -> dict:
    if not sessions:
        return {
            "best_session_min": 0,
            "best_day_min": 0,
            "best_day": None,
            "best_week_min": 0,
            "best_week": None,
            "best_streak": 0,
            "total_min": 0,
            "total_sessions": 0,
        }

    per_day = minutes_by_day(sessions)
    best_day, best_day_min = max(per_day.items(), key=lambda kv: kv[1])

    per_week: dict[date, int] = defaultdict(int)
    for d, m in per_day.items():
        per_week[week_start(d)] += m
    best_week, best_week_min = max(per_week.items(), key=lambda kv: kv[1])

    return {
        "best_session_min": max(int(s["minutes"]) for s in sessions),
        "best_day_min": best_day_min,
        "best_day": best_day.isoformat(),
        "best_week_min": best_week_min,
        "best_week": best_week.isoformat(),
        "best_streak": best_streak(counted_days(sessions, daily_min)),
        "total_min": sum(int(s["minutes"]) for s in sessions),
        "total_sessions": len(sessions),
    }


# --------------------------------------------------------------------------- #
# ranking da liga
# --------------------------------------------------------------------------- #


def ranking(
    members: list[dict], sessions: list[dict], daily_min: int, today: date
) -> list[dict]:
    """Classificação da liga.

    Critério principal: ofensiva atual (dias consecutivos batendo o mínimo diário).
    Desempate: minutos estudados na semana corrente. Os dois números aparecem na
    tabela — o ranking nunca é um número que ninguém consegue reconstruir.
    """
    by_member: dict[int, list[dict]] = defaultdict(list)
    for s in sessions:
        by_member[s["member_id"]].append(s)

    rows = []
    for m in members:
        mine = by_member.get(m["id"], [])
        days = counted_days(mine, daily_min)
        week_min = minutes_in_week(mine, today)
        goal = max(1, int(m["weekly_goal_min"]))
        rows.append(
            {
                "member_id": m["id"],
                "name": m["name"],
                "color_slot": m["color_slot"],
                "streak": current_streak(days, today),
                "best_streak": best_streak(days),
                "week_minutes": week_min,
                "week_goal_min": goal,
                "goal_pct": round(100 * week_min / goal),
                "days_this_week": len(
                    {d for d in days if week_start(d) == week_start(today)}
                ),
                "total_min": sum(int(s["minutes"]) for s in mine),
                "active_today": today in days,
            }
        )

    rows.sort(key=lambda r: (-r["streak"], -r["week_minutes"], r["name"].lower()))
    for i, row in enumerate(rows, start=1):
        row["position"] = i
    return rows
