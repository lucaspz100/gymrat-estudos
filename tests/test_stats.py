from datetime import date, timedelta

import pytest

from app import stats

TODAY = date(2026, 8, 4)  # uma terça-feira


def session(day: date, minutes: int, subject_id: int = 1, member_id: int = 1) -> dict:
    return {
        "member_id": member_id,
        "subject_id": subject_id,
        "subject_name": f"Matéria {subject_id}",
        "subject_slot": subject_id,
        "day": day.isoformat(),
        "minutes": minutes,
    }


def days_ago(n: int) -> date:
    return TODAY - timedelta(days=n)


# --------------------------------------------------------------- ofensiva --- #


def test_dia_abaixo_do_minimo_nao_conta():
    sessions = [session(days_ago(0), 20), session(days_ago(1), 40)]
    assert stats.counted_days(sessions, daily_min=25) == {days_ago(1)}


def test_sessoes_do_mesmo_dia_somam_para_bater_o_minimo():
    sessions = [session(days_ago(0), 15), session(days_ago(0), 15)]
    assert stats.counted_days(sessions, daily_min=25) == {TODAY}


def test_streak_conta_dias_consecutivos():
    sessions = [session(days_ago(i), 30) for i in range(5)]
    days = stats.counted_days(sessions, 25)
    assert stats.current_streak(days, TODAY) == 5


def test_hoje_em_aberto_nao_quebra_a_ofensiva():
    """Ainda não estudei hoje, mas estudei ontem e anteontem: ofensiva viva em 2."""
    sessions = [session(days_ago(1), 30), session(days_ago(2), 30)]
    days = stats.counted_days(sessions, 25)
    assert stats.current_streak(days, TODAY) == 2


def test_ontem_em_branco_quebra_a_ofensiva():
    sessions = [session(days_ago(2), 30), session(days_ago(3), 30)]
    days = stats.counted_days(sessions, 25)
    assert stats.current_streak(days, TODAY) == 0


def test_estudar_hoje_apos_pausa_reinicia_em_um():
    sessions = [session(days_ago(0), 30), session(days_ago(5), 30)]
    days = stats.counted_days(sessions, 25)
    assert stats.current_streak(days, TODAY) == 1


def test_streak_sem_sessao_alguma():
    assert stats.current_streak(set(), TODAY) == 0
    assert stats.best_streak(set()) == 0


def test_recorde_de_ofensiva_pega_a_maior_sequencia_passada():
    sessions = [session(days_ago(i), 30) for i in (10, 11, 12, 13)] + [
        session(days_ago(0), 30)
    ]
    days = stats.counted_days(sessions, 25)
    assert stats.best_streak(days) == 4
    assert stats.current_streak(days, TODAY) == 1


# ----------------------------------------------------------------- volume --- #


def test_semana_comeca_na_segunda():
    assert stats.week_start(date(2026, 8, 4)) == date(2026, 8, 3)  # ter -> seg
    assert stats.week_start(date(2026, 8, 3)) == date(2026, 8, 3)  # seg -> ela mesma
    assert stats.week_start(date(2026, 8, 9)) == date(2026, 8, 3)  # dom -> seg anterior


def test_minutos_da_semana_ignora_semana_anterior():
    sessions = [
        session(date(2026, 8, 3), 60),  # segunda, semana atual
        session(date(2026, 8, 4), 30),  # terça, semana atual
        session(date(2026, 8, 2), 90),  # domingo, semana anterior
    ]
    assert stats.minutes_in_week(sessions, TODAY) == 90


def test_weekly_volume_preenche_semanas_vazias():
    out = stats.weekly_volume([session(TODAY, 45)], TODAY, weeks=4)
    assert len(out) == 4
    assert [w["minutes"] for w in out] == [0, 0, 0, 45]
    assert out[-1]["week_start"] == "2026-08-03"


def test_subject_split_ordena_por_tempo():
    sessions = [
        session(TODAY, 30, subject_id=1),
        session(TODAY, 90, subject_id=2),
        session(days_ago(1), 20, subject_id=1),
    ]
    split = stats.subject_split(sessions)
    assert [(s["subject_id"], s["minutes"], s["sessions"]) for s in split] == [
        (2, 90, 1),
        (1, 50, 2),
    ]


