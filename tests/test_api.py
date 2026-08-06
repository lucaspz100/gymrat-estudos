"""Testes de ponta a ponta da API, cada um contra um banco temporário próprio."""

from datetime import date, timedelta

import pytest

pytest.importorskip("httpx", reason="TestClient do FastAPI precisa de httpx")

from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GYMRAT_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("GYMRAT_SECRET", "segredo-de-teste")

    # os módulos leem GYMRAT_DB no import, então recarregamos com o env já setado
    import importlib

    from app import auth, db, main

    importlib.reload(db)
    importlib.reload(auth)
    importlib.reload(main)

    with TestClient(main.app) as c:
        yield c


def make_league(client, name="Liga Teste", daily=25):
    res = client.post("/api/leagues", json={"name": name, "daily_min_min": daily})
    assert res.status_code == 200
    return res.json()["league"]


def join(client, code, name):
    res = client.post(f"/api/leagues/{code}/join", json={"name": name})
    assert res.status_code == 200, res.text
    return res.json()["member"]


def test_criar_liga_gera_codigo_de_6_caracteres(client):
    league = make_league(client)
    assert len(league["code"]) == 6
    assert league["code"].isalnum() and league["code"].isupper()


def test_codigos_de_ligas_diferentes_nao_colidem(client):
    codes = {make_league(client, f"Liga {i}")["code"] for i in range(15)}
    assert len(codes) == 15


def test_entrar_com_codigo_inexistente_da_404(client):
    assert client.post("/api/leagues/ZZZZZZ/join", json={"name": "Ana"}).status_code == 404


def test_dashboard_exige_cookie(client):
    client.cookies.clear()
    assert client.get("/api/dashboard").status_code == 401


def test_mesmo_apelido_volta_para_o_mesmo_membro(client):
    league = make_league(client)
    first = join(client, league["code"], "Ana")
    again = join(client, league["code"], "ana")  # case-insensitive
    assert first["id"] == again["id"]


def test_fluxo_completo_de_registro(client):
    league = make_league(client)
    join(client, league["code"], "Ana")

    subject = client.post("/api/subjects", json={"name": "Cálculo"}).json()
    res = client.post(
        "/api/sessions", json={"subject_id": subject["id"], "minutes": 45, "focus": 4}
    )
    assert res.status_code == 200, res.text

    data = client.get("/api/dashboard").json()
    assert data["my"]["logged_today"] == 45
    assert data["my"]["streak"] == 1
    assert data["ranking"][0]["name"] == "Ana"
    assert data["my"]["subjects"][0]["name"] == "Cálculo"
    assert len(data["feed"]) == 1


def test_sessao_abaixo_do_minimo_nao_liga_a_ofensiva(client):
    league = make_league(client, daily=60)
    join(client, league["code"], "Ana")
    subject = client.post("/api/subjects", json={"name": "Física"}).json()
    client.post("/api/sessions", json={"subject_id": subject["id"], "minutes": 30})

    data = client.get("/api/dashboard").json()
    assert data["my"]["logged_today"] == 30
    assert data["my"]["streak"] == 0


def test_nao_da_para_registrar_no_futuro(client):
    league = make_league(client)
    join(client, league["code"], "Ana")
    subject = client.post("/api/subjects", json={"name": "Química"}).json()

    amanha = (date.today() + timedelta(days=1)).isoformat()
    res = client.post(
        "/api/sessions", json={"subject_id": subject["id"], "minutes": 30, "day": amanha}
    )
    assert res.status_code == 400


def test_retroativo_limitado_a_sete_dias(client):
    league = make_league(client)
    join(client, league["code"], "Ana")
    subject = client.post("/api/subjects", json={"name": "História"}).json()

    ok = (date.today() - timedelta(days=6)).isoformat()
    velho = (date.today() - timedelta(days=8)).isoformat()
    assert client.post(
        "/api/sessions", json={"subject_id": subject["id"], "minutes": 30, "day": ok}
    ).status_code == 200
    assert client.post(
        "/api/sessions", json={"subject_id": subject["id"], "minutes": 30, "day": velho}
    ).status_code == 400


