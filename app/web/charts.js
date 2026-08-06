/* Gráficos em SVG puro — sem dependências.
 *
 * Regras seguidas aqui:
 *  - cor categórica segue a entidade (slot fixo do membro/matéria), nunca o rank;
 *  - um eixo só, nunca dois;
 *  - marcas finas, grade em hairline, sem rótulo em todo ponto;
 *  - todo gráfico tem gêmeo em tabela (montado no app.js), então a cor nunca é
 *    o único canal de informação.
 */

(() => {
"use strict";

const NS = "http://www.w3.org/2000/svg";

const svgEl = (name, attrs = {}, parent = null) => {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) {
    if (v !== null && v !== undefined) node.setAttribute(k, v);
  }
  if (parent) parent.appendChild(node);
  return node;
};

const seriesColor = (slot) => `var(--series-${((slot - 1) % 8) + 1})`;

const fmtMin = (m) => {
  if (!m) return "0min";
  const h = Math.floor(m / 60);
  const r = m % 60;
  if (!h) return `${r}min`;
  return r ? `${h}h${String(r).padStart(2, "0")}` : `${h}h`;
};

const fmtDay = (iso) => {
  const [y, m, d] = iso.split("-");
  return `${d}/${m}`;
};

/* ------------------------------------------------------------- tooltip --- */

const tip = {
  node: null,
  show(evt, title, sub) {
    if (!this.node) this.node = document.getElementById("tooltip");
    this.node.innerHTML =
      `<div class="t-title"></div>` + (sub ? `<div class="t-sub"></div>` : "");
    this.node.querySelector(".t-title").textContent = title;
    if (sub) this.node.querySelector(".t-sub").textContent = sub;
    this.node.classList.add("on");
    this.move(evt);
  },
  move(evt) {
    if (!this.node) return;
    const pad = 14;
    const r = this.node.getBoundingClientRect();
    let x = evt.clientX + pad;
    let y = evt.clientY - r.height - pad;
    if (x + r.width > window.innerWidth - 8) x = evt.clientX - r.width - pad;
    if (y < 8) y = evt.clientY + pad;
    this.node.style.left = `${x}px`;
    this.node.style.top = `${y}px`;
  },
  hide() {
    if (this.node) this.node.classList.remove("on");
  },
};

/** Alvo de hover maior que a marca — nada de acertar 8px no centro. */
function attachTip(node, title, sub) {
  node.style.cursor = "default";
  node.addEventListener("pointerenter", (e) => tip.show(e, title, sub));
  node.addEventListener("pointermove", (e) => tip.move(e));
  node.addEventListener("pointerleave", () => tip.hide());
  node.setAttribute("tabindex", "0");
  node.addEventListener("focus", (e) => {
    const r = node.getBoundingClientRect();
    tip.show({ clientX: r.left + r.width / 2, clientY: r.top }, title, sub);
  });
  node.addEventListener("blur", () => tip.hide());
}

/* ---------------------------------------------------- barra com topo 4px --- */

/** Barra vertical: cantos arredondados só na ponta do valor, ancorada na base. */
function barPathV(x, y, w, h, r = 4) {
  const rr = Math.min(r, w / 2, h);
  return `M${x},${y + h} L${x},${y + rr} Q${x},${y} ${x + rr},${y}
          L${x + w - rr},${y} Q${x + w},${y} ${x + w},${y + rr}
          L${x + w},${y + h} Z`;
}

/** Barra horizontal: arredondada só na ponta direita. */
function barPathH(x, y, w, h, r = 4) {
  const rr = Math.min(r, h / 2, w);
  return `M${x},${y} L${x + w - rr},${y} Q${x + w},${y} ${x + w},${y + rr}
          L${x + w},${y + h - rr} Q${x + w},${y + h} ${x + w - rr},${y + h}
          L${x},${y + h} Z`;
}

/* Passos ancorados em minuto/hora cheios: um tick de 400min viraria "7h" no rótulo,
   que não é o valor da linha. Os passos abaixo sempre fecham redondo. */
const TICK_STEPS = [5, 10, 15, 20, 30, 60, 90, 120, 180, 240, 300, 360, 480, 600, 720, 960, 1200];

function niceTicks(max, count = 4) {
  if (max <= 0) return [0];
  const raw = max / count;
  const step = TICK_STEPS.find((s) => s >= raw) || Math.ceil(raw / 600) * 600;
  const ticks = [];
  for (let v = 0; v <= max + step * 0.001; v += step) ticks.push(v);
  return ticks;
}

function fmtTick(t) {
  if (t === 0) return "0";
  if (t % 60 === 0) return `${t / 60}h`;
  if (t < 60) return String(t);
  return `${Math.floor(t / 60)}h${String(t % 60).padStart(2, "0")}`;
}

/* Os gráficos desenham na largura real do container, 1px de SVG = 1px de tela.
   Com viewBox fixo o mesmo desenho encolheria no celular e o texto de 10px viraria
   4px — ilegível justamente no aparelho onde o app mais vai ser usado. */
function measure(container, fallback = 720) {
  return Math.max(300, Math.round(container.getBoundingClientRect().width) || fallback);
}

/* ------------------------------------------------------------- heatmap --- */

const MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const WEEKDAYS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"];

function renderHeatmap(container, cells, dailyMin) {
  container.innerHTML = "";
  const CELL = 12, GAP = 2, STEP = CELL + GAP;
  const GUTTER = 30, TOP = 16;
  const weeks = Math.ceil(cells.length / 7);

  const svg = svgEl("svg", {
    class: "chart",
    width: GUTTER + weeks * STEP + 4,
    height: TOP + 7 * STEP + 4,
    role: "img",
    "aria-label": "Mapa de consistência: minutos estudados por dia",
  }, container);

  // rótulos de dia (só seg/qua/sex, senão colide)
  [0, 2, 4].forEach((i) => {
    svgEl("text", {
      x: GUTTER - 6, y: TOP + i * STEP + CELL - 2, "text-anchor": "end",
      "font-size": 9, fill: "var(--text-muted)",
    }, svg).textContent = WEEKDAYS[i];
  });

  let lastMonth = -1;
  cells.forEach((cell, i) => {
    const week = Math.floor(i / 7);
    const row = i % 7;
    const x = GUTTER + week * STEP;
    const y = TOP + row * STEP;
    const date = new Date(cell.day + "T00:00:00");

    if (row === 0 && date.getMonth() !== lastMonth) {
      lastMonth = date.getMonth();
      svgEl("text", {
        x, y: TOP - 5, "font-size": 9, fill: "var(--text-muted)",
      }, svg).textContent = MONTHS[lastMonth];
    }

    if (cell.future) return;

    const m = cell.minutes;
    let fill = "var(--seq-0)";
    if (m > 0) {
      if (m < dailyMin) fill = "var(--seq-1)";
      else if (m < dailyMin * 2) fill = "var(--seq-2)";
      else if (m < dailyMin * 3) fill = "var(--seq-3)";
      else if (m < dailyMin * 5) fill = "var(--seq-4)";
      else fill = "var(--seq-5)";
    }

    const rect = svgEl("rect", {
      x, y, width: CELL, height: CELL, rx: 2.5, fill,
    }, svg);
    attachTip(
      rect,
      m ? `${fmtMin(m)} em ${fmtDay(cell.day)}` : `nada em ${fmtDay(cell.day)}`,
      m >= dailyMin ? "contou pra ofensiva" : m > 0 ? "abaixo do mínimo diário" : null
    );
  });
}

/* ------------------------------------------- barras verticais (semanas) --- */

function renderWeeklyBars(container, points, goal) {
  container.innerHTML = "";
  const W = measure(container), H = W < 480 ? 200 : 240;
  const narrow = W < 480;
  const M = { top: 16, right: narrow ? 8 : 14, bottom: 30, left: 44 };
  const plotW = W - M.left - M.right;
  const plotH = H - M.top - M.bottom;

  const max = Math.max(goal || 0, ...points.map((p) => p.minutes), 1);
  const ticks = niceTicks(max);
  const top = Math.max(...ticks, max);
  const yOf = (v) => M.top + plotH - (v / top) * plotH;

  const svg = svgEl("svg", {
    class: "chart", width: W, height: H, viewBox: `0 0 ${W} ${H}`,
    role: "img", "aria-label": "Minutos estudados por semana",
  }, container);

  ticks.forEach((t) => {
    svgEl("line", {
      x1: M.left, x2: W - M.right, y1: yOf(t), y2: yOf(t),
      stroke: t === 0 ? "var(--axis)" : "var(--grid)", "stroke-width": 1,
    }, svg);
    svgEl("text", {
      x: M.left - 8, y: yOf(t) + 3.5, "text-anchor": "end",
      "font-size": 10, fill: "var(--text-muted)", "font-variant-numeric": "tabular-nums",
    }, svg).textContent = fmtTick(t);
  });

  const slot = plotW / points.length;
  const barW = Math.min(34, slot - 2); // 2px de respiro entre barras vizinhas

  points.forEach((p, i) => {
    const x = M.left + i * slot + (slot - barW) / 2;
    const h = (p.minutes / top) * plotH;
    const isLast = i === points.length - 1;

    if (p.minutes > 0) {
      svgEl("path", {
        d: barPathV(x, yOf(p.minutes), barW, h),
        fill: "var(--series-1)",
        "fill-opacity": isLast ? 1 : 0.82,
      }, svg);
    }

    const hit = svgEl("rect", {
      x: M.left + i * slot, y: M.top, width: slot, height: plotH, fill: "transparent",
    }, svg);
    attachTip(hit, fmtMin(p.minutes), `semana de ${fmtDay(p.week_start)}`);

    // rótulos de data a cada N barras: no celular cabem menos sem colidir
    const stride = Math.max(1, Math.ceil(34 / slot));
    if (i % stride === 0 || isLast) {
      svgEl("text", {
        x: x + barW / 2, y: H - 10, "text-anchor": "middle",
        "font-size": 10, fill: "var(--text-muted)",
      }, svg).textContent = fmtDay(p.week_start);
    }
  });

  // rótulo direto só na semana corrente — não em todo ponto
  const last = points[points.length - 1];
  if (last && last.minutes > 0) {
    const x = M.left + (points.length - 1) * slot + slot / 2;
    svgEl("text", {
      x, y: yOf(last.minutes) - 7, "text-anchor": "middle",
      "font-size": 11, "font-weight": 640, fill: "var(--text-primary)",
    }, svg).textContent = fmtMin(last.minutes);
  }

  if (goal > 0 && goal <= top) {
    svgEl("line", {
      x1: M.left, x2: W - M.right, y1: yOf(goal), y2: yOf(goal),
      stroke: "var(--text-secondary)", "stroke-width": 1.5, "stroke-dasharray": "5 4",
    }, svg);
    svgEl("text", {
      x: W - M.right, y: yOf(goal) - 6, "text-anchor": "end",
      "font-size": 10, fill: "var(--text-secondary)",
    }, svg).textContent = `meta ${fmtMin(goal)}`;
  }
}

/* ---------------------------------------------- barras horizontais (id) --- */

function renderHBars(container, items, opts = {}) {
  container.innerHTML = "";
  const { labelKey = "name", valueKey = "minutes", format = fmtMin, highlightId = null,
          idKey = "member_id", suffix = "" } = opts;

  if (!items.length) {
    container.innerHTML = `<p class="empty">nada registrado ainda</p>`;
    return;
  }

  const ROW = 30;
  const W = measure(container);
  // o rótulo da esquerda não pode comer o gráfico numa tela estreita
  const labelW = Math.round(Math.min(132, Math.max(72, W * 0.28)));
  const M = { top: 6, right: 70, bottom: 6, left: labelW };
  const H = M.top + items.length * ROW + M.bottom;
  const plotW = W - M.left - M.right;
  const max = Math.max(...items.map((d) => d[valueKey]), 1);
  const maxChars = Math.floor(labelW / 7);

  const svg = svgEl("svg", {
    class: "chart", width: W, height: H, viewBox: `0 0 ${W} ${H}`,
    role: "img", "aria-label": opts.label || "gráfico de barras",
  }, container);

  svgEl("line", {
    x1: M.left, x2: M.left, y1: M.top, y2: H - M.bottom,
    stroke: "var(--axis)", "stroke-width": 1,
  }, svg);

  items.forEach((d, i) => {
    const y = M.top + i * ROW;
    const barH = ROW - 10; // deixa 10px de respiro entre barras
    const w = Math.max((d[valueKey] / max) * plotW, d[valueKey] > 0 ? 3 : 0);
    const isMe = highlightId !== null && d[idKey] === highlightId;

    svgEl("text", {
      x: M.left - 10, y: y + barH / 2 + 4, "text-anchor": "end", "font-size": 12,
      fill: isMe ? "var(--text-primary)" : "var(--text-secondary)",
      "font-weight": isMe ? 660 : 450,
    }, svg).textContent =
      d[labelKey].length > maxChars ? d[labelKey].slice(0, maxChars - 1) + "…" : d[labelKey];

    if (w > 0) {
      svgEl("path", {
        d: barPathH(M.left, y, w, barH),
        fill: seriesColor(d.color_slot),
      }, svg);
    }

    // valor sempre fora da barra: nunca corta rótulo dentro de barra curta
    svgEl("text", {
      x: M.left + w + 8, y: y + barH / 2 + 4, "font-size": 12,
      fill: "var(--text-primary)", "font-variant-numeric": "tabular-nums",
      "font-weight": isMe ? 640 : 500,
    }, svg).textContent = format(d[valueKey]) + suffix;

    const hit = svgEl("rect", {
      x: M.left, y, width: plotW + M.right, height: ROW, fill: "transparent",
    }, svg);
    attachTip(hit, `${d[labelKey]} — ${format(d[valueKey])}${suffix}`, opts.subFor ? opts.subFor(d) : null);
  });
}

/* ----------------------------------------------- linhas (volume da liga) --- */

function renderMultiLine(container, series, legendEl) {
  container.innerHTML = "";
  if (legendEl) legendEl.innerHTML = "";

  const active = series.filter((s) => s.points.some((p) => p.minutes > 0));
  if (!active.length) {
    container.innerHTML = `<p class="empty">ninguém registrou nada ainda</p>`;
    return;
  }

  const W = measure(container), H = W < 480 ? 220 : 260;
  const narrow = W < 480;
  // sem espaço pra rótulo na ponta em tela estreita: a legenda abaixo assume
  const labelled = !narrow && active.length <= 4;
  const M = { top: 16, right: labelled ? 78 : 12, bottom: 30, left: 44 };
  const plotW = W - M.left - M.right;
  const plotH = H - M.top - M.bottom;
  const n = active[0].points.length;

  const max = Math.max(...active.flatMap((s) => s.points.map((p) => p.minutes)), 1);
  const ticks = niceTicks(max);
  const top = Math.max(...ticks, max);
  const xOf = (i) => M.left + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW);
  const yOf = (v) => M.top + plotH - (v / top) * plotH;

  const svg = svgEl("svg", {
    class: "chart", width: W, height: H, viewBox: `0 0 ${W} ${H}`,
    role: "img", "aria-label": "Minutos por semana de cada pessoa da liga",
  }, container);

  ticks.forEach((t) => {
    svgEl("line", {
      x1: M.left, x2: W - M.right, y1: yOf(t), y2: yOf(t),
      stroke: t === 0 ? "var(--axis)" : "var(--grid)", "stroke-width": 1,
    }, svg);
    svgEl("text", {
      x: M.left - 8, y: yOf(t) + 3.5, "text-anchor": "end", "font-size": 10,
      fill: "var(--text-muted)", "font-variant-numeric": "tabular-nums",
    }, svg).textContent = fmtTick(t);
  });

  const xStride = Math.max(1, Math.ceil(40 / (plotW / Math.max(n - 1, 1))));
  active[0].points.forEach((p, i) => {
    if (i % xStride !== 0 && i !== n - 1) return;
    svgEl("text", {
      x: xOf(i), y: H - 10, "text-anchor": "middle", "font-size": 10,
      fill: "var(--text-muted)",
    }, svg).textContent = fmtDay(p.week_start);
  });

  const crosshair = svgEl("line", {
    y1: M.top, y2: M.top + plotH, stroke: "var(--axis)", "stroke-width": 1,
    opacity: 0,
  }, svg);

  active.forEach((s) => {
    const color = seriesColor(s.color_slot);
    const d = s.points.map((p, i) => `${i ? "L" : "M"}${xOf(i)},${yOf(p.minutes)}`).join(" ");
    svgEl("path", {
      d, fill: "none", stroke: color, "stroke-width": 2,
      "stroke-linejoin": "round", "stroke-linecap": "round",
    }, svg);

    // marcador só na ponta, com anel de 2px na cor da superfície
    const lastIdx = s.points.length - 1;
    svgEl("circle", {
      cx: xOf(lastIdx), cy: yOf(s.points[lastIdx].minutes), r: 4.5,
      fill: color, stroke: "var(--surface-1)", "stroke-width": 2,
    }, svg);
  });

  // rótulo direto na ponta quando são poucas séries e há espaço
  if (labelled) {
    const placed = [];
    active
      .slice()
      .sort((a, b) => b.points[n - 1].minutes - a.points[n - 1].minutes)
      .forEach((s) => {
        let y = yOf(s.points[n - 1].minutes) + 4;
        while (placed.some((p) => Math.abs(p - y) < 13)) y += 13;
        placed.push(y);
        svgEl("text", {
          x: W - M.right + 10, y, "font-size": 11, "font-weight": 600,
          fill: "var(--text-primary)",
        }, svg).textContent = s.name.length > 9 ? s.name.slice(0, 8) + "…" : s.name;
      });
  }

  // faixas de hover por semana
  active[0].points.forEach((p, i) => {
    const bandW = plotW / Math.max(n - 1, 1);
    const hit = svgEl("rect", {
      x: xOf(i) - bandW / 2, y: M.top, width: bandW, height: plotH, fill: "transparent",
    }, svg);
    const lines = active
      .map((s) => `${s.name}: ${fmtMin(s.points[i].minutes)}`)
      .join(" · ");
    hit.addEventListener("pointerenter", (e) => {
      crosshair.setAttribute("x1", xOf(i));
      crosshair.setAttribute("x2", xOf(i));
      crosshair.setAttribute("opacity", 1);
      tip.show(e, `semana de ${fmtDay(p.week_start)}`, lines);
    });
    hit.addEventListener("pointermove", (e) => tip.move(e));
    hit.addEventListener("pointerleave", () => {
      crosshair.setAttribute("opacity", 0);
      tip.hide();
    });
  });

  // legenda sempre presente com 2+ séries — identidade nunca é só cor
  if (legendEl) {
    active.forEach((s) => {
      const span = document.createElement("span");
      span.innerHTML = `<i class="swatch" style="background:${seriesColor(s.color_slot)}"></i>`;
      span.appendChild(document.createTextNode(s.name));
      legendEl.appendChild(span);
    });
  }
}

// Único símbolo global: dois scripts clássicos compartilham o mesmo escopo léxico,
// então declarar `const fmtMin` nos dois arquivos quebraria o parse de ambos.
window.Charts = { renderHeatmap, renderWeeklyBars, renderHBars, renderMultiLine, fmtMin, fmtDay, seriesColor };

})();