def test_heatmap_cobre_semanas_completas_e_marca_futuro():
    cells = stats.heatmap([session(TODAY, 45)], TODAY, weeks=4)
    assert len(cells) == 28
    assert cells[0]["day"] == "2026-07-13"  # segunda, 4 semanas atrás
    assert cells[-1]["day"] == "2026-08-09"  # domingo da semana atual
    assert [c for c in cells if c["day"] == TODAY.isoformat()][0]["minutes"] == 45
    assert all(c["future"] for c in cells if c["day"] > TODAY.isoformat())


# --------------------------------------------------------------- recordes --- #


def test_recordes_pessoais():
    sessions = [
        session(days_ago(0), 50),
        session(days_ago(0), 40),  # dia de 90min
        session(days_ago(1), 120),  # maior sessão única
    ]
    r = stats.personal_records(sessions, daily_min=25)
    assert r["best_session_min"] == 120
    assert r["best_day_min"] == 120
    assert r["best_day"] == days_ago(1).isoformat()
    assert r["total_min"] == 210
    assert r["total_sessions"] == 3


def test_recordes_sem_sessao():
    r = stats.personal_records([], daily_min=25)
    assert r["best_streak"] == 0
    assert r["best_day"] is None
    assert r["total_min"] == 0


# ---------------------------------------------------------------- ranking --- #


def member(mid: int, name: str, goal: int = 600) -> dict:
    return {"id": mid, "name": name, "color_slot": mid, "weekly_goal_min": goal}


def test_ranking_ordena_por_ofensiva():
    members = [member(1, "Ana"), member(2, "Bia")]
    sessions = [session(days_ago(i), 30, member_id=1) for i in range(3)] + [
        session(days_ago(0), 30, member_id=2)
    ]
    board = stats.ranking(members, sessions, daily_min=25, today=TODAY)
    assert [(r["name"], r["streak"], r["position"]) for r in board] == [
        ("Ana", 3, 1),
        ("Bia", 1, 2),
    ]


def test_minutos_da_semana_desempatam_ofensiva_igual():
    members = [member(1, "Ana"), member(2, "Bia")]
    sessions = [session(days_ago(0), 30, member_id=1), session(days_ago(0), 200, member_id=2)]
    board = stats.ranking(members, sessions, daily_min=25, today=TODAY)
    assert [r["name"] for r in board] == ["Bia", "Ana"]
    assert board[0]["week_minutes"] == 200


def test_maratonar_nao_supera_quem_tem_ofensiva():
    """O ponto do ranking: 10h num dia só perde para 3 dias seguidos."""
    members = [member(1, "Consistente"), member(2, "Maratonista")]
    sessions = [session(days_ago(i), 30, member_id=1) for i in range(3)] + [
        session(days_ago(0), 600, member_id=2)
    ]
    board = stats.ranking(members, sessions, daily_min=25, today=TODAY)
    assert board[0]["name"] == "Consistente"
    assert board[1]["week_minutes"] == 600  # o volume aparece, mas não manda


def test_membro_sem_sessao_entra_zerado():
    board = stats.ranking([member(1, "Ana")], [], daily_min=25, today=TODAY)
    assert board[0]["streak"] == 0
    assert board[0]["week_minutes"] == 0
    assert board[0]["goal_pct"] == 0
    assert board[0]["active_today"] is False


def test_percentual_da_meta_usa_meta_individual():
    members = [member(1, "Ana", goal=300), member(2, "Bia", goal=600)]
    sessions = [session(days_ago(0), 150, member_id=1), session(days_ago(0), 150, member_id=2)]
    board = stats.ranking(members, sessions, daily_min=25, today=TODAY)
    pcts = {r["name"]: r["goal_pct"] for r in board}
    assert pcts == {"Ana": 50, "Bia": 25}


@pytest.mark.parametrize("minutes,expected", [(24, False), (25, True), (26, True)])
def test_active_today_respeita_o_minimo_da_liga(minutes, expected):
    board = stats.ranking(
        [member(1, "Ana")], [session(TODAY, minutes)], daily_min=25, today=TODAY
    )
    assert board[0]["active_today"] is expected
