# GymRat dos Estudos

Registro de estudo com a mecânica de um app de academia: você loga sessões, acumula
volume, mantém uma ofensiva e disputa um ranking com os amigos.

A métrica é **tempo focado**. O ranking é por **ofensiva** (dias seguidos batendo o
mínimo diário), com os **minutos da semana** como desempate — as duas colunas ficam
visíveis, então dá pra reconstruir a classificação na mão.

## Rodando localmente

```bash
python3 -m pip install -r requirements.txt
```

```bash
python3 -m uvicorn app.main:app --reload --port 8765
```

Abra <http://localhost:8765>. Para acessar do celular na mesma Wi-Fi, suba com
`--host 0.0.0.0` e use o IP do Mac (`ipconfig getifaddr en0`).

Para ver o app com dados antes de ter histórico próprio:

```bash
python3 scripts/seed_demo.py
```

Cria uma "Liga Demo" com 4 pessoas e ~10 semanas de sessões, e imprime o código.

## Testes

```bash
python3 -m pytest -q
```

41 testes: as regras de ofensiva/ranking em `tests/test_stats.py` (funções puras) e o
fluxo da API, incluindo isolamento entre ligas, em `tests/test_api.py`.

## Como funciona

**Liga.** Alguém cria e recebe um código de 6 letras. Quem tem o código entra
escolhendo um apelido — não há senha. O mínimo diário é regra da liga (igual pra
todos); a meta semanal é de cada um.

**Ofensiva.** Um dia conta quando a soma das sessões do dia atinge o mínimo diário.
O dia de hoje fica em aberto: não ter estudado ainda hoje não quebra a ofensiva — o
que quebra é ontem ter ficado em branco.

**Transparência no lugar de anti-trapaça.** Todo mundo vê o feed com as sessões de
todos, e sessões cronometradas no app levam um selo ⏱. Não há validação técnica do
que foi digitado: o controle é social. Registro é limitado a hoje e aos 7 dias
anteriores, para que a ofensiva não seja reconstruída depois do fato.

**Sem senha, e o que isso custa.** Quem tem o código da liga pode entrar com o
apelido de outra pessoa. Foi uma escolha deliberada por menos atrito, adequada a um
grupo pequeno e de confiança. O cookie assinado só evita troca acidental de
identidade e impede apagar sessão alheia. Para plugar senha depois, o ponto é
`app/auth.py` + um hash em `member`.

## Deploy

`Dockerfile` e `fly.toml` prontos para Fly.io. O banco é SQLite num volume, então
roda **uma máquina só** — duas escrevendo no mesmo volume corrompem o arquivo.

```bash
fly launch --no-deploy
```

```bash
fly volumes create gymrat_data --size 1
```

```bash
fly secrets set GYMRAT_SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
```

```bash
fly deploy
```

Sem `GYMRAT_SECRET` o app gera um segredo no volume; definir explicitamente evita que
todo mundo seja deslogado se o volume for recriado.

## Estrutura

| Arquivo | O que tem |
|---|---|
| `app/db.py` | schema e queries (SQLite puro, sem ORM) |
| `app/stats.py` | ofensiva, volume, recordes, ranking — funções puras |
| `app/auth.py` | cookie assinado por HMAC |
| `app/main.py` | rotas da API e páginas |
| `app/web/charts.js` | gráficos em SVG, sem biblioteca |
| `app/web/app.js` | wiring do dashboard e cronômetro |

O cronômetro roda no navegador e sobrevive a fechar a aba (guarda o instante de
início no `localStorage`, não um contador).