def test_nao_da_para_apagar_sessao_de_outra_pessoa(client):
    league = make_league(client)
    join(client, league["code"], "Ana")
    subject = client.post("/api/subjects", json={"name": "Inglês"}).json()
    session = client.post(
        "/api/sessions", json={"subject_id": subject["id"], "minutes": 40}
    ).json()

    join(client, league["code"], "Bia")  # troca a identidade do cookie
    assert client.delete(f"/api/sessions/{session['id']}").status_code == 403

    join(client, league["code"], "Ana")
    assert client.delete(f"/api/sessions/{session['id']}").status_code == 200


def test_sessao_de_outra_liga_nao_e_visivel(client):
    liga_a = make_league(client, "A")
    join(client, liga_a["code"], "Ana")
    subject = client.post("/api/subjects", json={"name": "Só da liga A"}).json()
    client.post("/api/sessions", json={"subject_id": subject["id"], "minutes": 60})

    liga_b = make_league(client, "B")
    join(client, liga_b["code"], "Bia")
    data = client.get("/api/dashboard").json()

    assert data["feed"] == []
    assert data["subjects"] == []
    assert [r["name"] for r in data["ranking"]] == ["Bia"]


def test_materia_de_outra_liga_e_rejeitada(client):
    liga_a = make_league(client, "A")
    join(client, liga_a["code"], "Ana")
    subject = client.post("/api/subjects", json={"name": "Cálculo"}).json()

    liga_b = make_league(client, "B")
    join(client, liga_b["code"], "Bia")
    res = client.post("/api/sessions", json={"subject_id": subject["id"], "minutes": 30})
    assert res.status_code == 404


def test_materia_repetida_nao_duplica(client):
    league = make_league(client)
    join(client, league["code"], "Ana")
    first = client.post("/api/subjects", json={"name": "Cálculo"}).json()
    again = client.post("/api/subjects", json={"name": "cálculo"}).json()
    assert first["id"] == again["id"]


def test_membros_recebem_slots_de_cor_distintos(client):
    league = make_league(client)
    slots = {join(client, league["code"], f"P{i}")["color_slot"] for i in range(5)}
    assert slots == {1, 2, 3, 4, 5}


def test_ranking_ordena_ofensiva_antes_de_volume(client):
    league = make_league(client)
    hoje = date.today()

    join(client, league["code"], "Consistente")
    subject = client.post("/api/subjects", json={"name": "Estudo"}).json()
    for i in range(3):
        dia = (hoje - timedelta(days=i)).isoformat()
        client.post(
            "/api/sessions", json={"subject_id": subject["id"], "minutes": 30, "day": dia}
        )

    join(client, league["code"], "Maratonista")
    client.post("/api/sessions", json={"subject_id": subject["id"], "minutes": 600})

    board = client.get("/api/dashboard").json()["ranking"]
    assert [r["name"] for r in board] == ["Consistente", "Maratonista"]
    assert board[0]["streak"] == 3
    assert board[1]["week_minutes"] == 600


def test_alterar_minimo_da_liga_recalcula_ofensiva(client):
    league = make_league(client, daily=25)
    join(client, league["code"], "Ana")
    subject = client.post("/api/subjects", json={"name": "Estudo"}).json()
    client.post("/api/sessions", json={"subject_id": subject["id"], "minutes": 30})

    assert client.get("/api/dashboard").json()["my"]["streak"] == 1

    client.patch("/api/league", json={"daily_min_min": 60})
    assert client.get("/api/dashboard").json()["my"]["streak"] == 0


def test_meta_semanal_e_individual(client):
    league = make_league(client)
    join(client, league["code"], "Ana")
    client.patch("/api/me", json={"weekly_goal_min": 300})

    join(client, league["code"], "Bia")
    assert client.get("/api/me").json()["member"]["weekly_goal_min"] == 600

    join(client, league["code"], "Ana")
    assert client.get("/api/dashboard").json()["my"]["week_goal_min"] == 300


def test_duracao_absurda_e_rejeitada(client):
    league = make_league(client)
    join(client, league["code"], "Ana")
    subject = client.post("/api/subjects", json={"name": "Estudo"}).json()
    assert client.post(
        "/api/sessions", json={"subject_id": subject["id"], "minutes": 2000}
    ).status_code == 422
    assert client.post(
        "/api/sessions", json={"subject_id": subject["id"], "minutes": 0}
    ).status_code == 422
