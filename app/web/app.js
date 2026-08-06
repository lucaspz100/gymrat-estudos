/* Wiring do dashboard: busca o estado, renderiza, e trata cronômetro e formulários. */

(() => {
"use strict";

const $ = (id) => document.getElementById(id);
const { renderHeatmap, renderWeeklyBars, renderHBars, renderMultiLine, fmtMin, fmtDay, seriesColor } =
  window.Charts;

let state = null;
let pendingFocus = null;

/* ------------------------------------------------------------------ api --- */

async function api(path, method = "GET", body) {
  const res = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401) {
    location.href = "/";
    throw new Error("sessão expirada");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "algo deu errado");
  return data;
}

function say(el, text, kind) {
  el.textContent = text;
  el.className = "msg" + (kind ? " " + kind : "");
  if (text) setTimeout(() => { if (el.textContent === text) say(el, ""); }, 4000);
}

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/* -------------------------------------------------------------- render --- */

function render(data) {
  state = data;
  const { my, me, league, ranking } = data;

  $("league-name").textContent = league.name;
  $("me-name").textContent = me.name;
  $("daily-min").textContent = league.daily_min_min;
  $("code-chip").textContent = league.code;

  // ---- tiles de hoje
  $("t-streak").textContent = my.streak;
  $("t-streak-foot").textContent =
    my.streak === 0
      ? "estude hoje pra começar"
      : my.logged_today >= league.daily_min_min
      ? plural(my.streak, "dia seguido", "dias seguidos")
      : `mantenha: faltam ${league.daily_min_min - my.logged_today} min hoje`;
  $("t-streak-foot").className =
    "foot" + (my.logged_today >= league.daily_min_min ? " good" : "");

  $("t-today").textContent = fmtMin(my.logged_today);
  $("t-today-foot").textContent =
    my.logged_today >= league.daily_min_min ? "mínimo batido ✓" : `mínimo: ${league.daily_min_min} min`;
  $("t-today-foot").className = "foot" + (my.logged_today >= league.daily_min_min ? " good" : "");

  $("t-week").textContent = fmtMin(my.week_minutes);
  $("t-week-foot").textContent = `${my.goal_pct}% da meta (${fmtMin(my.week_goal_min)})`;
  $("t-week-bar").style.width = `${Math.min(100, my.goal_pct)}%`;

  const mine = ranking.find((r) => r.member_id === me.id);
  $("t-pos").textContent = mine ? `${mine.position}º` : "–";
  $("t-pos-foot").textContent = `de ${plural(ranking.length, "pessoa", "pessoas")}`;

  // ---- recordes
  const r = my.records;
  $("r-streak").textContent = r.best_streak;
  $("r-day").textContent = fmtMin(r.best_day_min);
  $("r-day-foot").textContent = r.best_day ? fmtDay(r.best_day) : "—";
  $("r-week").textContent = fmtMin(r.best_week_min);
  $("r-week-foot").textContent = r.best_week ? `semana de ${fmtDay(r.best_week)}` : "—";
  $("r-total").textContent = fmtMin(r.total_min);
  $("r-total-foot").textContent = plural(r.total_sessions, "sessão", "sessões");

  // ---- matérias no formulário
  const sel = $("f-subject");
  const keep = sel.value;
  sel.innerHTML = "";
  data.subjects.forEach((s) => {
    const opt = document.createElement("option");
    opt.value = s.id;
    opt.textContent = s.name;
    sel.appendChild(opt);
  });
  if (keep && data.subjects.some((s) => String(s.id) === keep)) sel.value = keep;
  if (!data.subjects.length) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "— crie uma matéria primeiro —";
    sel.appendChild(opt);
  }

  // ---- metas nos formulários
  $("f-goal").value = my.week_goal_min;
  $("f-daily").value = league.daily_min_min;

  renderCharts(data);
  renderSubjectTable(my.subjects, r.total_min);
  renderRankingTable(ranking, me.id);
  renderFeed($("feed"), data.feed, true);
  renderFeed($("my-sessions"), data.my_sessions, false);
}

/** Só os gráficos — chamado de novo no resize, já que eles desenham em pixels reais. */
function renderCharts(data) {
  const { my, me, league, ranking } = data;

  renderHeatmap($("heatmap"), my.heatmap, league.daily_min_min);
  renderWeeklyBars($("weekly-chart"), my.weekly, my.week_goal_min);
  renderHBars($("subject-chart"), my.subjects.slice(0, 8), {
    idKey: "subject_id",
    label: "Tempo por matéria",
    subFor: (d) => plural(d.sessions, "sessão", "sessões"),
  });
  renderHBars($("ranking-chart"), ranking, {
    valueKey: "streak",
    idKey: "member_id",
    highlightId: me.id,
    format: (v) => String(v),
    suffix: " d",
    label: "Ofensiva de cada pessoa, em dias",
    subFor: (d) => `${fmtMin(d.week_minutes)} nesta semana · ${d.goal_pct}% da meta`,
  });
  renderMultiLine($("league-chart"), data.league_weekly, $("league-legend"));
}

