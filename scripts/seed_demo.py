"""Cria uma liga de demonstração com histórico, para ver o app com dados reais.

    python3 scripts/seed_demo.py

Imprime o código da liga no final. É uma liga como outra qualquer — para descartar,
basta não usá-la (ou apagar o estudos.db, que zera tudo).
"""

from __future__ import annotations

import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db  # noqa: E402

SUBJECTS = ["Cálculo", "Física", "Redação", "Inglês", "História", "Programação"]

# (apelido, prob. de estudar no dia, minutos típicos, meta semanal)
PEOPLE = [
    ("Lucas", 0.85, (40, 130), 600),
    ("Marina", 0.70, (30, 90), 420),
    ("Téo", 0.45, (60, 180), 500),
    ("Bruna", 0.92, (25, 60), 300),
]


def main() -> None:
    random.seed(7)
    db.init_db()
    today = date.today()

    with db.session_scope() as conn:
        league = db.create_league(conn, "Liga Demo", daily_min_min=25)
        subjects = [db.create_subject(conn, league["id"], name) for name in SUBJECTS]

        for name, prob, (lo, hi), goal in PEOPLE:
            member = db.join_league(conn, league["id"], name)
            db.update_member(conn, member["id"], {"weekly_goal_min": goal})

            for back in range(70, -1, -1):
                day = today - timedelta(days=back)
                if day.weekday() == 6 and random.random() < 0.6:
                    continue  # domingo costuma ser folga
                if random.random() > prob:
                    continue

                for _ in range(random.choice([1, 1, 1, 2])):
                    conn.execute(
                        """INSERT INTO session (member_id, subject_id, day, minutes,
                                                focus, notes, source, created_at)
                           VALUES (?, ?, ?, ?, ?, NULL, ?, ?)""",
                        (
                            member["id"],
                            random.choice(subjects)["id"],
                            day.isoformat(),
                            random.randint(lo, hi),
                            random.randint(2, 5),
                            random.choice(["manual", "timer"]),
                            db.now_iso(),
                        ),
                    )
        conn.commit()

    print(f"Liga demo criada. Código: {league['code']}")
    print(f"Abra: http://localhost:8765/?code={league['code']}")


if __name__ == "__main__":
    main()