function renderSubjectTable(subjects, total) {
  const tbody = $("subject-table").querySelector("tbody");
  tbody.innerHTML = "";
  if (!subjects.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="empty">nada registrado ainda</td></tr>`;
    return;
  }
  subjects.forEach((s) => {
    const tr = document.createElement("tr");
    const name = document.createElement("td");
    name.innerHTML = `<i class="swatch" style="background:${seriesColor(s.color_slot)}"></i>`;
    name.appendChild(document.createTextNode(s.name));
    tr.appendChild(name);
    [plural(s.sessions, "sessão", "sessões"), fmtMin(s.minutes),
     total ? `${Math.round((100 * s.minutes) / total)}%` : "—"].forEach((v) => {
      const td = document.createElement("td");
      td.className = "num";
      td.textContent = v;
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
}

function renderRankingTable(rows, meId) {
  const tbody = $("ranking-table").querySelector("tbody");
  tbody.innerHTML = "";
  rows.forEach((row) => {
    const tr = document.createElement("tr");
    if (row.member_id === meId) tr.className = "is-me";

    const pos = document.createElement("td");
    pos.innerHTML = `<span class="pos">${row.position}º</span>`;
    tr.appendChild(pos);

    const who = document.createElement("td");
    who.innerHTML = `<i class="swatch" style="background:${seriesColor(row.color_slot)}"></i>`;
    who.appendChild(document.createTextNode(row.name));
    if (row.active_today) {
      const b = document.createElement("span");
      b.className = "badge";
      b.textContent = "hoje ✓";
      b.style.marginLeft = "8px";
      who.appendChild(b);
    }
    tr.appendChild(who);

    [`${row.streak} d`, fmtMin(row.week_minutes), `${row.days_this_week}/7`, `${row.goal_pct}%`]
      .forEach((v) => {
        const td = document.createElement("td");
        td.className = "num";
        td.textContent = v;
        tr.appendChild(td);
      });

    tbody.appendChild(tr);
  });
}

function renderFeed(el, sessions, showWho) {
  el.innerHTML = "";
  if (!sessions.length) {
    el.innerHTML = `<li class="empty">nenhuma sessão ainda</li>`;
    return;
  }

  sessions.forEach((s) => {
    const li = document.createElement("li");

    const dot = document.createElement("i");
    dot.className = "swatch";
    dot.style.background = seriesColor(showWho ? s.member_slot : s.subject_slot);
    li.appendChild(dot);

    if (showWho) {
      const who = document.createElement("span");
      who.className = "who";
      who.textContent = s.member_name;
      li.appendChild(who);
    }

    const what = document.createElement("span");
    what.className = "what";
    what.textContent = s.notes ? `${s.subject_name} — ${s.notes}` : s.subject_name;
    li.appendChild(what);

    if (s.source === "timer") {
      const b = document.createElement("span");
      b.className = "badge";
      b.textContent = "⏱";
      b.title = "sessão cronometrada no app";
      li.appendChild(b);
    }

    const mins = document.createElement("span");
    mins.className = "mins";
    mins.textContent = fmtMin(s.minutes);
    li.appendChild(mins);

    const when = document.createElement("span");
    when.className = "when";
    when.textContent = fmtDay(s.day);
    li.appendChild(when);

    if (!showWho) {
      const del = document.createElement("button");
      del.className = "link";
      del.textContent = "apagar";
      del.addEventListener("click", async () => {
        if (!confirm(`Apagar ${fmtMin(s.minutes)} de ${s.subject_name} em ${fmtDay(s.day)}?`)) return;
        await api(`/api/sessions/${s.id}`, "DELETE");
        refresh();
      });
      li.appendChild(del);
    }

    el.appendChild(li);
  });
}

/* --------------------------------------------------------------- timer --- */

const TIMER_KEY = "gymrat.timer";

function loadTimer() {
  try {
    return JSON.parse(localStorage.getItem(TIMER_KEY)) || { elapsed: 0, startedAt: null };
  } catch {
    return { elapsed: 0, startedAt: null };
  }
}

function saveTimer(t) {
  localStorage.setItem(TIMER_KEY, JSON.stringify(t));
}

function timerSeconds(t) {
  return t.elapsed + (t.startedAt ? Math.floor((Date.now() - t.startedAt) / 1000) : 0);
}

function paintTimer() {
  const t = loadTimer();
  const s = timerSeconds(t);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  $("clock").textContent = h
    ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`
    : `${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
  $("clock").classList.toggle("running", Boolean(t.startedAt));
  $("timer-toggle").textContent = t.startedAt ? "Pausar" : s > 0 ? "Continuar" : "Iniciar";
}

$("timer-toggle").addEventListener("click", () => {
  const t = loadTimer();
  if (t.startedAt) {
    saveTimer({ elapsed: timerSeconds(t), startedAt: null });
  } else {
    saveTimer({ elapsed: t.elapsed, startedAt: Date.now() });
  }
  paintTimer();
  syncMinutesFromTimer();
});

$("timer-reset").addEventListener("click", () => {
  saveTimer({ elapsed: 0, startedAt: null });
  paintTimer();
});

function syncMinutesFromTimer() {
  const mins = Math.round(timerSeconds(loadTimer()) / 60);
  if (mins > 0) $("f-minutes").value = mins;
}

setInterval(() => {
  paintTimer();
  const t = loadTimer();
  if (t.startedAt) syncMinutesFromTimer();
}, 1000);

/* ------------------------------------------------------------ formulários --- */

$("focus-row").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-focus]");
  if (!btn) return;
  const value = Number(btn.dataset.focus);
  pendingFocus = pendingFocus === value ? null : value;
  $("focus-row").querySelectorAll("[data-focus]").forEach((b) => {
    b.setAttribute("aria-pressed", String(Number(b.dataset.focus) === pendingFocus));
  });
});

$("log-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const subjectId = Number($("f-subject").value);
  if (!subjectId) {
    say($("log-msg"), "crie uma matéria antes de registrar", "err");
    return;
  }

  const timerRunning = Boolean(loadTimer().startedAt) || timerSeconds(loadTimer()) > 0;
  try {
    await api("/api/sessions", "POST", {
      subject_id: subjectId,
      minutes: Number($("f-minutes").value),
      day: $("f-day").value,
      focus: pendingFocus,
      notes: $("f-notes").value.trim() || null,
      source: timerRunning ? "timer" : "manual",
    });
    saveTimer({ elapsed: 0, startedAt: null });
    paintTimer();
    $("f-minutes").value = "";
    $("f-notes").value = "";
    pendingFocus = null;
    $("focus-row").querySelectorAll("[data-focus]").forEach((b) =>
      b.setAttribute("aria-pressed", "false")
    );
    say($("log-msg"), "registrado ✓", "ok");
    refresh();
  } catch (err) {
    say($("log-msg"), err.message, "err");
  }
});

$("new-subject").addEventListener("click", async () => {
  const name = prompt("Nome da matéria:");
  if (!name || !name.trim()) return;
  try {
    const subject = await api("/api/subjects", "POST", { name: name.trim() });
    await refresh();
    $("f-subject").value = subject.id;
  } catch (err) {
    say($("log-msg"), err.message, "err");
  }
});

$("goal-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/me", "PATCH", { weekly_goal_min: Number($("f-goal").value) });
    say($("goal-msg"), "meta salva ✓", "ok");
    refresh();
  } catch (err) {
    say($("goal-msg"), err.message, "err");
  }
});

$("league-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/league", "PATCH", { daily_min_min: Number($("f-daily").value) });
    say($("league-msg"), "regra salva — vale pra liga toda ✓", "ok");
    refresh();
  } catch (err) {
    say($("league-msg"), err.message, "err");
  }
});

$("logout").addEventListener("click", async () => {
  await api("/api/logout", "POST");
  location.href = "/";
});

$("code-chip").addEventListener("click", async () => {
  const link = `${location.origin}/?code=${state.league.code}`;
  try {
    await navigator.clipboard.writeText(link);
    $("code-chip").textContent = "copiado!";
    setTimeout(() => ($("code-chip").textContent = state.league.code), 1400);
  } catch {
    prompt("Copie o convite:", link);
  }
});

/* ----------------------------------------------------------------- tabs --- */

document.querySelectorAll("[data-tab]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("[data-tab]").forEach((b) => {
      const on = b === btn;
      b.setAttribute("aria-pressed", String(on));
      $(`tab-${b.dataset.tab}`).classList.toggle("hidden", !on);
    });
    // uma aba oculta mede 0 de largura, então o gráfico só sai certo ao aparecer
    if (state) renderCharts(state);
  });
});

let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => state && renderCharts(state), 150);
});

/* ----------------------------------------------------------------- init --- */

function initDayField() {
  const today = new Date();
  const iso = (d) => d.toISOString().slice(0, 10);
  const local = new Date(today.getTime() - today.getTimezoneOffset() * 60000);
  const week = new Date(local.getTime() - 7 * 86400000);
  $("f-day").value = iso(local);
  $("f-day").max = iso(local);
  $("f-day").min = iso(week);
}

async function refresh() {
  const data = await api("/api/dashboard");
  render(data);
}

initDayField();
paintTimer();
syncMinutesFromTimer();
refresh().catch((err) => {
  console.error("falha ao carregar o dashboard:", err);
});

})();
