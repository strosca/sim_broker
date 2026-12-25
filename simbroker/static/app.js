"use strict";
// ---------------------------------------------------------------- Helfer
const $ = (s) => document.querySelector(s);
const main = $("#main");
function h(tag, props, ...kids) {
  const [name, ...cls] = tag.split(".");
  const el = document.createElement(name || "div");
  if (cls.length) el.className = cls.join(" ");
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className += " " + v;
    else if (k in el && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat(9).filter((x) => x != null && x !== false));
  return el;
}
function s(tag, attrs, ...kids) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
  el.append(...kids);
  return el;
}
const nf = (d) => new Intl.NumberFormat("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d });
const N0 = nf(0), N1 = nf(1), N2 = nf(2), QTY = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 4 });
const eur = (x, d) => (x == null ? "–" : (d === 0 || (d == null && Math.abs(x) >= 10000) ? N0 : N2).format(x) + " €");
const pct = (x) => (x == null ? "–" : (x > 0 ? "+" : x < 0 ? "−" : "") + (Math.abs(x) >= 10 ? N0 : N1).format(Math.abs(x * 100)) + " %");
const sgn = (x, f = eur) => (x == null ? "–" : (x > 0 ? "+" : "") + f(x).replace("-", "−"));
const tone = (x) => (x > 0.00005 ? "up" : x < -0.00005 ? "down" : "dim");
const kilo = (b) => (b >= 1000 ? QTY.format(b / 1000) + "k €" : b + " €");
const TZ = "Europe/Berlin";
const when = (t, long) => new Date(t * 1000).toLocaleString("de-DE", long ? { timeZone: TZ, day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit" } : { timeZone: TZ, day: "2-digit", month: "2-digit", year: "2-digit" });
const BUDGETS = [1000, 2000, 3000, 5000, 7500, 10000, 15000, 20000, 30000, 50000];
const state = {
  budget: BUDGETS.includes(+localStorage.budget) ? +localStorage.budget : 10000,
  lev: localStorage.hebel === "1", home: localStorage.home, period: "live", metric: "ret", cat: "", cmp: "1", find: "", win: null, busy: false,
};
/** Das ruhige Handy-Design: nur auf schmalen Bildschirmen und in den Einstellungen abschaltbar */
const narrow = matchMedia("(max-width:820px)");
const calm = () => narrow.matches && document.documentElement.dataset.design === "neu";
const save = (k, v) => { state[k] = v; localStorage[k] = v === true ? "1" : v === false ? "0" : v; };

async function api(path, body) {
  const r = await fetch("/api/" + path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const d = await r.json();
  if (!r.ok) throw Object.assign(new Error(d.error || "Fehler"), { status: r.status });
  return d;
}
let toastTimer;
function toast(t) {
  const el = $("#toast");
  el.textContent = t;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 4200);
}
const act = (fn) => async (e) => {
  const b = e.currentTarget;
  b.disabled = true;
  try { await fn(e); } catch (x) { toast(x.message); } finally { b.disabled = false; }
};

// ---------------------------------------------------------------- Bausteine
const ICONS = {
  home: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  charts: "M4 20V11M10 20V4M16 20v-7M22 20H2", market: "M3 17l6-6 4 4 8-9M15 6h6v6",
  heart: "M12 20.5S3.5 15.4 3.5 9.2A4.7 4.7 0 0 1 12 6.4a4.7 4.7 0 0 1 8.5 2.8c0 6.2-8.5 11.3-8.5 11.3z",
  bell: "M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15zM10 21h4",
  gear: "M4 7h10M18 7h2M4 17h2M10 17h10M16 7m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M8 17m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0",
};
const icon = (n) => s("svg", { viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 1.9, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" }, s("path", { d: ICONS[n] }));
const NAV = [["", "home", "Übersicht"], ["charts", "charts", "Charts"], ["markt", "market", "Märkte"], ["settings", "gear", "Einstellungen"]];

function chips(items, value, pick, flat) {
  const box = h("div.chips" + (flat ? ".flat" : ""), { role: "group" }, items.map(([v, t]) =>
    h("button", { type: "button", class: v === value ? "on" : "", "aria-pressed": String(v === value), onclick: () => pick(v) }, t)));
  requestAnimationFrame(() => { const on = box.querySelector(".on"); if (on) box.scrollLeft = on.offsetLeft - box.offsetLeft - box.clientWidth / 2 + on.clientWidth / 2; });
  return box;
}
const budgetChips = () => chips(BUDGETS.map((b) => [b, kilo(b)]), state.budget, (b) => { save("budget", b); draw(); });
const toggle = (text, on, fn) => h("label.switch", null, h("input", { type: "checkbox", role: "switch", checked: on, onchange: (e) => fn(e.target.checked) }), text);
const setLev = (v) => { state.lev = v; localStorage.hebel = v ? "1" : "0"; };
const levToggle = () => toggle("Hebel", state.lev, (v) => { setLev(v); draw(); });
const tag = (x) => x.lev > 1 && h("span.tag", { title: "Hebel" }, x.lev + "×");

function move(x) {
  if (x.prev == null) return h("span.move.dim", null, "Neu");
  const d = x.prev - x.rank;
  if (!d) return h("span.move.dim", { title: "Unverändert" }, "=");
  return h("span.move." + (d > 0 ? "up" : "down"), { "aria-label": `${Math.abs(d)} Plätze ${d > 0 ? "gestiegen" : "gefallen"}` },
    s("svg", { viewBox: "0 0 10 10", fill: "currentColor" }, s("path", { d: d > 0 ? "M5 1l4.5 8h-9z" : "M5 9L.5 1h9z" })), String(Math.abs(d)));
}
function spark(vals, w = 84, ht = 28) {
  const lo = Math.min(...vals), hi = Math.max(...vals), k = hi - lo || 1;
  const d = vals.map((v, i) => (i ? "L" : "M") + (1 + i / (vals.length - 1) * (w - 2)).toFixed(1) + " " + (ht - 2 - (v - lo) / k * (ht - 4)).toFixed(1)).join("");
  return s("svg", { class: "spark", width: w, height: ht, "aria-hidden": "true" },
    s("path", { d, fill: "none", stroke: `var(--${vals.at(-1) >= vals[0] ? "up" : "down"})`, "stroke-width": 1.6, "stroke-linejoin": "round" }));
}
const botLink = (vid) => "#/bot/" + encodeURIComponent(vid);
const CLASS = ["", "sehr niedrig", "niedrig", "eher niedrig", "mittel", "erhöht", "hoch", "sehr hoch"];
const riskText = (x) => x.risk > 0 && `Risiko ${x.risk}/7`;
const starText = (x) => x.stars > 0 && "★".repeat(x.stars);
/** Maßstab neben der Rendite: der MSCI World und was 90 von 100 Zufallsdepots aus denselben Werten gebracht hätten */
const chance = (x) => x.luck && `Zufall ${pct(x.luck[0])} bis ${pct(x.luck[1])}`;
const yardstick = (x) => [x.bench != null && `MSCI World ${pct(x.bench)}`, chance(x)].filter(Boolean).join(" · ");
function rankRow(x) {
  if (calm()) return h("a.rank", { href: botLink(x.vid) }, h("span.pos", null, String(x.rank), move(x)),
    h("span", { style: "min-width:0" }, h("span.name-row", null, h("span.name.cut", null, x.name), tag(x), x.paused && h("span.tag", null, "Pause")),
      h("span.small.dim.cut", { style: "display:block" }, [x.cat, riskText(x)].filter(Boolean).join(" · ")), yardstick(x).split(" · ").map((t) => h("span.small.dim", { style: "display:block" }, t))),
    h("span.num.ret." + tone(x.ret), null, x.byRisk ? N2.format(x.score) : pct(x.ret)));
  const best = x.best === 1 ? "war schon Platz 1" : "Bestplatz " + x.best;
  return h("a.rank", { href: botLink(x.vid) },
    h("span.pos", null, String(x.rank)), move(x),
    h("span", { style: "min-width:0" }, h("span.name-row", null, h("span.name", null, x.name), tag(x), x.paused && h("span.tag", null, "Pause")),
      h("span.small.dim.cut", { style: "display:block" }, [x.cat, riskText(x), starText(x), !x.part && best, !x.part && x.days10 > 0 && `${x.days10} Tage in den Top 10`].filter(Boolean).join(" · ")), h("span.small.dim.cut", { style: "display:block" }, yardstick(x))),
    spark(x.spark),
    h("span.num.ret." + tone(x.ret), null, state.metric === "sharpe" && x.byRisk ? h("span", null, N2.format(x.score), h("span.small.dim", { style: "display:block;font-weight:500" }, pct(x.ret))) : pct(x.ret)),
    h("span.num.eq", null, eur(x.equity, 0)));
}
/** Aufklappbarer Abschnitt. Merkt sich über das Neuzeichnen hinweg, ob er offen ist. */
const opened = {};
function fold(title, body, open = false, key = title) {
  return h("details.fold", { open: opened[key] ?? open, ontoggle: (e) => (opened[key] = e.currentTarget.open) }, h("summary", null, title), body);
}
/** Macht aus einem Abschnitt mit Überschrift eine aufklappbare Karte */
function foldCard(el, open, key) {
  if (!el) return el;
  const head = el.firstElementChild, box = fold(head, null, open, key || head.textContent);
  box.classList.add("card");
  if (el.id) box.id = el.id;
  box.append(h("div.fold-body", null, [...el.childNodes]));
  return box;
}
const hue = (t) => [...t].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7);
const valLink = (sym) => "#/wert/" + encodeURIComponent(sym);
/** Logo des Werts. Bis es da ist, oder wenn es keins gibt, stehen dort die Anfangsbuchstaben. */
const badge = (x) => h("span.ava", { style: `--h:${hue(x.name)}`, "aria-hidden": "true" }, x.name.replace(/[^\p{L}\p{N} ]/gu, "").slice(0, 2),
  x.sym && h("img", { src: "/api/logo?v=2&sym=" + encodeURIComponent(x.sym), alt: "", loading: "lazy", decoding: "async", onload: (e) => e.target.parentNode.classList.add("has"), onerror: (e) => e.target.remove() }));
const valName = (x) => h("a.val", { href: valLink(x.sym) }, x.name);
const symLine = (x, right, lead) => h("a.line", { href: valLink(x.sym) }, lead, badge(x), h("div.grow", null, h("div.cut", { style: "font-weight:600" }, x.name), h("div.small.dim.cut", null, x.note || x.sym)), right);
/** Herz zum Merken: Favoriten stehen auf der Übersicht ganz vorn */
function heart(vid, on, name) {
  const b = h("button.heart" + (on ? ".on" : ""), { type: "button", "aria-pressed": String(on), "aria-label": `${name} als Favorit` }, icon("heart"));
  b.onclick = act(async (e) => {
    e.preventDefault();
    on = !on;
    await api("favorite", { vid, on });
    b.classList.toggle("on", on);
    for (const v of views.values()) if (v !== view) v.version = null; // die Übersicht zeigt Favoriten und muss neu laden
    b.setAttribute("aria-pressed", String(on));
    toast(on ? "Steht jetzt vorn auf der Übersicht" : "Kein Favorit mehr");
  });
  return b;
}

/**
 * Ruhige Linie für die Anzeige: gleitender Mittelwert über wenige Pixel, dazwischen weiche Bögen.
 * Erster und letzter Punkt bleiben exakt. Alle Zahlen, auch am Fadenkreuz, sind weiter die echten Werte.
 * xy: [[x, y]] in Pixeln, nach x geordnet. Liefert {d, at(x)}.
 */
function soften(xy, blur = 1.8) {
  const n = xy.length, x0 = xy[0][0], x1 = xy[n - 1][0], wide = x1 - x0, m = Math.max(2, Math.round(wide / 3)), dx = wide / m;
  if (n < 3 || wide <= 0) return { d: "M" + xy.map((p) => p.join(" ")).join("L"), at: () => xy[n - 1][1] };
  // Auf ein gleichmäßiges Raster bringen, dabei geht kein Punkt verloren
  const fine = m * 3, raw = [];
  for (let i = 0, j = 0; i <= fine; i++) {
    const x = x0 + wide * i / fine;
    while (j < n - 2 && xy[j + 1][0] < x) j++;
    const [a, b] = [xy[j], xy[j + 1]], f = b[0] > a[0] ? Math.min(1, (x - a[0]) / (b[0] - a[0])) : 1;
    raw.push(a[1] + (b[1] - a[1]) * f);
  }
  const r = Math.min(fine, Math.ceil(blur * 3)), w = Array.from({ length: 2 * r + 1 }, (_, k) => Math.exp(-(((k - r) / blur) ** 2) / 2)), sum = w.reduce((a, b) => a + b);
  const val = (i) => (i < 0 ? 2 * raw[0] - raw[-i] : i > fine ? 2 * raw[fine] - raw[2 * fine - i] : raw[i]); // an den Enden gespiegelt
  const y = Array.from({ length: m + 1 }, (_, i) => w.reduce((a, k, j) => a + k * val(i * 3 + j - r), 0) / sum);
  let d = `M${x0.toFixed(1)} ${y[0].toFixed(1)}`;
  for (let i = 0; i < m; i++) {
    const X = (k) => (x0 + dx * k).toFixed(1), s0 = (y[Math.min(m, i + 1)] - y[Math.max(0, i - 1)]) / 6, s1 = (y[Math.min(m, i + 2)] - y[i]) / 6;
    d += `C${X(i + 1 / 3)} ${(y[i] + s0).toFixed(1)} ${X(i + 2 / 3)} ${(y[i + 1] - s1).toFixed(1)} ${X(i + 1)} ${y[i + 1].toFixed(1)}`;
  }
  return { d, at: (x) => { const f = Math.max(0, Math.min(m, (x - x0) / dx)), i = Math.min(m - 1, Math.floor(f)); return y[i] + (y[i + 1] - y[i]) * (f - i); } };
}

const GRIP = 28; // Breite der Schieberegler, zugleich der Rand des Diagramms im neuen Design
/** Liniendiagramm mit Fadenkreuz. series: [{name, vals, color, area}] */
function lineChart(ts, series, { height = 270, live, base, bare, xs } = {}) {
  const box = h("div.chart" + (bare ? "" : ".full"), { style: `min-height:${height}px`, tabindex: "0", role: "img", "aria-label": series.map((x) => `${x.name}: zuletzt ${eur(x.vals.at(-1))}`).join(", ") });
  const n0 = ts.length, step = Math.max(1, Math.ceil(n0 / 1300));
  const idx = []; for (let i = 0; i < n0; i += step) idx.push(i);
  if (idx.at(-1) !== n0 - 1) idx.push(n0 - 1);
  const T = idx.map((i) => ts[i]), S = series.map((x) => ({ ...x, v: idx.map((i) => x.vals[i]) })), n = T.length, P = xs && idx.map((i) => xs[i] / xs.at(-1));
  const nearest = (f) => { if (!P) return Math.round(f * (n - 1)); let i = P.findIndex((p) => p >= f); if (i < 0) i = n - 1; return i && f - P[i - 1] < P[i] - f ? i - 1 : i; };
  let last = 0;
  const paint = () => {
    const w = box.clientWidth;
    if (!w || w === last) return;
    last = w;
    const top = 14, bot = 24, right = bare ? GRIP / 2 : 54, left = bare ? GRIP / 2 : 2, all = S.flatMap((x) => x.v).filter((v) => v != null);
    let lo = Math.min(...all), hi = Math.max(...all);
    const pad = (hi - lo) * 0.06 || hi * 0.01; lo -= pad; hi += pad;
    const X = (i) => left + (n < 2 ? 0 : P ? P[i] : i / (n - 1)) * (w - left - right), Y = (v) => top + (hi - v) / (hi - lo) * (height - top - bot);
    const svg = s("svg", { width: w, height });
    const raw = (hi - lo) / 4, mag = 10 ** Math.floor(Math.log10(raw)), st = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((k) => k >= raw);
    for (let v = Math.ceil(lo / st) * st; v < hi && !bare; v += st) {
      const y = Math.round(Y(v)) + 0.5;
      svg.append(s("line", { x1: 0, x2: w - right, y1: y, y2: y, stroke: "var(--line)" }), s("text", { x: w - 4, y: y + 4, "text-anchor": "end" }, hi >= 10000 ? QTY.format(+(v / 1000).toFixed(2)) + "k" : N0.format(v)));
    }
    const count = Math.max(2, Math.min(6, Math.floor(w / 130))), spanDays = (T.at(-1) - T[0]) / 86400;
    for (let k = 0, before; k < count; k++) {
      const i = nearest((k + 0.5) / count), label = new Date(T[i] * 1000).toLocaleDateString("de-DE", spanDays > 100 ? { month: "short", year: "2-digit" } : { day: "numeric", month: "short" });
      if (label !== before) svg.append(s("text", { x: X(i), y: height - 5, "text-anchor": "middle" }, label));
      before = label;
    }
    const liveAt = live ? T.findIndex((t) => t > live) : -1;
    if (liveAt > 0 && !(bare && X(liveAt) > w - right - 24)) {
      const x = X(liveAt), flip = x > w - right - 46;
      svg.append(s("line", { x1: x, x2: x, y1: top - 4, y2: height - bot, stroke: "var(--ink2)", "stroke-width": 1.5, "stroke-dasharray": "6 4" }),
        s("text", { x: x + (flip ? -5 : 5), y: top + 5, "text-anchor": flip ? "end" : "start" }, "Live ab hier"));
    }
    for (const x of [...S].reverse()) {
      const from = x.v.findIndex((v) => v != null), xy = x.v.flatMap((v, i) => (v == null ? [] : [[X(i), Y(v)]]));
      if (!xy.length) continue;
      const { d } = x.soft = soften(xy);
      if (x.area) svg.append(s("path", { d: d + `L${X(n - 1)} ${height - bot}L${X(from)} ${height - bot}Z`, fill: x.color, opacity: 0.1 }));
      svg.append(s("path", { d, fill: "none", stroke: x.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
    }
    const end = S[0].v.at(-1);
    svg.append(s("circle", { cx: X(n - 1), cy: Y(end), r: 4.5, fill: S[0].color, stroke: "var(--bg)", "stroke-width": 2 }));
    const cross = s("g", { visibility: "hidden" }, s("line", { y1: top, y2: height - bot, stroke: "var(--ink2)" }), ...S.map((x) => s("circle", { r: 4.5, fill: x.color, stroke: "var(--bg)", "stroke-width": 2 })));
    svg.append(cross);
    box.replaceChildren(svg);
    let cur = n - 1;
    const show = (i) => {
      cur = Math.max(0, Math.min(n - 1, i));
      const x = X(cur), r = box.getBoundingClientRect(), tip = $("#tip");
      cross.setAttribute("visibility", "visible");
      cross.children[0].setAttribute("x1", x); cross.children[0].setAttribute("x2", x);
      S.forEach((q, k) => { const c = cross.children[k + 1]; c.setAttribute("cx", x); c.setAttribute("cy", q.soft?.at(x) ?? Y(lo)); });
      tip.replaceChildren(h("div.dim", null, when(T[cur], true)), ...S.map((q) => h("div", null, h("i", { style: "background:" + q.color }), h("b", null, eur(q.v[cur])), h("span.dim", null, q.name, base ? " " + pct(q.v[cur] / base - 1) : ""))));
      tip.hidden = false;
      const tw = tip.offsetWidth;
      tip.style.left = Math.max(8, Math.min(innerWidth - tw - 8, r.left + x + (x > w / 2 ? -tw - 14 : 14))) + "px";
      tip.style.top = Math.max(8, r.top + 6) + "px";
    };
    const hide = () => { cross.setAttribute("visibility", "hidden"); $("#tip").hidden = true; };
    const at = (e) => show(nearest((e.clientX - box.getBoundingClientRect().left - left) / (w - left - right)));
    box.point = (f) => (f == null ? hide() : show(nearest(f)));
    box.onpointermove = at; box.onpointerdown = at; box.onpointerleave = hide; box.onpointercancel = hide; box.onblur = hide;
    box.onkeydown = (e) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (d) { e.preventDefault(); show(cur + d * Math.max(1, Math.round(n / 80))); } };
  };
  new ResizeObserver(paint).observe(box);
  return box;
}
const legend = (items) => h("div.legend", null, items.map(([c, t]) => h("span", null, h("i", { style: "background:" + c }), t)));

/** Orders, Bestand und Beobachtungsliste eines Bots */
function insight(d, short) {
  const cap = (a) => (short ? a.slice(0, 5) : a), out = [];
  if (d.orders.length) out.push(h("h3", null, "Handelt zur nächsten Kerze"), cap(d.orders).map((o) => symLine(o, h("div.num", null, h("b", null, eur(o.value, 0))), h("span.side." + (o.side === "B" ? "up" : "down"), null, o.side === "B" ? "Kauft" : "Verkauft"))));
  if (short) out.push(h("h3", null, d.held.length ? "Hält gerade" : "Hält gerade nichts, wartet mit Bargeld"), cap(d.held).map((x) => symLine({ ...x, note: `${N0.format(x.weight * 100)} % des Portfolios` }, h("div.num", null, h("div", null, eur(x.px)), h("div.small." + tone(x.pnl_pct), null, pct(x.pnl_pct))))));
  if (d.watch.length) out.push(h("h3", null, "Beobachtet"), (short ? d.watch.slice(0, 4) : d.watch).map((x) => symLine(x, h("div.meter", { role: "img", "aria-label": `Signalstärke ${N0.format(x.power)} von 100`, title: `Signalstärke ${N0.format(x.power)} von 100` }, h("i", { style: `width:${x.power}%` })))));
  return out;
}

// ---------------------------------------------------------------- Seiten
/** Abschnitte der Übersicht, die beide Designs zeigen */
function homeCards(d) {
  return {
    consensus: h("section.card", null, h("h2", null, "Darauf setzen die Top 10"),
          d.consensus.length ? d.consensus.map((x) => symLine({ ...x, note: `${x.bots} von 10 Bots halten es` }, h("div.num", null, h("div", null, eur(x.px)), h("div.small." + tone(x.day), null, pct(x.day))))) : h("div.dim", null, "Die besten Bots halten gerade nur Bargeld.")),
    context: h("section.card", null, h("h2", null, "Einordnung"),
          d.beat != null && h("div.line", null, h("div.grow", null, "Bots besser als MSCI World"), h("b", null, `${d.beat} von ${d.count}`)),
          d.follow && h("a.line", { href: botLink(d.follow.vid) }, h("div.grow", null, h("div", null, "Den besten 3 Bots gefolgt"), h("div.small.dim", null, "jede Woche neu nachgemacht")), h("b." + tone(d.follow.ret), null, pct(d.follow.ret))),
          d.bench && h("a.line", { href: botLink(d.bench.vid) }, h("div.grow", null, "MSCI World gehalten"), h("b." + tone(d.bench.ret), null, pct(d.bench.ret)))),
    risers: d.risers.length > 0 && h("section.card", null, h("h2", null, "Aufsteiger des Tages"), d.risers.map((x) => h("a.line", { href: botLink(x.vid) }, move(x), h("div.grow.name-row", null, h("span.cut", null, x.name), tag(x)), h("span.dim", null, "Platz " + x.rank)))),
    recent: h("section.block", { style: "margin-top:34px" }, h("h2", null, "Letzte Trades der Top 10"),
      d.recent.length ? h("div.scroll", null, h("table", null, h("thead", null, h("tr", null, h("th", null, "Trade"), h("th.desk", null, "Bot"), h("th.num", null, "Betrag"), h("th.num", null, "Gewinn"))),
        h("tbody", null, d.recent.map((t) => h("tr", null, h("td.trade", null, h("b." + (t.side === "B" ? "up" : "down"), null, t.side === "B" ? "Kauf " : "Verkauf "), valName(t), h("div.small.dim", null, when(t.ts, true))),
          h("td.desk", null, h("a", { href: botLink(t.vid) }, h("span.dim", null, t.rank + " "), t.bot)), h("td.num", null, eur(t.value, 0)), h("td.num." + tone(t.pnl), null, t.pnl == null ? "" : sgn(t.pnl))))))) : h("div.empty", null, "Noch keine Trades.")),
  };
}
/** Schlichter Verlauf ohne Achsen für die Kacheln */
function flat(vals, bench) {
  const all = bench ? vals.concat(bench) : vals, lo = Math.min(...all), hi = Math.max(...all), n = vals.length;
  const path = (v) => soften(v.map((y, i) => [i / (n - 1) * 360, 94 - (y - lo) / (hi - lo || 1) * 86])).d;
  const line = (v, c, w) => s("path", { d: path(v), fill: "none", stroke: `var(--${c})`, "stroke-width": w, "stroke-linejoin": "round", "vector-effect": "non-scaling-stroke" });
  return s("svg", { class: "area", viewBox: "0 0 360 100", preserveAspectRatio: "none", "aria-hidden": "true" }, s("path", { d: path(vals) + "L360 100L0 100Z", fill: "var(--accent)", opacity: 0.1 }), ...(bench ? [line(bench, "muted", 1.2)] : []), line(vals, "accent", 2));
}
/** Favoriten und der beste Bot als wischbare Kacheln mit Punkten darunter */
function carousel(d, onChange) {
  const whole = (state.homeRange || "max") === "max", dots = h("div.dots", { role: "group", "aria-label": "Kacheln" });
  const box = h("div.carousel", null, d.tiles.map((x) => {
    const v = x.curve, base = whole ? state.budget : v[0], k = !whole && d.bench_curve ? v[0] / d.bench_curve[0] : 1, diff = v.at(-1) - base;
    return h("section.card.tile", null, h("a", { href: botLink(x.vid) },
      h("div.small.dim", null, x.rank ? `Platz ${x.rank}` : x.lev > 1 ? "Mit Hebel, nicht in der Rangliste" : "Vergleichswert", x.risk > 0 && ` · Risiko ${CLASS[x.risk]} (${x.risk} von 7)`),
      h("div.who", null, h("span.cut", null, x.name), tag(x)),
      h("div.big", null, eur(x.equity)), h("div.delta." + tone(diff), null, `${sgn(diff)} (${pct(v.at(-1) / base - 1)})`),
      flat(v, d.bench_curve && d.bench_curve.map((y) => y * k))), heart(x.vid, x.fav, x.name));
  }));
  const wide = () => box.firstElementChild.offsetWidth + 14; // Kachel samt Abstand
  const mark = () => dots.replaceChildren(...(d.tiles.length > 1 ? d.tiles.map((x, i) => h("button", { type: "button", class: i === state.tile ? "on" : "", "aria-label": x.name, "aria-current": String(i === state.tile), onclick: () => box.scrollTo({ left: i * wide(), behavior: "smooth" }) })) : []));
  box.onscroll = () => {
    const i = Math.max(0, Math.min(d.tiles.length - 1, Math.round(box.scrollLeft / wide())));
    if (i !== state.tile && box.clientWidth) { state.tile = i; mark(); onChange(d.tiles[i]); }
  };
  mark();
  requestAnimationFrame(() => { box.scrollLeft = state.tile * wide(); });
  return h("div", null, box, dots, h("div.under", null, chips(RANGES.map((r) => [r[0], r[1]]), state.homeRange || "max", (r) => { state.homeRange = r; draw(); }, true)));
}
/** Ein altes Symbol auf dem Home-Bildschirm erkennt man daran, dass die Seite unter der Statusleiste liegt */
function oldIcon() {
  if (!navigator.standalone || localStorage.iconHint || innerWidth > innerHeight || !(parseFloat(getComputedStyle($("#top")).paddingTop) > 0)) return null;
  const el = h("section.card", null, h("h2", null, "Unscharfer Rand oben"), h("p", null, "Das Symbol auf deinem Home-Bildschirm stammt noch von einer alten Version. iOS merkt sich das und legt oben Unschärfe darüber. So geht sie weg: Symbol löschen, diese Adresse in Safari öffnen und über Teilen neu zum Home-Bildschirm hinzufügen. Bots und Favoriten bleiben erhalten."),
    h("p.small.dim", { style: "margin:8px 0 12px;user-select:all;-webkit-user-select:all" }, location.origin), h("button.btn", { type: "button", onclick: () => { localStorage.iconHint = "1"; el.remove(); } }, "Ausblenden"));
  return el;
}
async function calmHome(d, L) {
  const x = homeCards(d), look = h("div", null, glance(L));
  return [h("div.stack", null, oldIcon(),
    h("div.lead-top", null, homeTabs(), budgetPick()),
    carousel(d, (t) => look.replaceChildren(glance(t))),
    !d.tiles.some((t) => t.fav) && h("p.small.dim.hint", null, "Tippe bei einem Bot auf das Herz. Er steht dann hier vorn, und du wischst zwischen deinen Favoriten."),
    state.lev && L.lev === 1 && d.best_lev && h("a.card.line", { href: botLink(d.best_lev.vid) }, h("div.grow", null, h("div.small.dim", null, `Bester Hebel-Bot, Platz ${d.best_lev.rank}`), h("div.cut", null, `${d.best_lev.name} ${d.best_lev.lev}×`)), h("b." + tone(d.best_lev.ret), null, pct(d.best_lev.ret))),
    look,
    h("section.card", null, h("div.title-row", null, h("h2", null, "Top 5"), h("a.more", { href: "#/charts" }, "Alle Bots")), d.top.slice(0, 5).map(rankRow)),
    foldCard(x.context), foldCard(x.risers || null), foldCard(x.recent))];
}
/** Ein Reiter nach dem anderen statt drei Listen untereinander */
function glance(d) {
  const tabs = [["held", "Hält", d.held], ["orders", "Handelt gleich", d.orders], ["watch", "Beobachtet", d.watch]].filter((t) => t[2].length);
  if (!tabs.length) return h("section.card", null, h("h2", null, "Jetzt im Blick"), h("p.dim", null, "Gerade nur Bargeld. Der Bot wartet auf ein Signal."));
  const list = h("div"), bar = h("div");
  const show = (k) => {
    const [key, , all] = tabs.find((t) => t[0] === k) || tabs[0];
    state.glance = key;
    bar.replaceChildren(chips(tabs.map((t) => [t[0], t[1]]), key, show, true));
    const rest = all.length - 5;
    list.replaceChildren(...all.slice(0, 5).map((x) => symLine(key === "held" ? { ...x, note: `${N0.format(x.weight * 100)} % des Portfolios` } : x,
      key === "held" ? h("b.num." + tone(x.pnl_pct), null, pct(x.pnl_pct)) : key === "orders" ? h("div.num", null, h("b." + (x.side === "B" ? "up" : "down"), null, x.side === "B" ? "Kauf" : "Verkauf"), h("div.small.dim", null, eur(x.value, 0)))
        : h("div.meter", { role: "img", "aria-label": `Signalstärke ${N0.format(x.power)} von 100` }, h("i", { style: `width:${x.power}%` })))),
      ...(rest > 0 ? [h("p.small.dim", { style: "padding-top:8px" }, `und ${rest} weitere`)] : []));
  };
  show(state.glance);
  return h("section.card", null, h("h2", null, "Jetzt im Blick"), bar, list);
}
const budgetPick = () => h("label.budget", null, h("span", null, "Startbudget"), h("select", { "aria-label": "Startbudget", onchange: (e) => { save("budget", +e.target.value); draw(); } }, BUDGETS.map((b) => h("option", { value: String(b), selected: b === state.budget }, eur(b, 0)))));
const HOME = { bots: "", ideas: "ideen", labs: "labs" }; // Teilseiten der Übersicht
const homeTabs = () => chips([["bots", "Bots"], ["ideas", "Ideen"], ["labs", "Labs"]], Object.keys(HOME).find((k) => HOME[k] === view.page), (v) => { save("home", v); visit(homeLink()); }, true);
const homeLink = () => "#/" + (HOME[state.home] || "");
async function pageHome() {
  const d = await load(`overview?budget=${state.budget}&lev=${+state.lev}` + (calm() ? "&days=" + RANGES.find((r) => r[0] === (state.homeRange || "max"))[2] : ""));
  state.tile = Math.min(state.tile || 0, d.tiles.length - 1);
  const L = d.tiles[state.tile];
  if (calm()) return calmHome(d, L);
  const x = homeCards(d);
  return [
    h("div.head", null, h("h1", null, "Übersicht"), homeTabs(), levToggle()),
    h("div.bar-row", null, budgetChips()),
    h("section.hero", null,
      h("div", { style: "min-width:0" },
        d.tiles.length > 1 && h("div", { style: "margin-bottom:14px" }, chips(d.tiles.map((t, i) => [i, t.name]), state.tile, (i) => { state.tile = i; draw(); }, true)),
        h("div.dim", null, L.rank ? `Platz ${L.rank} mit ${eur(state.budget, 0)} Startbudget` : `${eur(state.budget, 0)} Startbudget`),
        h("div.name-row", null, h("a.who", { href: botLink(L.vid) }, L.name, tag(L)), heart(L.vid, L.fav, L.name)),
        state.lev && !L.fav && (L.lev > 1 ? h("div.lev-note", null, `Hebel an: Platz 1 ist ein Bot mit ${L.lev}× Hebel.`) : d.best_lev && h("a.lev-note", { href: botLink(d.best_lev.vid) }, "Auch mit Hebel-Bots bleibt dieser Bot vorn, er selbst hat keinen Hebel. Bester Hebel-Bot: ", h("b", null, `${d.best_lev.name} ${d.best_lev.lev}×`), ` auf Platz ${d.best_lev.rank} mit `, h("b." + tone(d.best_lev.ret), null, pct(d.best_lev.ret)))),
        h("div.big", null, eur(L.equity)),
        explorer({ vid: L.vid, name: "Dieser Bot", ts: d.curve_ts, eq: L.curve, bench: d.bench_curve, live: L.live_from, budget: state.budget, height: innerWidth > 1080 ? 300 : 250 })),
      h("div.card.panel", null, h("h2", null, "Jetzt im Blick"), insight(L, true))),
    h("div.cols", null,
      h("section.block", null, h("div.title-row", null, h("h2", null, "Top 10"), h("a.more", { href: "#/charts" }, "Alle Bots")), d.top.map(rankRow)),
      h("div.stack", null, x.consensus, x.context, x.risers)),
    x.recent,
  ];
}

// ---------------------------------------------------------------- Ideen
const BACK = { breit: "Breiter Rückhalt", mittel: "Mittlerer Rückhalt", schmal: "Schmaler Rückhalt" };
const many = (n, one, more) => `${n} ${n === 1 ? one : more}`;
const EXIT = { stop: "Verkauf unter", target: "Verkauf bei", rule: "Kein fester Kurs" };
/** Gründe, Einstieg und Ausstieg der Bots zu einem Wert */
const exitRule = (e) => h("div.rule", null, h("p", null, `${e.bots.length === 1 ? "Ein Bot verkauft" : many(e.bots.length, "Bot", "Bots") + " verkaufen"}, ${e.kind === "rule" ? e.text : "das heißt: " + e.text}.`),
  e.bots.map((b) => h("a.small.bot", { href: botLink(b.vid) }, h("span.cut", null, b.name), e.top && h("span." + (b.leaving ? "down" : "dim"), null, b.place ? `Platz ${b.place}${b.leaving ? `, bräuchte ${e.top}` : ""}` : "fällt gerade raus"))));
function ideaBody(x) {
  const away = (d) => h("span.dim", null, ` (${pct(d)})`);
  return h("div.idea", null,
    x.reasons.length > 0 && [h("h3", null, "Warum sie ihn halten"), x.reasons.map((q) => h("p", null, h("b", null, q.kind), h("span.dim", null, ` · ${many(q.bots, "Bot", "Bots")}`), h("br"), q.why.join("; ")))],
    h("h3", null, "Was dafür und dagegen spricht"),
    h("ul.pc", null, x.pro.map((t) => h("li.pro", null, t)), x.con.map((t) => h("li.con", null, t))),
    x.entry != null && [h("h3", null, "Einstieg der Bots"), h("p", null, "Im Schnitt bei ", h("b", null, eur(x.entry)), x.since ? `, gehalten seit etwa ${when(x.since)}` : "", `. Sie stecken im Mittel ${N0.format(x.weight * 100)} % ihres Geldes hinein.`)],
    h("h3", null, "Wann sie verkaufen"),
    x.exits.filter((e) => e.px != null).map((e) => h("div.exit", null, h("div", null, h("b", null, EXIT[e.kind] + " "), h("b", null, eur(e.px)), away(e.dist)), exitRule(e))),
    x.exits.some((e) => e.px == null) && h("div.exit", null, h("b", null, "Ohne festen Kurs"), x.exits.filter((e) => e.px == null).map(exitRule)),
    x.guard && h("div.exit.own", null, h("div", null, h("b", null, "Stop nach Schwankung "), h("b", null, eur(x.guard.px)), away(x.guard.dist)),
      h("p", null, "Aus den Kursen berechnet, keine Regel der Bots: höchster Schlusskurs der letzten 22 Tage minus drei übliche Tagesspannen. Darunter wäre der Rückgang größer als das normale Auf und Ab.")));
}
function ideaCard(x) {
  const box = h("details.card.fold.pick", { open: state.idea === x.sym }, h("summary", null, badge(x), h("div.grow", null, h("div.cut", { style: "font-weight:600" }, x.name), h("div.small.dim.cut", null, `${x.bots ? many(x.bots, "Bot", "Bots") : "Kauf geplant"} · ${x.kinds ? many(x.kinds, "Strategieart", "Strategiearten") : "nur nachgemacht"}`)),
    h("div.num", null, h("div", null, eur(x.px)), h("div.small." + tone(x.day), null, pct(x.day)))));
  const fillIn = () => { if (box.open && box.children.length < 2) box.append(h("div.fold-body", null, ideaBody(x), h("a.more", { href: valLink(x.sym) }, "Kurs, Nachrichten und Kennzahlen"))); };
  box.addEventListener("toggle", () => { fillIn(); if (box.open) state.idea = x.sym; else if (state.idea === x.sym) state.idea = null; });
  fillIn();
  return box;
}
/** Rückschau: Was wurde aus den Ideen der vergangenen Wochen? */
function recordCard(d) {
  const r = d.record.broad || d.record.some;
  if (!r) return h("section.card", null, h("h2", null, "Wie gut waren solche Ideen?"), h("p.dim", null, "Dafür gibt es noch zu wenig Verlauf."));
  const row = (t, v, strong) => h("div.line", null, h("div.grow", null, t), h("b.num." + tone(v), { class: strong ? "" : "soft" }, pct(v)));
  return h("section.card", null, h("h2", null, "Wie gut waren solche Ideen?"),
    h("p.dim.small", null, `Durchschnitt ${d.ahead} Handelstage nach der Idee, aus ${r.weeks} Wochen und ${r.n} Fällen${d.record.broad ? " mit breitem Rückhalt" : ""}`),
    row(d.record.broad ? "Werte mit breitem Rückhalt" : "Werte von mindestens 3 der Top 10", r.mean, true), row("Alle Aktien der Liste", r.all), row("MSCI World", r.bench),
    h("p", { style: "margin-top:8px" }, `${N0.format(r.beat * 100)} von 100 liefen besser als der MSCI World. `, r.mean > r.bench && r.beat < 0.55 ? "Der Vorsprung kommt also von wenigen großen Gewinnern, nicht von einer hohen Trefferquote. " : "", `Das schwächste Zehntel lag bei ${pct(r.low)} oder darunter, das stärkste bei ${pct(r.high)} oder darüber.`),
    fold("So ist das gerechnet", [h("p.dim", null, "Für jede Woche des letzten Jahres habe ich die damalige Top 10 bestimmt, nur mit dem Wissen von damals. Gekauft wird gedanklich am Tag danach, ohne Gebühren. Die Zeiträume überlappen sich, und ein einziges Jahr sagt wenig über andere Marktphasen. Die Bots durften rückwirkend nur Aktien kaufen, die damals im Euro Stoxx 50, im DAX oder im S&P 100 standen. Die Zeile „Alle Aktien der Liste“ misst dieselbe Auswahl.")], false, "record"));
}
async function pageIdeas() {
  const d = await load(`ideas?budget=${state.budget}&lev=${+state.lev}`), main = d.ideas.filter((x) => x.back !== "schmal"), rest = d.ideas.filter((x) => x.back === "schmal");
  const group = (key) => { const l = main.filter((x) => x.back === key); return l.length > 0 && [h("h2.sep", null, BACK[key]), l.map(ideaCard)]; };
  const top = calm() ? [h("div.lead-top", null, homeTabs(), budgetPick())] : [h("div.head", null, h("h1", null, "Übersicht"), homeTabs(), levToggle()), h("div.bar-row", null, budgetChips())];
  return [...(calm() ? [] : top), h("div.stack.narrow", null, calm() && top,
    h("section.card", null, h("h2", null, "Darauf setzen die Top 10"),
      h("p", null, `Die zehn besten Bots nutzen ${many(d.kinds, "eigenständige Strategieart", "eigenständige Strategiearten")}${d.copies ? `, ${d.copies === 1 ? "einer macht" : d.copies + " machen"} nur andere nach` : ""}. Je mehr verschiedene Arten auf denselben Wert kommen, desto breiter der Rückhalt.`),
      d.record.broad && h("p", { style: "margin-top:8px" }, "Breit gestützte Werte lagen bisher nach ", `${d.ahead} Handelstagen im Schnitt bei `, h("b." + tone(d.record.broad.mean), null, pct(d.record.broad.mean)), `, der MSCI World bei ${pct(d.record.broad.bench)}. Besser als er waren ${d.record.broad.beat < 0.6 ? "aber nur " : ""}${N0.format(d.record.broad.beat * 100)} von 100.`),
      fold("So liest du das", [h("p.dim", null, "Breit heißt: mindestens 4 Bots aus 3 Strategiearten. Mittel: mindestens 2 Bots aus 2 Arten. Alles andere ist schmal."), h("p.dim", { style: "margin-top:6px" }, "Die Bots kaufen und verkaufen ohne Limit zur Eröffnung der nächsten Stunde oder des nächsten Tages. Die Verkaufskurse stammen aus ihren Regeln und ändern sich mit jeder neuen Kerze.")], false, "howto")),
    group("breit"), group("mittel"), !main.length && h("p.dim.hint", null, "Gerade sind sich die Bots bei keinem Wert einig."),
    rest.length > 0 && fold(`${BACK.schmal}: ${many(rest.length, "Wert", "Werte")}`, h("div.stack", null, rest.map(ideaCard)), false, "narrow"),
    recordCard(d),
    d.sold.length > 0 && h("section.card", null, h("h2", null, "Zuletzt verkauft"), h("p.dim.small", null, "In den letzten fünf Handelstagen ganz ausgestiegen"),
      d.sold.map((x) => symLine({ ...x, note: `${many(x.bots, "Bot", "Bots")}, ${when(x.ts)} zu ${eur(x.px)}` }, h("div.num", null, h("div", null, eur(x.now)), h("div.small." + tone(x.now / x.px - 1), null, pct(x.now / x.px - 1) + " seitdem"))))))];
}

// ---------------------------------------------------------------- Labs
const LEVEL = { ja: ["Gut belegt", "up"], offen: ["Umstritten", "mid"], nein: ["Ohne Beleg", "down"], eigen: ["Eigene Idee", ""] };
const paperLinks = (list) => list.map((p) => h("a.paper", { href: p.url, target: "_blank", rel: "noopener noreferrer" }, p.title));
const ratio1 = (v) => (v == null ? "–" : N1.format(v)), share0 = (v) => (v == null ? "–" : N0.format(v * 100) + " %");
/** Eine Firma nach ihren Zahlen: links Name und Punkte, darunter die Rechnung */
const firmLine = (x) => symLine({ ...x, note: `${x.loss ? "Verlust" : "KGV " + ratio1(x.kgv)}, KBV ${ratio1(x.kbv)}, Rendite ${share0(x.roe)}` }, h("b.num", null, N0.format(x.points * 100)));
const firmStats = (f, stat) => h("dl.stats", null, stat("Kurs je Gewinn (KGV)", f.loss ? "Verlust" : ratio1(f.kgv)), stat("Kurs je Buchwert (KBV)", ratio1(f.kbv)), stat("Eigenkapitalrendite", share0(f.roe)), stat("Schulden je Bilanzsumme", share0(f.debt)),
  ["günstig", "profitabel", "stabil"].map((t, i) => stat(`Punkte ${t}`, f.marks[i] == null ? "–" : `${N0.format(f.marks[i] * 100)} von 100`)));
function methodCard(x, wait) {
  const [label, color] = LEVEL[x.level];
  const box = fold("", h("div.fold-body.idea", null,
    x.papers.length > 0 && h("p.papers", null, paperLinks(x.papers)),
    h("h3", null, x.papers.length ? "Was die Forschung fand" : "Hintergrund"), h("p", null, x.finding), h("h3", null, "So ist es hier gebaut"), h("p", null, x.how),
    h("h3", null, "Bots dazu"), x.bots.length ? x.bots.slice(0, 6).map((b) => h("a.line", { href: botLink(b.vid) }, h("div.grow.cut", null, b.name), h("b.num." + tone(b.ret), null, pct(b.ret)))) : h("p.dim", null, wait),
    x.bots.length > 6 && h("p.small.dim", null, `und ${x.bots.length - 6} weitere`)), false, "lab:" + x.title);
  box.classList.add("card", "pick");
  box.firstElementChild.replaceChildren(h("div.grow", null, h("div.cut", { style: "font-weight:600" }, x.title), h("div.small.dim", null, h("i.dot" + (color && "." + color)), label)),
    x.mean == null ? h("div.small.dim", null, "Startet noch") : h("div.num", null, h("b." + tone(x.mean), null, pct(x.mean)), h("div.small.dim", null, x.bots.length > 1 ? `Schnitt aus ${x.bots.length}` : "1 Bot")));
  return box;
}
async function pageLabs() {
  const d = await load(`labs?budget=${state.budget}&lev=${+state.lev}`), n = (l) => d.methods.filter((x) => x.level === l).length;
  const top = calm() ? [h("div.lead-top", null, homeTabs(), budgetPick())] : [h("div.head", null, h("h1", null, "Übersicht"), homeTabs(), levToggle()), h("div.bar-row", null, budgetChips())];
  const wait = d.loaded < d.stocks * 0.9 ? `Der Server lädt gerade die Jahresberichte, ${d.loaded} von ${d.stocks} sind da. Danach startet der Bot von selbst.` : "Die Jahresberichte sind da, der Bot rechnet gerade seinen Verlauf nach.";
  const group = (title, l) => [h("h2.sep", null, title), l.map((x) => methodCard(x, wait))], by = (...k) => d.methods.filter((x) => k.includes(x.level));
  return [...(calm() ? [] : top), h("div.stack.narrow", null, calm() && top,
    h("section.card", null, h("h2", null, "Forschung oder Bauchgefühl?"),
      h("p", null, `Hinter ${n("ja")} von ${d.methods.length} Methoden steht Forschung, die einen Vorteil fand. ${n("offen")} sind umstritten, bei ${n("nein")} fanden Studien keinen, und ${n("eigen") === 1 ? "eine ist" : n("eigen") + " sind"} unsere eigene Idee.`),
      h("p", { style: "margin-top:8px" }, `Die Prozente zeigen, was die Bots hier seit ${when(d.start)} daraus gemacht haben. Der MSCI World kam in der Zeit auf `, h("b." + tone(d.bench), null, pct(d.bench)), "."),
      fold("So liest du das", [h("p.dim", null, "Studien messen über Jahrzehnte, hier läuft erst rund ein Jahr. Ein gut belegtes Verfahren kann darin hinten liegen und eine Chartregel vorn."),
        h("p.dim", { style: "margin-top:6px" }, "Eine Auswertung vieler solcher Methoden fand außerdem: Nach der Veröffentlichung fiel ihr Ertrag um 58 %. ", paperLinks([d.decay])),
        h("p.dim", { style: "margin-top:6px" }, "Die meisten Studien kaufen Gewinner und wetten zugleich gegen Verlierer. Die Bots hier kaufen nur. Rückwirkend dürfen sie nur Aktien kaufen, die damals im Euro Stoxx 50, im DAX oder im S&P 100 standen.")], false, "labs-howto")),
    h("section.card", null, h("h2", null, "Bewertung nach Firmenzahlen"),
      d.firms.length ? [h("p", null, `Von ${d.rated} Aktien haben diese gerade die meisten Punkte für günstig, profitabel und stabil. 100 ist das Höchste.`), h("div", { style: "margin-top:6px" }, d.firms.map(firmLine))] : h("p.dim", null, wait),
      fold("So bewertet man eine Firma", h("div.idea", null,
        h("h3", null, "Ist sie günstig?"), h("p", null, "Das KGV teilt den Kurs durch den Gewinn je Aktie. Bei 100 € Kurs und 5 € Gewinn ist es 20, du zahlst also 20 Jahresgewinne. Das KBV vergleicht den Kurs mit dem, was der Firma nach Abzug der Schulden gehört."),
        h("h3", null, "Ist sie profitabel?"), h("p", null, "Die Eigenkapitalrendite sagt, wie viel Gewinn aus 100 € eigenem Geld wird. Dazu zählt der Bruttogewinn je Bilanzsumme."),
        h("h3", null, "Ist sie stabil?"), h("p", null, "Je weniger Schulden im Verhältnis zur Bilanzsumme, desto mehr Punkte."),
        h("h3", null, "Wie entstehen die Punkte?"), h("p", null, "Alle Aktien werden der Reihe nach sortiert. Die beste bekommt 100 Punkte, die schlechteste 0. Banken und Versicherer zählen nur untereinander, weil ihre Bilanzen anders aussehen. KI ist nicht im Spiel."),
        h("h3", null, "Woher kommen die Zahlen?"), h("p", null, "Aus den letzten Jahresberichten über Yahoo Finance. Die Bots dürfen sie erst 120 Tage nach dem Stichtag nutzen, auch rückwirkend. Yahoo nennt aber den heutigen Stand der Berichte, spätere Korrekturen stecken also schon darin.")), false, "labs-firms")),
    group("Gut belegt", by("ja")), group("Umstritten", by("offen")), group("Ohne Beleg oder eigene Idee", by("nein", "eigen")))];
}

const PERIODS = [["live", "Live"], ["all", "Gesamt"], ["1d", "1T"], ["1w", "1W"], ["1m", "1M"], ["3m", "3M"], ["6m", "6M"]];
const pick = (label, items, key) => h("select", { "aria-label": label, onchange: (e) => { state[key] = e.target.value; draw(); } }, items.map(([v, t]) => h("option", { value: v, selected: state[key] === v }, t)));
const metricPick = () => pick("Wertung", [["ret", "Nach Rendite"], ["sharpe", "Nach Rendite je Risiko"], ["adjusted", "Nach Sternen"]], "metric");
/** Punktwolke: links wenig Rückschlag, oben viel Gewinn */
function cloud(rows, best, bench) {
  const W = 340, H = 220, L = 40, B = 34, pts = bench ? [...rows, bench] : rows, xm = Math.max(...pts.map((p) => p.setback), 0.05) * 1.08, hi = Math.max(...pts.map((p) => p.ret), 0.05) * 1.1, lo = Math.min(...pts.map((p) => p.ret), 0);
  const X = (v) => L + v / xm * (W - L - 8), Y = (v) => 8 + (hi - v) / (hi - lo) * (H - B - 8), rank = new Map(best.map((p, i) => [p.vid, i + 1]));
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "cloud", role: "img", "aria-label": "Gewinn und größter Rückgang aller Bots" });
  const text = (x, y, t, o = {}) => s("text", { x, y, ...o }, t);
  const round = (max) => [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10].find((x) => max / x <= 4) || 20, steps = (max) => { const d = round(max); return Array.from({ length: Math.floor(max / d) + 1 }, (_, i) => i * d); };
  for (const v of steps(hi)) svg.append(s("line", { x1: L, x2: W - 8, y1: Y(v), y2: Y(v), stroke: "var(--line)" }), text(L - 5, Y(v) + 4, N0.format(v * 100) + " %", { "text-anchor": "end" }));
  for (const v of steps(xm)) if (X(v) < W - 22) svg.append(text(X(v), H - 18, (v ? "−" : "") + N0.format(v * 100) + " %", { "text-anchor": "middle" }));
  svg.append(text((W + L) / 2, H - 3, "Größter Rückgang", { "text-anchor": "middle" }));
  for (const p of rows) if (!rank.has(p.vid)) svg.append(s("circle", { cx: X(p.setback), cy: Y(p.ret), r: 3.5, fill: "var(--muted)", opacity: 0.45 }));
  for (const p of [...best].reverse()) svg.append(s("circle", { cx: X(p.setback), cy: Y(p.ret), r: 9, fill: "var(--accent)", stroke: "var(--card)", "stroke-width": 1.5 }), s("text", { x: X(p.setback), y: Y(p.ret) + 4, "text-anchor": "middle", class: "in" }, String(rank.get(p.vid))));
  if (bench) svg.append(s("rect", { x: X(bench.setback) - 4, y: Y(bench.ret) - 4, width: 8, height: 8, fill: "var(--ink)", stroke: "var(--card)", "stroke-width": 1.5 }), text(X(bench.setback), Y(bench.ret) + 19, "MSCI World", { "text-anchor": "middle", class: "ref" }));
  return svg;
}
async function sweetspot() {
  const base = `ranking?budget=${state.budget}&lev=${+state.lev}&period=${state.period}`, risk = state.risk || 7;
  const [hits, all, ref] = await Promise.all([api(`${base}&metric=sweet&beat=1&risk=${risk}`), api(base), api(base + "&cat=Vergleich")]);
  const bench = ref.find((x) => x.vid === "hold-EUNL.DE"), ratio = (x) => x.ret / Math.max(x.setback, 0.01);
  const maxRisk = h("label.budget", null, "Risiko höchstens ", h("select", { onchange: (e) => { state.risk = +e.target.value; draw(); } }, [7, 6, 5, 4, 3, 2].map((k) => h("option", { value: String(k), selected: k === risk }, k === 7 ? "egal" : `${k} von 7, ${CLASS[k]}`))));
  const row = (x, i) => h("a.sweet", { href: botLink(x.vid) }, h("span.medal", null, String(i + 1)), h("span", { style: "min-width:0" }, h("span.name-row", null, h("span.name.cut", null, x.name), tag(x)),
    h("span.small.dim", { style: "display:block" }, `${pct(x.ret)} Gewinn, ${pct(-x.setback)} Rückgang`, x.risk > 0 && `, Risiko ${x.risk}/7`)), h("b.num", null, N1.format(x.score), h("span.small.dim", { style: "display:block;font-weight:500" }, "je 1 %")));
  return h("div.stack.narrow", null,
    h("section.card.tools", null, budgetPick(), maxRisk, chips(PERIODS.filter((p) => p[0] !== "1d"), state.period, (v) => { state.period = v; draw(); }, true)),
    h("section.card", null, h("h2", null, "Viel Gewinn, wenig Rückschlag"),
      h("p", null, "Jeder Punkt ist ein Bot. Je weiter oben, desto mehr Gewinn. Je weiter links, desto kleiner war sein größter Rückgang. Der Sweetspot liegt also oben links."),
      cloud(all, hits.slice(0, 5), bench)),
    h("section.card", null, h("h2", null, "Die besten im Sweetspot"),
      h("p.dim.small", { style: "margin-bottom:8px" }, "Die Zahl rechts sagt, wie viel Prozent Gewinn es je 1 % größtem Rückgang gab.", bench && ` Der MSCI World kommt auf ${N1.format(ratio(bench))}.`, " Gezeigt werden nur Bots, die mehr Gewinn machten als er."),
      hits.length ? hits.slice(0, 15).map(row) : h("div.empty", null, "Mit diesen Grenzen schlägt gerade kein Bot den MSCI World. Erhöhe das Risiko oder wähle einen anderen Zeitraum.")));
}
async function pageCharts(sub) {
  const q = `lev=${+state.lev}&period=${state.period}&metric=${state.metric}`;
  const head = [
    h("div.head", null, h("h1", null, "Charts"), chips([["list", "Rangliste"], ["sweet", "Sweetspot"], ["matrix", "Budgets"]], sub || "list", (v) => visit(v === "list" ? "#/charts" : "#/charts/" + v), true)),
  ];
  const filters = (...more) => h("div.bar-row", null, chips(PERIODS, state.period, (v) => { state.period = v; draw(); }, true), metricPick(), ...more, levToggle());
  if (sub === "sweet") return [...head, await sweetspot()];
  if (sub === "matrix") {
    const d = await load("matrix?" + q), show = (v) => (state.metric === "sharpe" ? N2.format(v) : pct(v));
    const flat = d.rows.flatMap((r) => r.vals), hi = Math.max(...flat.map(Math.abs), 1e-9);
    return [...head, filters(), h("h2", { style: "margin-bottom:12px" }, "Bester Bot je Startbudget"),
      h("div.winners", null, d.winners.map((w) => h("a", { href: botLink(w.vid), onclick: () => save("budget", w.budget) }, h("span.dim.small", null, eur(w.budget, 0)), h("b." + tone(w.val), null, show(w.val)), h("span.small", null, w.name + (w.lev > 1 ? ` ${w.lev}×` : ""))))),
      h("h2", { style: "margin-bottom:8px" }, "Die 25 stärksten über alle Budgets"),
      h("div.scroll", null, h("table.matrix", null, h("thead", null, h("tr", null, h("th", null, "Bot"), d.budgets.map((b) => h("th.num", null, kilo(b))))),
        h("tbody", null, d.rows.map((r) => h("tr", null, h("td", null, h("a.name-row", { href: botLink(r.vid) }, h("span.cut", null, r.name), tag(r))),
          r.vals.map((v, k) => h("td", null, h("a.cell" + (r.ranks[k] === 1 ? ".first" : ""), { href: botLink(r.vid), onclick: () => save("budget", d.budgets[k]), title: `Platz ${r.ranks[k]} bei ${eur(d.budgets[k], 0)}`, style: `background:color-mix(in srgb,var(--${v >= 0 ? "accent" : "down"}) ${Math.round(4 + Math.abs(v) / hi * 34)}%,var(--card))` }, show(v))))))))),
      h("p.small.dim", { style: "margin-top:10px" }, "Umrandet: Platz 1 bei diesem Startbudget.")];
  }
  const rows = await load(`ranking?budget=${state.budget}&${q}&cmp=${state.cmp}&cat=${encodeURIComponent(state.cat)}`);
  if (state.metric === "sharpe") rows.forEach((x) => (x.byRisk = true));
  if (state.metric !== "ret" || state.period !== "all") rows.forEach((x) => (x.part = true)); // Bestplätze gelten für die Gesamtrendite
  const list = h("div" + (calm() ? ".card" : "")), cats = ["Momentum", "Trend", "Rücksetzer", "Faktoren", "Firmenzahlen", "Lernend", "Saison", "Stundentakt", "Meta", "Vergleich"];
  const fill = () => {
    const f = state.find.toLowerCase(), hit = rows.filter((x) => (x.name + " " + x.cat + " " + x.family).toLowerCase().includes(f));
    list.replaceChildren(...(hit.length ? hit.map(rankRow) : [h("div.empty", null, "Kein Bot passt zu dieser Suche.")]));
  };
  fill();
  const from = rows.length ? Math.min(...rows.map((x) => x.since)) : null, basis = h("p.small.dim", { style: "margin:0 0 10px" }, from && `Live seit ${when(from)}. `,
    state.period === "live" ? "Hier zählt nur, was die Bots seitdem gemacht haben. Alles davor ist Rückrechnung und steht unter „Gesamt“." : state.period === "all" ? "„Gesamt“ besteht fast ganz aus Rückrechnung. Unter vielen Bots liegt dort immer einer durch Glück vorn." : "Zeiträume, die weiter zurückreichen, sind Rückrechnung.",
    " „Zufall“ ist die Spanne, in der 90 von 100 zufällig gemischten Depots aus denselben Werten landen.");
  const selects = [pick("Kategorie", [["", "Alle Kategorien"], ...cats.map((c) => [c, c])], "cat"), pick("Bewegung gegenüber", [["1", "Zum Vortag"], ["5", "Zur Vorwoche"]], "cmp"),
      h("input", { type: "search", placeholder: "Suchen", "aria-label": "Bots durchsuchen", value: state.find, oninput: (e) => { state.find = e.target.value; fill(); } })];
  if (calm()) return [...head, h("div.stack", null, h("section.card.tools", null, budgetPick(), chips(PERIODS, state.period, (v) => { state.period = v; draw(); }, true), fold("Suchen und filtern", h("div.bar-row", null, metricPick(), selects), false, "filter")), basis, list)];
  return [...head, h("div.bar-row", { style: "margin-bottom:12px" }, budgetChips()), filters(selects), basis, list];
}

const YEAR = ["1y", "1J", 365];
const RANGES = [["1w", "1W", 7], ["1m", "1M", 31], ["3m", "3M", 92], ["6m", "6M", 183], ["max", "Max", 1e5]];
/** Verlauf mit zwei Schiebereglern. Die Notiz darunter erklärt den gewählten Zeitraum, onWindow bekommt ihn für die Historie. */
const FINE = 33 * 86400;
/** Holt einen kurzen Zeitraum in 5-Minuten-Schritten und merkt ihn sich, damit beim Auffrischen nichts springt */
async function loadFine(key, now, q) {
  try {
    const c = await api("curve?" + new URLSearchParams(q));
    state.fine = { ...c, key, now: key + now };
    return true;
  } catch { return false; }
}
function explorer(o, onWindow) { return calm() ? slider(o, onWindow) : classic(o, onWindow); }
function classic({ vid, name, ts, eq, bench, live, budget, height, full }, onWindow) {
  const n = ts.length, win = state.win?.vid === vid ? state.win : (state.win = { vid, from: 0, to: null });
  const near = (t) => { const i = ts.findIndex((x) => x >= t); return i < 0 ? n - 1 : i; };
  let a = win.from ? near(win.from) : 0, z = win.to ? near(win.to) : n - 1, asked = 0, timer, frame, finer;
  if (z <= a) { a = 0; z = n - 1; }
  const top = h("div"), chart = h("div"), note = h("div.note", { "aria-live": "polite" }), quick = h("div");
  const span = () => ({ from: a ? ts[a] : 0, to: z < n - 1 ? ts[z] : null });
  const paint = () => {
    const v = eq.slice(a, z + 1), base = a ? v[0] : budget, diff = v.at(-1) - base, ser = [{ name: "Bot", vals: v, color: "var(--accent)", area: true }];
    if (bench) { const k = a ? v[0] / bench[a] : 1; ser.push({ name: "MSCI World", vals: bench.slice(a, z + 1).map((x) => x * k), color: "var(--muted)" }); }
    top.replaceChildren(h("div.delta." + tone(diff), null, `${sgn(diff)} (${pct(v.at(-1) / base - 1)})`), h("div.small.dim", null, `${when(ts[a])} bis ${z === n - 1 ? "heute" : when(ts[z])}, von ${eur(base, 0)} auf ${eur(v.at(-1), 0)}`));
    const w = span(), key = [vid, budget, ts[a], w.to].join(), got = state.fine?.key === key && state.fine;
    if (got) {
      ser[0].vals = got.eq;
      if (ser[1]) { const k = a ? got.eq[0] / got.bench[0] : 1; ser[1].vals = got.bench.map((x) => x * k); }
    }
    chart.replaceChildren(lineChart(got ? got.ts : ts.slice(a, z + 1), ser, { height, live, base, xs: got && got.x }));
    clearTimeout(finer);
    if (ts[z] - ts[a] < FINE && state.fine?.now !== key + ts[n - 1]) finer = setTimeout(() => loadFine(key, ts[n - 1], { vid, budget, from: ts[a], ...(w.to ? { to: w.to } : {}) }).then((ok) => ok && chart.isConnected && !state.busy && paint()), state.busy ? 300 : 0);
    const days = RANGES.find(([, , d]) => z === n - 1 && a === near(ts[n - 1] - d * 86400));
    quick.replaceChildren(chips(RANGES.map((r) => [r[0], r[1]]), days?.[0], (r) => { z = n - 1; a = near(ts[z] - RANGES.find((x) => x[0] === r)[2] * 86400); sync(); paint(); load(); }, true));
  };
  const load = async () => {
    const my = ++asked, w = span();
    Object.assign(win, w);
    note.classList.add("wait");
    try {
      const p = await api(`period?vid=${encodeURIComponent(vid)}&budget=${budget}&from=${w.from}${w.to ? "&to=" + w.to : ""}`);
      if (my === asked) note.replaceChildren(...story(p, full, vid).flat());
    } catch (e) { if (my === asked) note.replaceChildren(h("p.dim", null, e.message)); } finally { if (my === asked) note.classList.remove("wait"); }
    if (my === asked) onWindow?.(w, a > 0 || z < n - 1);
  };
  // Zwei übereinanderliegende Regler über einer kleinen Gesamtansicht
  const lo = Math.min(...eq), hi = Math.max(...eq), st = Math.max(1, Math.floor(n / 240)), pts = [];
  for (let i = 0; i < n; i += st) pts.push(`${(i / (n - 1) * 1000).toFixed(1)} ${(36 - (eq[i] - lo) / (hi - lo || 1) * 32).toFixed(1)}`);
  pts.push(`1000 ${(36 - (eq[n - 1] - lo) / (hi - lo || 1) * 32).toFixed(1)}`);
  const mini = s("svg", { viewBox: "0 0 1000 40", preserveAspectRatio: "none", "aria-hidden": "true" }, s("path", { d: "M" + pts.join("L") + "L1000 40L0 40Z", fill: "var(--accent)", opacity: 0.12 }), s("path", { d: "M" + pts.join("L"), fill: "none", stroke: "var(--accent)", "stroke-width": 1.5, "vector-effect": "non-scaling-stroke" }));
  const left = h("div.shade"), right = h("div.shade"), gap = Math.max(1, Math.round(n / 120));
  const range = (label, get, set) => {
    const el = h("input", { type: "range", min: "0", max: String(n - 1), step: "1", "aria-label": label });
    el.oninput = () => { set(+el.value); sync(); cancelAnimationFrame(frame); frame = requestAnimationFrame(paint); clearTimeout(timer); timer = setTimeout(load, 300); };
    el.onpointerdown = () => (state.busy = true);
    el.onpointerup = el.onpointercancel = el.onblur = () => (state.busy = false);
    el.get = get;
    return el;
  };
  const from = range("Zeitraum von", () => a, (v) => (a = Math.max(0, Math.min(v, z - gap)))), to = range("Zeitraum bis", () => z, (v) => (z = Math.min(n - 1, Math.max(v, a + gap))));
  const sync = () => {
    for (const el of [from, to]) { el.value = String(el.get()); el.setAttribute("aria-valuetext", when(ts[el.get()])); }
    left.style.width = a / (n - 1) * 100 + "%"; right.style.width = (1 - z / (n - 1)) * 100 + "%"; right.style.right = "0";
  };
  sync(); paint(); load();
  return h("div", null, top, chart, legend([["var(--accent)", name], ...(bench ? [["var(--muted)", "MSCI World gehalten"]] : [])]), h("div.brush", null, h("div.mini", null, mini, left, right), from, to), quick, note);
}
/** Neues Design: Die Griffe sitzen direkt unter dem Graphen auf derselben Zeitachse */
function slider({ vid, name, ts, eq, bench, live, budget, height, full }, onWindow) {
  const n = ts.length, win = state.win?.vid === vid ? state.win : (state.win = { vid, from: 0, to: null });
  const near = (t) => { const i = ts.findIndex((x) => x >= t); return i < 0 ? n - 1 : i; };
  let first, a, z, asked = 0, timer, line;
  const zoom = (key) => { win.view = key; first = Math.min(near(ts[n - 1] - RANGES.find((r) => r[0] === key)[2] * 86400), Math.max(0, n - 3)); };
  zoom(win.view || "max");
  a = Math.max(first, win.from ? near(win.from) : first);
  z = win.to ? near(win.to) : n - 1;
  if (z <= a) { a = first; z = n - 1; }
  const head = h("div"), chart = h("div.plot"), note = h("div.note", { "aria-live": "polite" }), quick = h("div"), key = h("div"), left = h("div.veil.l"), right = h("div.veil.r");
  const where = (i) => (i - first) / (n - 1 - first), css = (f) => `calc(${GRIP / 2}px + (100% - ${GRIP}px) * ${f.toFixed(5)})`;
  const sync = () => {
    const base = a ? eq[a] : budget, diff = eq[z] - base;
    head.replaceChildren(h("div.big", null, eur(eq[z])), h("div.delta." + tone(diff), null, `${sgn(diff)} (${pct(eq[z] / base - 1)})`), h("div.small.dim", null, `${when(ts[a])} bis ${z === n - 1 ? "heute" : when(ts[z])}`));
    for (const el of [from, to]) { el.min = String(first); el.value = String(el.get()); el.setAttribute("aria-valuetext", `${when(ts[el.get()])}, ${eur(eq[el.get()])}`); }
    left.style.width = css(where(a)); right.style.width = css(1 - where(z));
    left.hidden = a === first; right.hidden = z === n - 1;
  };
  const paint = () => {
    const v = eq.slice(first), ser = [{ name: "Bot", vals: v, color: "var(--accent)", area: true }];
    if (bench) { const k = first ? v[0] / bench[first] : 1; ser.push({ name: "MSCI World", vals: bench.slice(first).map((x) => x * k), color: "var(--muted)" }); }
    const key = [vid, budget, ts[first]].join(), got = state.fine?.key === key && state.fine;
    if (got) {
      ser[0].vals = got.eq;
      if (ser[1]) { const k = first ? got.eq[0] / got.bench[0] : 1; ser[1].vals = got.bench.map((x) => x * k); }
    }
    line = lineChart(got ? got.ts : ts.slice(first), ser, { height, live, base: first ? v[0] : budget, bare: true, xs: got && got.x });
    // Kurze Zeiträume kommen feiner nach
    if (ts[n - 1] - ts[first] < FINE && state.fine?.now !== key + ts[n - 1]) loadFine(key, ts[n - 1], { vid, budget, from: ts[first] }).then((ok) => ok && chart.isConnected && !state.busy && paint());
    chart.replaceChildren(line, left, right);
    quick.replaceChildren(chips(RANGES.map((r) => [r[0], r[1]]), win.view, (r) => { zoom(r); a = first; z = n - 1; sync(); paint(); load(); }, true));
  };
  const load = async () => {
    const my = ++asked, w = { from: a ? ts[a] : 0, to: z < n - 1 ? ts[z] : null };
    Object.assign(win, w);
    note.classList.add("wait");
    try {
      const p = await api(`period?vid=${encodeURIComponent(vid)}&budget=${budget}&from=${w.from}${w.to ? "&to=" + w.to : ""}`);
      if (my !== asked) return;
      const tile = (t, x) => x && h("div", null, h("div.small.dim", null, t), h("div.cut", null, x.name), h("b." + tone(x.gain), null, sgn(x.gain)));
      const up = p.parts.find((x) => x.gain > 0.5), down = p.parts.findLast((x) => x.gain < -0.5);
      key.replaceChildren(legend([["var(--accent)", `${name} ${pct(p.ret)}`], ...(p.bench != null ? [["var(--muted)", `MSCI World ${pct(p.bench)}`]] : [])]));
      note.replaceChildren(h("div.duo", null, tile("Brachte am meisten", up), tile("Kostete am meisten", down)),
        full ? fold("Was in diesem Zeitraum passiert ist", story(p, true, vid).flat(), false, "story") : h("a.more", { href: botLink(vid) }, "Bot genauer ansehen"));
    } catch (e) { if (my === asked) note.replaceChildren(h("p.dim", null, e.message)); } finally { if (my === asked) note.classList.remove("wait"); }
    if (my === asked) onWindow?.(w, a > 0 || z < n - 1);
  };
  const gap = () => Math.max(1, Math.round((n - first) / 60));
  const range = (label, get, set) => {
    const el = h("input", { type: "range", min: "0", max: String(n - 1), step: "1", "aria-label": label });
    el.oninput = () => { set(+el.value); sync(); line.point?.(where(get())); clearTimeout(timer); timer = setTimeout(load, 300); };
    const done = () => { state.busy = false; line.point?.(null); };
    el.onpointerdown = () => (state.busy = true);
    el.onpointerup = el.onpointercancel = el.onblur = el.onchange = done;
    el.get = get;
    return el;
  };
  const from = range("Zeitraum von", () => a, (v) => (a = Math.max(first, Math.min(v, z - gap())))), to = range("Zeitraum bis", () => z, (v) => (z = Math.min(n - 1, Math.max(v, a + gap()))));
  sync(); paint(); load();
  return h("div", null, head, chart, h("div.brush.grips", null, h("div.rail"), from, to), quick, key, note);
}
/** Kurze Notiz: Was hat den Zeitraum geprägt? */
function story(p, full, vid) {
  const up = p.parts.filter((x) => x.gain > 0.5), down = p.parts.filter((x) => x.gain < -0.5).reverse(), out = [], b = (t) => h("b", null, t);
  const text = [];
  if (up.length) text.push("Am meisten gebracht hat ", b(up[0].name), ` mit ${sgn(up[0].gain)}`, up[1] ? [", danach ", b(up[1].name), ` mit ${sgn(up[1].gain)}. `] : ". ");
  if (down.length) text.push("Am meisten gekostet hat ", b(down[0].name), ` mit ${sgn(down[0].gain)}. `);
  if (!text.length) text.push("In diesem Zeitraum lag der Bot nur in Bargeld. ");
  const d = Math.abs(p.best_day?.ret ?? 0) >= Math.abs(p.worst_day?.ret ?? 0) ? p.best_day : p.worst_day;
  if (d) text.push(`Der auffälligste Tag war der ${when(d.ts)} mit ${pct(d.ret)}`, d.name ? [", vor allem durch ", b(d.name)] : "", ". ");
  if (p.bench != null) text.push(`Der MSCI World machte in dieser Zeit ${pct(p.bench)}.`);
  out.push(h("p", null, text));
  if (full) {
    const list = p.parts.length > 10 ? [...p.parts.slice(0, 5), ...p.parts.slice(-5)] : p.parts, m = Math.max(...list.map((x) => Math.abs(x.gain)), 1e-9);
    if (list.length) out.push(h("h3", { style: "margin:14px 0 4px" }, p.parts.length > 10 ? `Beitrag je Wert, die 5 stärksten und 5 schwächsten von ${p.parts.length}` : "Beitrag je Wert"),
      list.map((x) => h("div.part", { title: `${x.trades} Trades, ${pct(x.points)} vom Kapital zu Beginn` }, h("span.cut", null, x.name), h("span.track", null, h("i", { style: `width:${Math.abs(x.gain) / m * 50}%;${x.gain >= 0 ? "left:50%" : "right:50%"};background:var(--${x.gain >= 0 ? "accent" : "down"});border-radius:${x.gain >= 0 ? "0 4px 4px 0" : "4px 0 0 4px"}` })), h("span.num", null, sgn(x.gain)))));
    out.push(h("p.small.dim", { style: "margin-top:8px" }, `${p.trades} Trades, ${eur(p.fees)} Gebühren${p.interest != null && p.interest < -0.5 ? `, ${eur(-p.interest)} Kreditzinsen` : ""}. Gebühren und Dividenden sind in den Beiträgen enthalten.`));
  } else out.push(h("a.more", { href: botLink(vid) }, p.trades ? `${p.trades} Trades in diesem Zeitraum ansehen` : "Bot in diesem Zeitraum ansehen"));
  return out;
}
/** Einstufung auf einen Blick, dahinter die genauen Kennzahlen neben denen des MSCI World */
function riskCard(p) {
  const b = p.bot, m = p.bench || {}, share = (x) => (N1.format(x * 100) + " %").replace("-", "−"), num = (x) => N2.format(x).replace("-", "−"), days = (x) => `${N0.format(x)} ${x === 1 ? "Tag" : "Tage"}`;
  // [Kennzahl, Name, Darstellung, besser ist mehr (1) oder weniger (-1), Erklärung]
  const table = (rows) => h("div.figs", null, h("div.fig.top", null, h("span"), h("span.num", null, "Bot"), h("span.num", null, p.bench ? "MSCI" : "")),
    rows.filter(([k]) => b[k] != null).map(([k, label, f, dir, why]) => h("div.fig", null, h("span", null, h("b", null, label), h("span.small.dim", null, why)),
      h("b.num." + (dir && m[k] != null && Math.abs(b[k] - m[k]) > 1e-4 ? ((b[k] - m[k]) * dir > 0 ? "up" : "down") : "same"), null, f(b[k])), h("span.num.dim", null, m[k] != null ? f(m[k]) : ""))));
  const c = p.copy, line = (t, why, v) => h("div.fig.two", null, h("span", null, h("b", null, t), h("span.small.dim", null, why)), h("b.num", null, v));
  const times = m.vol > 1e-4 ? b.vol / m.vol : null;
  return h("section.card.risk", null, h("h2", null, "Risiko und Bewertung"),
    !p.risk ? h("p.dim", null, `Eine Einstufung gibt es ab ${p.enough} Handelstagen mit Positionen.`) : [
      h("div.grade", null, h("div", null, h("div.small.dim", null, "Risikoklasse"), h("div.mark", null, String(p.risk), h("span.dim", null, " von 7"))), h("div", null, h("div.small.dim", null, "Sterne im Vergleich"), h("div.mark.stars", { role: "img", "aria-label": `${p.stars} von 5 Sternen` }, "★".repeat(p.stars), h("span", null, "★".repeat(5 - p.stars))))),
      h("div.scale", { "aria-hidden": "true" }, [1, 2, 3, 4, 5, 6, 7].map((k) => h("i", { class: k === p.risk ? "on" : k < p.risk ? "low" : "" }))),
      h("p", null, `Das Risiko ist ${CLASS[p.risk]}. `, times != null && `Der Bot schwankte ${N1.format(times)}‑mal so stark wie der MSCI World. `, `Zwischendurch lag er ${share(-b.drawdown)} unter seinem Höchststand.`),
      h("p.small.dim", { style: "margin-top:6px" }, "Risikoklasse: 1 schwankt kaum, 7 extrem. Sterne: 5 heißt, der Bot gehört nach Abzug seiner Schwankung zu den besten 10 % aller Bots.")],
    b.vol != null && [
      fold("Schwankung und Verluste", table([
        ["vol", "Volatilität", share, -1, "Übliche Schwankung, auf ein Jahr gerechnet"],
        ["drawdown", "Größter Rückgang", share, 1, "Vom Höchststand bis zum tiefsten Tagesschluss danach"],
        ["water", "Längste Durststrecke", days, -1, "Handelstage bis zum nächsten Höchststand"],
        ["var", "Value at Risk 95 %", share, 1, "An 19 von 20 Tagen war der Verlust kleiner"],
        ["es", "Expected Shortfall 95 %", share, 1, "Mittlerer Verlust an den schlechtesten 5 % der Tage"],
        ["worst_month", "Schwächster Monat", pct, 1, "Ergebnis des schlechtesten Kalendermonats"],
        ["months", "Monate im Plus", share, 1, "Anteil der Monate mit Gewinn"]]), false, "risk-loss"),
      fold("Ertrag für das Risiko", table([
        ["sharpe", "Sharpe Ratio", num, 1, "Ertrag je Einheit Schwankung, über 1 gilt als gut"],
        ["sortino", "Sortino Ratio", num, 1, "Wie Sharpe, zählt aber nur Schwankung nach unten"],
        ["calmar", "Calmar Ratio", num, 1, "Jahresrendite geteilt durch den größten Rückgang"],
        ["adjusted", "Risikobereinigte Rendite", pct, 1, "Rendite nach Abzug für Schwankung, Grundlage der Sterne"]]), false, "risk-return"),
      p.bench && fold("Verhältnis zum MSCI World", table([
        ["beta", "Beta", num, 0, "2 heißt: bewegt sich doppelt so stark wie der Markt"],
        ["alpha", "Alpha im Jahr", pct, 0, "Mehrertrag, den die Marktbewegung nicht erklärt"],
        ["corr", "Korrelation", num, 0, "1 heißt Gleichlauf mit dem Markt, 0 keinen Zusammenhang"],
        ["info", "Information Ratio", num, 0, "Vorsprung zum Markt, gemessen an seiner Beständigkeit"]]), false, "risk-market"),
      fold("Aufwand beim Nachmachen", h("div.figs", null,
        line("Trades im Monat", "So oft müsstest du selbst handeln", N1.format(c.per_month)),
        line("Gebühren", "Bisher gezahlt, gemessen am Startbudget", share(c.cost)),
        line("Positionen", "So viele Werte hält er heute", N0.format(c.positions)),
        line("Größte Position", "Anteil am Portfolio, zeigt die Klumpung", share(c.top)),
        c.profit_factor != null && line("Profitfaktor", "Gewinne geteilt durch Verluste aller Verkäufe", num(c.profit_factor))), false, "risk-copy"),
      fold("So wird bewertet", h("p.small.dim", null, `Die Risikoklasse nutzt die Rechenweise und Stufen für das Marktrisiko aus den EU-Basisinformationsblättern, die Fonds und ETFs beilegen. Die Sterne folgen dem Prinzip von Morningstar: Schwankung wird von der Rendite abgezogen, dann bekommen die besten 10 % aller Bots mit diesem Startbudget 5 Sterne, die nächsten 22,5 % 4, die mittleren 35 % 3, die nächsten 22,5 % 2 und der Rest 1. Die Vorbilder rechnen mit mehreren Jahren, hier sind es ${p.days} Handelstage. Ein risikofreier Zins ist nicht abgezogen.`), false, "risk-how")]);
}
/** Echter Trade als Beispielgraph, mit den Linien, auf die der Bot achtet */
function example(e) {
  const W = 340, H = 170, n = e.ts.length, all = [e.px, ...e.lines.map((l) => l.vals)].flat().filter((v) => v != null), lo = Math.min(...all), hi = Math.max(...all);
  const X = (i) => 6 + i / (n - 1) * (W - 12), Y = (v) => 24 + (hi - v) / (hi - lo || 1) * (H - 62), colors = ["var(--warm)", "var(--muted)"];
  const path = (v) => v.map((y, i) => (y == null ? "" : (i && v[i - 1] != null ? "L" : "M") + X(i).toFixed(1) + " " + Y(y).toFixed(1))).join("");
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "cloud", role: "img", "aria-label": `Kurs von ${e.name}, Kauf bei ${eur(e.buy)}, Verkauf bei ${eur(e.sell)}` });
  svg.append(s("rect", { x: X(e.start), y: 18, width: Math.max(1, X(e.end) - X(e.start)), height: H - 40, fill: "var(--accent)", opacity: 0.08 }));
  e.lines.forEach((l, i) => svg.append(s("path", { d: path(l.vals), fill: "none", stroke: colors[i], "stroke-width": 1.6 })));
  svg.append(s("path", { d: path(e.px), fill: "none", stroke: "var(--accent)", "stroke-width": 2, "stroke-linejoin": "round" }));
  const close = X(e.end) - X(e.start) < 80;
  for (const [i, t, c, end] of [[e.start, "Kauf", "up", close], [e.end, "Verkauf", "down", false]]) {
    const x = X(i), anchor = end ? "end" : x > W - 60 ? "end" : x < 40 ? "start" : close ? "start" : "middle";
    svg.append(s("line", { x1: x, x2: x, y1: 18, y2: H - 22, stroke: `var(--${c})`, "stroke-dasharray": "3 3" }), s("circle", { cx: x, cy: Y(e.px[i] ?? lo), r: 5, fill: `var(--${c})`, stroke: "var(--card)", "stroke-width": 2 }), s("text", { x, y: 12, "text-anchor": anchor }, t));
  }
  svg.append(s("text", { x: 6, y: H - 5 }, when(e.ts[0])), s("text", { x: W - 6, y: H - 5, "text-anchor": "end" }, when(e.ts[n - 1])));
  return h("div.example", null, h("h3", null, e.title), h("p", null, valName(e), ` vom ${when(e.from)} bis ${when(e.to)}: `, h("b." + tone(e.pnl), null, `${sgn(e.pnl)} (${pct(e.ret)})`)), svg,
    legend([["var(--accent)", "Kurs"], ...e.lines.map((l, i) => [colors[i], l.name])]));
}
function articleCard(vid, budget, desc) {
  const body = h("div", null, h("p.dim", null, "Lädt")), key = "article";
  const load = async () => {
    try {
      const a = await api(`article?vid=${encodeURIComponent(vid)}&budget=${budget}`);
      body.replaceChildren(h("div.article", null, h("p", null, a.idea), h("h3", null, "So geht er vor"), h("ol", null, a.steps.map((t) => h("li", null, t))),
        ...(a.examples.length ? [h("h3", null, "Beispiele aus seinen echten Trades"), a.done > 0 && h("p.dim", null, `Bisher hat er ${a.done} Positionen abgeschlossen, ${a.won} davon mit Gewinn.`), a.examples.map(example)].flat() : [h("p.dim", null, "Beispiele erscheinen hier, sobald der Bot die erste Position wieder verkauft hat.")]),
        h("h3", null, "Wann das gut klappt"), h("p", null, a.good), h("h3", null, "Wann es schiefgeht"), h("p", null, a.bad),
        a.lab && [h("h3", null, "Was die Forschung sagt"), h("p", null, h("b", null, LEVEL[a.lab.level][0] + ". "), a.lab.finding), a.lab.papers.length > 0 && h("p.papers", null, paperLinks(a.lab.papers))]));
    } catch (e) { body.replaceChildren(h("p.dim", null, e.message)); }
  };
  const box = foldCard(h("section", null, h("h2", null, "So arbeitet der Bot"), h("p.dim", { style: "margin-bottom:10px" }, desc), body), false, key);
  let done = false;
  const go = () => { if (box.open && !done) { done = true; load(); } };
  box.addEventListener("toggle", go);
  go();
  return box;
}
async function pageWert(sym, v) {
  const d = await load(`company?sym=${encodeURIComponent(sym)}&budget=${state.budget}&lev=${+state.lev}`), box = h("div"), quick = h("div"), news = h("div");
  const paint = async (r) => {
    state.priceRange = r;
    const p = await api(`price?sym=${encodeURIComponent(sym)}&days=${[...RANGES, YEAR].find((x) => x[0] === r)[2]}`), v = p.vals;
    if (state.priceRange !== r) return;
    box.replaceChildren(h("div.delta." + tone(v.at(-1) - v[0]), null, pct(v.at(-1) / v[0] - 1), h("span.small.dim", null, ` seit ${when(p.ts[0])}`)), lineChart(p.ts, [{ name: "Kurs", vals: v, color: "var(--accent)", area: true }], { height: 170, bare: true, base: v[0] }));
    quick.replaceChildren(chips([...RANGES.slice(0, 4), YEAR, RANGES[4]].map((x) => [x[0], x[1]]), r, (x) => paint(x).catch((e) => toast(e.message)), true));
  };
  v.title = d.kind.replace("Aktien-", "");
  await paint(state.priceRange || "6m");
  if (v !== view) throw new Left();
  api("news?sym=" + encodeURIComponent(sym)).then((list) => list.length && news.replaceChildren(h("section.card", null, h("h2", null, "Nachrichten"), list.map((x) => h("a.line", { href: x.link, target: "_blank", rel: "noopener noreferrer" }, h("div.grow", null, h("div", null, x.title), h("div.small.dim", null, `${x.source}, ${when(x.ts, true)}`))))))).catch(() => {});
  const stat = (k, v, c) => h("div", null, h("dt", null, k), h("dd", { class: c || "" }, v));
  return [h("div.stack.narrow", null,
    h("section.card.lead", null, h("div.firm", null, badge(d), h("div", { style: "min-width:0" }, h("h2.cut", null, d.name), h("div.small.dim", null, `${d.kind} · ${d.sym}`))), h("div.big", null, eur(d.px)), box, quick),
    d.text && h("section.card", null, h("h2", null, "Kurz erklärt"), h("p", null, d.text), d.site && h("a.more", { href: "https://" + d.site, target: "_blank", rel: "noopener noreferrer", style: "display:inline-block;margin-top:8px" }, d.site)),
    h("section.card", null, h("h2", null, "Kennzahlen"), h("dl.stats", null, stat(d.today ? "Heute" : `Am ${when(d.day_ts)}`, pct(d.day), tone(d.day)), stat("1 Monat", pct(d.month), tone(d.month)), stat("1 Jahr", pct(d.year), tone(d.year)), stat("Schwankung im Jahr", d.vol == null ? "–" : N0.format(d.vol * 100) + " %"), stat("Jahreshoch", eur(d.high)), stat("Jahrestief", eur(d.low)))),
    d.firm && foldCard(h("section", null, h("h2", null, "Firmenzahlen"), h("p.dim.small", { style: "margin-bottom:10px" }, `Jahresbericht zum ${when(d.firm.day)}, verglichen mit dem Kurs vom letzten Handelstag`), firmStats(d.firm, stat)), false, "firm"),
    d.idea && foldCard(h("section", null, h("h2", null, "Was die Top 10 hier tun"), ideaBody(d.idea)), false, "idea"),
    news,
    h("section.card", null, h("h2", null, "Diese Bots halten ihn"), d.holders.length ? [h("p.small.dim", null, `${d.holders.length} Bots mit ${eur(state.budget, 0)} Startbudget`), d.holders.slice(0, 8).map((x) => h("a.line", { href: botLink(x.vid) }, h("div.grow", null, h("div.cut", null, x.name, " ", tag(x)), h("div.small.dim", null, `Platz ${x.rank}, ${N0.format(x.weight * 100)} % seines Geldes`)), h("b." + tone(x.ret), null, pct(x.ret))))] : h("p.dim", null, `Gerade hält kein Bot mit ${eur(state.budget, 0)} Startbudget diesen Wert.`)))];
}
async function pageBot(vid, v) {
  const key = encodeURIComponent(vid), budget = state.budget, d = await load(`bot?vid=${key}&budget=${budget}&lev=${+state.lev}`);
  const st = d.stats;
  const stat = (k, v, c) => h("div", null, h("dt", null, k), h("dd", { class: c || "" }, v));
  const maxB = Math.max(...d.budgets.map((b) => Math.abs(b.ret)), 1e-9), neg = d.budgets.some((b) => b.ret < 0), pos = d.budgets.some((b) => b.ret > 0), zero = neg && pos ? 50 : neg ? 100 : 0, span = neg && pos ? 50 : 100;
  const rows = h("tbody"), more = h("button.btn", { type: "button", style: "margin-top:14px" }, "Weitere laden");
  const addTrades = (list) => rows.append(...list.map((x) => h("tr", null, h("td.trade", null, h("b." + (x.side === "B" ? "up" : "down"), null, x.side === "B" ? "Kauf " : x.reason === "knockout" ? "Knock-out " : x.reason === "gone" ? "Ausgebucht " : "Verkauf "), valName(x), x.live && h("span.tag", { style: "margin-left:7px" }, "Live"), h("div.small.dim", null, when(x.ts, true))),
    h("td.num.desk", null, QTY.format(x.qty)), h("td.num.desk", null, eur(x.px)), h("td.num", null, eur(x.qty * x.px)), h("td.num." + tone(x.pnl), null, x.pnl == null ? "" : sgn(x.pnl)))));
  // Die Historie folgt dem Zeitraum im Graphen
  const caption = h("p.small.dim", { style: "margin:-8px 0 8px" }), table = h("div.scroll", null, h("table", null, h("thead", null, h("tr", null, h("th", null, "Trade"), ["Stück", "Kurs"].map((x) => h("th.num.desk", null, x)), ["Betrag", "Gewinn"].map((x) => h("th.num", null, x)))), rows));
  let seen = 0, where = "", turn = 0;
  more.hidden = true;
  const page = async (fresh) => {
    const my = fresh ? ++turn : turn, n = await api(`trades?vid=${key}&budget=${budget}&offset=${fresh ? 0 : seen}${where}`);
    if (my !== turn) return;
    if (fresh) { rows.replaceChildren(); seen = 0; }
    addTrades(n.rows);
    seen += n.rows.length;
    more.hidden = seen >= n.total || !n.rows.length;
    table.hidden = !n.total;
    return n.total;
  };
  const showTrades = async (w, narrowed) => {
    where = `&from=${w.from}${w.to ? "&to=" + w.to : ""}`;
    try {
      const total = await page(true);
      if (total != null) caption.textContent = narrowed ? `${total} Trades vom ${when(w.from || d.ts[0])} bis ${w.to ? when(w.to) : "heute"}, wie im Graphen gewählt` : total ? `${total} Trades` : "Noch keine Trades. Der Bot wartet auf sein erstes Signal.";
    } catch (e) { toast(e.message); }
  };
  more.onclick = act(() => page(false));
  const post = (path, body, msg) => act(async () => { await api(path, body); toast(msg); await draw(); });
  if (calm()) v.slot = [d.cat !== "Vergleich" && bell(vid, d.budget, d.alert, d.name), heart(vid, d.fav, d.name)].filter(Boolean);
  const place = d.cat === "Vergleich" ? "Vergleichswert" : `Platz ${d.rank.rank} von ${d.field}`;
  const graph = (height) => explorer({ vid, name: calm() ? "Bot" : "Dieser Bot", ts: d.ts, eq: d.eq, bench: d.bench, live: d.live_from, budget: d.budget, height, full: true }, showTrades);
  const x = {
    article: articleCard(vid, budget, d.desc), risk: riskCard(d.profile),
    actions: h("div.actions", null, h("button.btn", { type: "button", onclick: post("pause", { vid, budget: state.budget, on: !d.paused }, d.paused ? "Bot läuft weiter" : "Bot pausiert") }, d.paused ? "Fortsetzen" : "Pausieren"),
        h("button.btn", { type: "button", onclick: ask("Wirklich neu starten?", post("reset", { vid, budget: state.budget }, "Bot startet mit frischem Geld")) }, "Zurücksetzen"),
        h("button.btn", { type: "button", onclick: () => { state.draft = { family: d.fkey, params: { ...d.params }, lev: d.lev }; visit("#/settings"); } }, "Als Vorlage"),
        d.custom && h("button.btn.bad", { type: "button", onclick: ask("Wirklich löschen?", act(async () => { await api("variant-delete", { vid }); toast("Variante gelöscht"); if (v === view) visit("#/charts", true); })) }, "Löschen")),
    held: h("section.block", { style: "margin-top:32px" }, h("h2", null, "Portfolio heute"),
          d.held.length ? h("div.scroll", null, h("table", null, h("thead", null, h("tr", null, h("th", null, "Wert"), h("th.num.desk", null, "Stück"), h("th.num.desk", null, "Einstand"), h("th.num", null, "Kurswert"), h("th.num", null, "Gewinn"))),
            h("tbody", null, d.held.map((x) => h("tr", null, h("td.trade", null, h("b", null, valName(x)), h("div.small.dim", null, `${N0.format(x.weight * 100)} % Anteil`)), h("td.num.desk", null, QTY.format(x.qty)), h("td.num.desk", null, eur(x.avg)), h("td.num", null, eur(x.value)), h("td.num." + tone(x.pnl), null, sgn(x.pnl), h("div.small", null, pct(x.pnl_pct))))),
              h("tr", null, h("td.dim", null, d.cash < 0 ? "Kredit für den Hebel" : "Bargeld"), h("td.desk"), h("td.desk"), h("td.num", null, eur(d.cash)), h("td"))))) : h("div.empty", null, `Gerade keine Position. ${eur(d.cash)} liegen bereit.`)),
    trades: h("section.block", { style: "margin-top:34px" }, h("h2", null, "Trading-Historie"), caption, table, more),
    watch: (d.orders.length > 0 || d.watch.length > 0) && h("section.card.panel", null, h("h2", null, "Im Blick"), insight(d)),
    stats: h("section.card", null, h("h2", null, "Kennzahlen"), h("dl.stats", null, stat("Rendite gesamt", pct(st.ret), tone(st.ret)), d.rank.luck && stat("Zufall im selben Zeitraum", `${pct(d.rank.luck[0])} bis ${pct(d.rank.luck[1])}`), stat("Seit Live-Start", pct(st.live), tone(st.live)), stat("Größter Rückgang", pct(st.drawdown)), stat("Rendite je Risiko", st.sharpe == null ? "–" : N2.format(st.sharpe)),
          stat("Trefferquote", st.win == null ? "–" : N0.format(st.win * 100) + " %"), stat("Trades", N0.format(st.trades)), stat("Gebühren", eur(st.fees)), stat("Bester Tag", pct(st.best_day)))),
    budgets: h("section.card", null, h("h2", null, "Rendite je Startbudget"), d.budgets.map((b) => { const w = Math.abs(b.ret) / maxB * span; return h("button.bbar" + (b.budget === state.budget ? ".on" : ""), { type: "button", onclick: () => { save("budget", b.budget); draw(); } }, h("span", null, kilo(b.budget)), h("span.track", null, h("i", { style: `width:${w}%;left:${b.ret >= 0 ? zero : zero - w}%;background:var(--${b.ret >= 0 ? "accent" : "down"});border-radius:${b.ret >= 0 ? "0 4px 4px 0" : "4px 0 0 4px"}` })), h("span.num", null, pct(b.ret))); })),
    about: h("section.card", null, h("h2", null, d.family), h("p.dim", { style: "margin-bottom:8px" }, d.desc), Object.entries(d.params).map(([k, v]) => h("div.line", null, h("div.grow.dim", null, d.labels[k]), h("b", null, option(k, v)))), h("div.line", null, h("div.grow.dim", null, "Entscheidet"), h("b", null, d.tf === "h" ? "stündlich" : "täglich"))),
  };
  if (calm()) return [h("div.stack", null,
    h("section.card.lead", null, h("div.lead-top", null, budgetPick(), h("span.chip", null, place)), h("div.who", null, h("span.cut", null, d.name), tag(d), d.paused && h("span.tag", null, "Pausiert")), graph(165)),
    x.article, x.risk, foldCard(x.held, true), x.watch && foldCard(x.watch), foldCard(x.trades, true), foldCard(x.stats), foldCard(x.budgets), foldCard(x.about, false, "about"),
    foldCard(h("section", null, h("h2", null, "Bot verwalten"), x.actions)))];
  return [
    h("div", { style: "margin-bottom:12px" }, h("a.more", { href: "#/charts" }, "Zu den Charts")),
    h("div.head", { style: "margin-bottom:12px" }, h("h1.name-row", { style: "flex-wrap:wrap" }, d.name, tag(d), d.paused && h("span.tag", null, "Pausiert"), d.cat !== "Vergleich" && bell(vid, d.budget, d.alert, d.name), heart(vid, d.fav, d.name)),
      x.actions),
    h("div.bar-row", null, budgetChips()),
    h("div.cols", { style: "margin-bottom:34px" },
      h("div", { style: "min-width:0" }, h("div.dim", null, place), h("div.big", null, eur(d.equity)), graph(310),
        x.held,
        x.trades),
      h("div.stack", null,
        x.article, x.risk,
        x.watch,         x.stats,         x.budgets,         x.about)),
  ];
}
/** Zweites Antippen bestätigt, ohne Browserdialog */
function ask(text, fn) {
  let armed;
  return (e) => {
    const b = e.currentTarget;
    if (armed) { clearTimeout(armed); armed = null; b.textContent = b.dataset.old; return fn(e); }
    b.dataset.old = b.textContent;
    b.textContent = text;
    armed = setTimeout(() => { armed = null; b.textContent = b.dataset.old; }, 4000);
  };
}

async function pageMarket() {
  const rows = await load("markets"), body = h("tbody");
  let sort = "day", dir = -1;
  const cols = [["name", "Wert"], ["px", "Kurs"], ["day", "Tag"], ["month", "1 Monat"], ["year", "1 Jahr"], ["holders", "Strategien"]];
  let needle = "";
  const fill = () => body.replaceChildren(...rows.filter((x) => (x.name + " " + x.sym + " " + x.kind).toLowerCase().includes(needle)).sort((a, b) => dir * (sort === "name" ? b.name.localeCompare(a.name) : (a[sort] ?? -1e9) - (b[sort] ?? -1e9))).map((x) => h("tr", null, h("td", null, h("a.name-row", { href: valLink(x.sym) }, badge(x), h("span", null, h("b.wrap", null, x.name), h("div.small.dim", null, x.kind)))), h("td.num", null, eur(x.px)), h("td.num." + tone(x.day), null, pct(x.day)), h("td.num." + tone(x.month), null, pct(x.month)), h("td.num." + tone(x.year), null, pct(x.year)), h("td.num", { title: "Strategien, die diesen Wert gerade halten" }, `${x.holders} von ${x.bots}`), h("td.desk", null, spark(x.spark.filter((v) => v != null))))));
  fill();
  return [h("div.head", null, h("h1", null, "Märkte"), h("input", { type: "search", placeholder: "Suchen", "aria-label": "Werte suchen", oninput: (e) => { needle = e.target.value.trim().toLowerCase(); fill(); } })), h("div.scroll", null, h("table", null, h("thead", null, h("tr", null, cols.map(([k, t], i) => h("th" + (i ? ".num" : ""), null, h("button", { type: "button", style: "font-weight:600", onclick: () => { dir = sort === k ? -dir : -1; sort = k; fill(); } }, t))), h("th.desk"))), body))];
}

// ---------------------------------------------------------------- Mitteilungen
/* Web Push braucht HTTPS, auf dem iPhone außerdem die App vom Home-Bildschirm.
   Welche Bots melden, liegt auf dem Server. Ob dieses Gerät etwas bekommt, entscheidet seine Anmeldung. */
const canPush = isSecureContext && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const worker = canPush ? navigator.serviceWorker.register("/sw.js") : null;
worker?.catch(() => {});
const device = {
  sub: async () => (canPush ? (await worker).pushManager.getSubscription() : null),
  async on() {
    // Die Frage muss direkt aus dem Antippen kommen, sonst zeigt iOS sie nicht
    if (await Notification.requestPermission() !== "granted") throw new Error("Mitteilungen sind für diese App gesperrt. Erlaube sie in den Einstellungen des Handys.");
    await device.sign((await api("settings")).push_key);
    localStorage.push = "1";
  },
  async sign(key) {
    const reg = await worker, want = Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
    await navigator.serviceWorker.ready;
    let sub = await reg.pushManager.getSubscription();
    const old = sub && new Uint8Array(sub.options.applicationServerKey || []);
    if (sub && (old.length !== want.length || old.some((x, i) => x !== want[i]))) { await sub.unsubscribe(); sub = null; } // Server neu aufgesetzt
    sub ??= await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: want });
    await api("push-device", { on: true, sub: sub.toJSON() });
  },
  async off() {
    const sub = await device.sub();
    localStorage.push = "0";
    if (!sub) return;
    await api("push-device", { on: false, endpoint: sub.endpoint });
    await sub.unsubscribe();
  },
  /** Beim Start: Anmeldungen laufen still ab, deshalb erneuern */
  async renew() {
    if (canPush && localStorage.push === "1" && Notification.permission === "granted") await device.sign((await api("settings")).push_key);
  },
};
/** Glocke: Käufe und Verkäufe dieses Bots mit diesem Startbudget melden */
function bell(vid, budget, on, name) {
  const b = h("button.heart.bell" + (on ? ".on" : ""), { type: "button", "aria-pressed": String(on), "aria-label": `Mitteilungen für ${name} mit ${kilo(budget)}` }, icon("bell"));
  b.onclick = act(async () => {
    let blocked;
    if (!on && canPush && Notification.permission !== "denied" && localStorage.push !== "0" && !await device.sub()) await device.on().catch((e) => (blocked = e.message));
    await api("alert", { vid, budget, on: !on });
    on = !on;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", String(on));
    toast(!on ? "Keine Mitteilungen mehr für diesen Bot" : blocked || (await device.sub() ? `Käufe und Verkäufe mit ${kilo(budget)} kommen als Mitteilung` : "Ausgewählt. Schalte Mitteilungen für dieses Gerät noch in den Einstellungen ein."));
  });
  return b;
}
async function pushCard(c) {
  const sub = await device.sub().catch(() => null), ios = /iPhone|iPad/.test(navigator.userAgent);
  const test = h("button.btn", { type: "button", disabled: !sub, onclick: act(async () => { await api("push-test", {}); toast("Testmitteilung gesendet"); }) }, "Test senden");
  const sw = h("input", { type: "checkbox", role: "switch", checked: Boolean(sub), "aria-label": "Mitteilungen auf diesem Gerät", onchange: async (e) => {
    const box = e.target, want = box.checked;
    box.disabled = true;
    try { await (want ? device.on() : device.off()); toast(want ? "Dieses Gerät bekommt jetzt Mitteilungen" : "Keine Mitteilungen mehr auf diesem Gerät"); }
    catch (x) { box.checked = !want; toast(x.message); }
    box.disabled = false;
    test.disabled = !box.checked;
  } });
  const setup = !isSecureContext ? h("div", { style: "display:grid;gap:8px;margin-top:10px" }, h("p.small", null, "Mitteilungen gehen nur über eine HTTPS-Adresse. Führe dafür einmal auf dem Server aus:"), h("p.small", null, h("code", null, "cd ~/sim_broker && sudo bash https.sh")),
      h("p.small.dim", null, "Das Skript zeigt dir die neue Adresse. Öffne sie in Safari, füge sie über Teilen zum Home-Bildschirm hinzu und schalte hier die Mitteilungen ein."))
    : !canPush ? h("p.small", { style: "margin-top:10px" }, ios ? "Füge die Seite in Safari über Teilen zum Home-Bildschirm hinzu und öffne sie von dort. Erst dann erlaubt das iPhone Mitteilungen." : "Dieser Browser unterstützt keine Mitteilungen.")
    : [h("div.field", null, h("label", null, "Auf diesem Gerät"), h("label.switch", null, sw)), h("div.actions", { style: "margin:6px 0 4px" }, test)];
  const bots = c.alerts.map((x) => {
    const budget = x.budget ?? state.budget;
    return h("div.line", null, h("a.grow", { href: botLink(x.vid) }, h("div.name-row", null, h("span.cut", null, x.name), tag(x)), h("div.small.dim", null, kilo(budget))),
      h("label.switch", null, h("input", { type: "checkbox", role: "switch", checked: x.budget != null, "aria-label": `${x.name} mit ${kilo(budget)}`, onchange: async (e) => {
        const box = e.target;
        try { await api("alert", { vid: x.vid, budget, on: box.checked }); } catch (err) { box.checked = !box.checked; toast(err.message); }
      } })));
  });
  return h("section.card", { id: "mitteilungen" }, h("h2", null, "Mitteilungen aufs Handy"), h("p.dim.small", null, "Meldet Käufe und Verkäufe der gewählten Bots mit Preis und Rendite."), setup,
    h("h3", { style: "margin-top:16px" }, "Bots"), bots, h("p.dim.small", { style: "margin-top:8px" }, "Hier stehen auch deine Favoriten. Weitere Bots wählst du mit der Glocke auf ihrer Seite."));
}

const OPTIONS = { takt: { 1: "täglich", 5: "wöchentlich", 21: "monatlich" }, pool: { alle: "Aktien und große ETFs", aktien: "nur Aktien", etf: "große ETFs", rohstoffe: "nur Rohstoffe", breit: "alle ETFs, Anleihen und Rohstoffe" }, risiko: { 0: "nein", 1: "ja" } };
const option = (k, v) => OPTIONS[k]?.[v] ?? (typeof v === "number" ? QTY.format(v) : v);
async function pageSettings(_, v) {
  const c = await load("settings"), form = { months: c.months, fee: c.fee, spread: c.spread, rate: c.rate, off: [...c.off], extra: [...c.extra] };
  const field = (label, input, hint) => h("div.field", null, h("label", null, label), input, hint && h("div.hint", null, hint));
  const number = (k, step, max) => h("input", { type: "number", step: String(step), min: "0", max: String(max), value: String(form[k]), "aria-label": k, onchange: (e) => (form[k] = +e.target.value) });
  const mlabel = h("b"), setM = (v) => { form.months = +v; mlabel.textContent = v == 1 ? "1 Monat" : v + " Monate"; };
  setM(form.months);
  const apply = act(async () => { await api("settings", form); await api("rebuild", {}); toast("Alle Bots werden neu gerechnet"); if (v === view) visit("#/"); });
  // Eigene Variante
  const jump = Boolean(state.draft), draft = state.draft || { family: "momentum", params: {}, lev: 1 };
  state.draft = null;
  const grid = h("div.form-grid"), desc = h("p.dim.small");
  const names = Object.fromEntries([...c.universe, ...c.extra].map((x) => [x.sym, x.name]));
  const drawForm = () => {
    const f = c.families[draft.family];
    desc.textContent = f.desc;
    grid.replaceChildren(...Object.entries(f.params).map(([k, p]) => {
      const set = (e) => (draft.params[k] = e.target.value);
      let input;
      if (Array.isArray(p.rule)) {
        const [lo, hi, step] = p.rule;
        draft.params[k] ??= step >= 1 ? Math.round(lo + (hi - lo) * 0.3) : +(lo + (hi - lo) * 0.4).toFixed(2);
        input = h("input", { type: "number", min: String(lo), max: String(hi), step: String(step), value: String(draft.params[k]), oninput: set });
      } else {
        const opts = p.rule === "SYM" ? Object.entries(names).concat([["KORB", "Aktienkorb"]]) : p.rule.split("|").map((v) => [v, option(k, v)]);
        draft.params[k] ??= opts[0][0];
        input = h("select", { onchange: set }, opts.map(([v, t]) => h("option", { value: v, selected: String(draft.params[k]) === v }, t)));
      }
      return h("label", null, p.label + (Array.isArray(p.rule) ? ` (${QTY.format(p.rule[0])} bis ${QTY.format(p.rule[1])})` : ""), input);
    }), h("label", null, "Hebel", h("select", { onchange: (e) => (draft.lev = +e.target.value) }, [1, 2, 3].map((x) => h("option", { value: String(x), selected: x === draft.lev }, x === 1 ? "ohne" : x + "×")))));
  };
  drawForm();
  // Speicher
  const mb = (x) => (x > 1e9 ? N1.format(x / 1e9) + " GB" : N0.format(x / 1e6) + " MB");
  const path = h("input.wide", { type: "text", value: c.storage.default ? "" : c.storage.path, placeholder: "/mnt/hdd/sim-broker", autocapitalize: "off", autocorrect: "off", spellcheck: "false", "aria-label": "Neuer Speicherort" });
  const moveTo = (p) => act(async () => { await api("storage", { path: p() }); toast("Daten sind umgezogen"); await draw(); });
  // Werte
  const sym = h("input", { type: "text", placeholder: "Kürzel, z. B. BAYN.DE", "aria-label": "Yahoo-Kürzel" }), sname = h("input", { type: "text", placeholder: "Name", "aria-label": "Name" });
  const kind = h("select", { "aria-label": "Art" }, [["stock", "Aktie"], ["etf", "ETF"], ["safe", "Sicherer Hafen"], ["raw", "Rohstoff"]].map(([v, t]) => h("option", { value: v }, t)));
  let needle = "";
  // Heißt der Wert bei Yahoo ganz anders, ist vielleicht das Kürzel falsch
  const words = (t) => t.toLowerCase().normalize("NFD").replace(/[^a-z0-9 ]/g, " ").split(" ").filter((w) => w.length > 2);
  const odd = (x) => x.kind === "stock" && x.title && words(x.name).length && !words(x.name).some((w) => words(x.title).some((q) => q.startsWith(w) || w.startsWith(q)));
  const symRow = (x) => {
    const own = form.extra.includes(x), bad = c.errors[x.sym];
    return h("div.line", null, h("div.grow", null, h("div.cut", null, x.name), h("div.small.cut." + (bad ? "down" : "dim"), { title: bad || x.title || "" }, bad ? bad : odd(x) ? `${x.sym}, bei Yahoo: ${x.title}` : x.sym)),
      own ? h("button.more", { type: "button", onclick: () => { form.extra = form.extra.filter((e) => e !== x); fillSyms(); } }, "Entfernen")
        : x.sym === "EUNL.DE" ? h("span.small.dim", null, "Maßstab") : toggle("", !form.off.includes(x.sym), (on) => { form.off = on ? form.off.filter((q) => q !== x.sym) : [...form.off, x.sym]; }));
  };
  const list = h("div"), fillSyms = () => {
    const groups = {};
    if (form.extra.length) groups["Eigene Werte"] = form.extra;
    c.universe.forEach((x) => (groups[x.region] ??= []).push(x));
    const hit = (x) => (x.name + " " + x.sym).toLowerCase().includes(needle);
    const open = new Set([...list.querySelectorAll("details[open]")].map((d) => d.dataset.name));
    list.replaceChildren(...Object.entries(groups).map(([g, xs]) => [g, xs.filter(hit), xs]).filter(([, xs]) => xs.length).map(([g, xs, all]) => {
      const bad = all.filter((x) => c.errors[x.sym]).length;
      return h("details", { "data-name": g, open: Boolean(needle) || open.has(g) }, h("summary", null, h("b", null, g), h("span.dim", null, ` ${all.length} Werte${bad ? `, ${bad} ohne Kurse` : ""}`)), h("div.syms", null, xs.map(symRow)));
    }));
  };
  fillSyms();
  const seek = h("input.wide", { type: "search", placeholder: "Werte suchen", "aria-label": "Werte suchen", oninput: (e) => { needle = e.target.value.trim().toLowerCase(); if (!needle) list.replaceChildren(); fillSyms(); } });
  const cards = [
    h("section.card", null, h("h2", null, "Rückrechnung und Kosten"),
      field("Zurückrechnen", mlabel), h("input", { type: "range", min: "1", max: "23", value: String(form.months), "aria-label": "Monate zurückrechnen", oninput: (e) => setM(e.target.value) }),
      field("Gebühr je Trade in Euro", number("fee", 0.5, 50), "Trade Republic nimmt 1 Euro."),
      field("Spanne zwischen Kauf- und Verkaufskurs", number("spread", 0.5, 20), "1 heißt normal, 2 rechnet doppelt so teuer."),
      field("Kreditzins für Hebel in % im Jahr", number("rate", 0.5, 30)),
      h("p.small.dim", { style: "margin:10px 0 12px" }, "Beim Neurechnen beginnen alle Bots von vorn. Die bisherigen Live-Ergebnisse werden dabei ersetzt.", c.live_since ? ` Letzte verarbeitete Kerze: ${when(c.live_since, true)}.` : ""),
      h("button.btn.main", { type: "button", onclick: ask("Wirklich alles neu rechnen?", apply) }, "Speichern und neu rechnen")),
    h("section.card", { id: "variante" }, h("h2", null, "Eigene Variante"), h("select.wide", { "aria-label": "Strategie", onchange: (e) => { draft.family = e.target.value; draft.params = {}; drawForm(); } }, Object.entries(c.families).map(([k, f]) => h("option", { value: k, selected: k === draft.family }, f.name))), h("div", { style: "height:10px" }), desc, grid,
      h("button.btn.main", { type: "button", onclick: act(async () => { const r = await api("variant", draft); toast("Variante wird zurückgerechnet"); state.await = r.vid; state.awaitFrom = status.version; tick(); }) }, "Mit allen Budgets starten"),
      c.custom.length > 0 && h("div", { style: "margin-top:16px" }, h("h3", null, "Deine Varianten"), c.custom.map((x) => h("a.line", { href: botLink(x.vid) }, h("div.grow.name-row", null, x.name, tag(x)))))),
    await pushCard(c),
    h("section.card", null, h("h2", null, "Speicherort"), h("div.line", null, h("div.grow", null, h("div.cut", null, c.storage.path), h("div.small.dim", null, `${mb(c.storage.bytes)} belegt, ${mb(c.storage.free)} frei`))),
      h("p.dim.small", { style: "margin:4px 0 10px" }, "Kurse, Verläufe und Trades auf eine andere Platte verschieben. Das Original wird erst gelöscht, wenn die Kopie geprüft ist."), path,
      h("div.actions", { style: "margin-top:12px" }, h("button.btn.main", { type: "button", onclick: moveTo(() => path.value.trim()) }, "Daten verschieben"), !c.storage.default && h("button.btn", { type: "button", onclick: moveTo(() => "") }, "Zurück zum Standard"))),
    h("section.card", null, h("h2", null, "Aktien, ETFs und Rohstoffe"), h("p.dim.small", { style: "margin-bottom:6px" }, "Änderungen gelten nach dem Neurechnen. Eigene Werte brauchen das Yahoo-Kürzel einer Notierung in Euro."), seek, list,
      h("div.actions", { style: "margin:14px 0" }, sym, sname, kind, h("button.btn", { type: "button", onclick: () => { const v = sym.value.trim().toUpperCase(); if (!v) return toast("Bitte ein Kürzel eingeben"); form.extra.push({ sym: v, name: sname.value.trim() || v, kind: kind.value }); sym.value = sname.value = ""; fillSyms(); } }, "Hinzufügen")),
      h("button.btn.main", { type: "button", onclick: ask("Wirklich alles neu rechnen?", apply) }, "Speichern und neu rechnen"))];
  const look = h("section.card", null, h("h2", null, "Darstellung"), field("Heller Modus", toggle("", document.documentElement.dataset.theme === "light", (on) => { localStorage.theme = document.documentElement.dataset.theme = on ? "light" : "dark"; themeColor(); })), field("Hebel-Bots anzeigen", toggle("", state.lev, setLev)));
  look.append(field("Neues Handy-Design", toggle("", document.documentElement.dataset.design === "neu", (on) => { localStorage.design = document.documentElement.dataset.design = on ? "neu" : "alt"; themeColor(); draw(); }), "Aus zeigt auf dem iPhone wieder die bisherige Ansicht."));
  const asof = h("p.small.dim", null, `${status.asof ? `Kurse von ${when(status.asof, true)}. ` : ""}${status.phase === "ok" && status.text !== "Aktuell" ? status.text : ""}`);
  if (calm()) return [h("div.settings", null, foldCard(look, true), cards.map((x) => foldCard(x, x.id === "variante" && jump)), asof)];
  return [h("div.head", null, h("h1", null, "Einstellungen")), h("div.settings", null, cards, look, asof)];
}

// ---------------------------------------------------------------- Ablauf
const themeColor = () => $("meta[name=theme-color]").setAttribute("content", getComputedStyle(document.documentElement).getPropertyValue("--bg").trim());
let status = {}, touched = 0;
/* ---- Navigation ----
   Jeder Wechsel der Ansicht ist genau ein Eintrag im Verlauf, Pfeil und Wischen gehen also immer einen Schritt zurück.
   Eine Ansicht (view) besitzt Inhalt, Titel, Knöpfe oben und Reiter gemeinsam. Gezeigt wird immer eine ganze Ansicht, nie Teile von zweien.
   Der Verlauf wird nur mit pushState und replaceState geschrieben. location.replace taugt dafür nicht: Safari lässt dabei den alten history.state stehen. */
history.scrollRestoration = "manual";
const PARENT = { bot: "charts", wert: "markt" }; // Unterseite und ihr Reiter, falls man direkt auf ihr startet
const PAGES = { "": pageHome, ideen: pageIdeas, labs: pageLabs, charts: pageCharts, bot: pageBot, markt: pageMarket, wert: pageWert, settings: pageSettings };
const views = new Map();
let view = null, going = 0; // going: Zeitgeber, solange ein Schritt zurück aussteht
/** Beim Verlassen einer Ansicht bricht ihr Aufbau hier ab, damit er die neue nicht verändert */
class Left extends Error {}
const load = async (path) => { const v = view, d = await api(path); if (v !== view) throw new Left(); return d; };
const parse = (hash) => { const [, page = "", arg = ""] = hash.split("/"); return page in PAGES ? { page, arg, key: page + "/" + arg } : { page: "", arg: "", key: "/" }; };
/** Alles, was die Anzeige bestimmt. Beim Zurückgehen gelten wieder die Filter, mit denen die Seite verlassen wurde. */
const filters = () => { const { budget, lev, home, busy, draft, await: a, awaitFrom, fine, ...rest } = state; return rest; };
const basis = () => [state.budget, state.lev, document.documentElement.dataset.design, narrow.matches].join();
const touching = () => Date.now() - touched < 5000; // Bei einer Wischgeste vom Rand meldet iOS das Loslassen nicht immer

function makeView(i, hash, from) {
  const at = parse(hash), tab = at.page in PARENT ? from ?? PARENT[at.page] : Object.values(HOME).includes(at.page) ? "" : at.page;
  const v = { ...at, i, tab, el: h("div.view", null, h("div.skeleton", { "aria-label": "Lädt" }, h("i"), h("i"), h("i"))), y: 0, at: 0, turn: 0, loading: false };
  v.title = at.page === "bot" ? "Bot" : at.page === "wert" ? "Aktie" : NAV.find((x) => x[0] === tab)[2];
  views.set(i, v);
  return v;
}
const entry = (v) => ({ i: v.i, tab: v.tab, key: v.key });
function frame(v) {
  document.querySelectorAll("#nav a").forEach((a) => { const on = a.dataset.page === v.tab; a.classList.toggle("on", on); on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); });
  $("#title").textContent = v.title;
  $("#back").hidden = !(v.page in PARENT);
  $("#slot").replaceChildren(...(v.slot || (["", "ideen", "labs", "charts"].includes(v.page) ? [levToggle()] : [])));
}
function show(v) {
  if (view) Object.assign(view, { y: scrollY, filters: filters(), turn: view.turn + 1, loading: false,
    sides: [...view.el.querySelectorAll(".carousel,.chips,.scroll")].filter((x) => x.scrollLeft).map((x) => [x, x.scrollLeft]) });
  view = v;
  clearTimeout(going);
  going = touched = 0;
  state.busy = false;
  if (v.filters) Object.assign(state, v.filters);
  $("#tip").hidden = true;
  main.classList.remove("busy");
  main.replaceChildren(v.el);
  v.sides?.forEach(([x, left]) => (x.scrollLeft = left)); // Kacheln und breite Tabellen springen beim Aushängen auf Anfang
  frame(v);
  scrollTo(0, v.y);
  if (!v.at) draw();
  else if (v.basis !== basis()) draw(); // anderes Startbudget oder Hebel: sichtbar neu laden
  else if (v.version !== status.version || Date.now() - v.at > 60000) setTimeout(() => v === view && draw(true), 400); // erst die Wischgeste ausklingen lassen
}
/** Ansicht öffnen. instead ersetzt den jetzigen Eintrag, statt einen neuen anzuhängen. */
function visit(hash, instead) {
  if (parse(hash).key === view.key) return;
  const i = view.i + (instead ? 0 : 1);
  for (const k of views.keys()) if (k >= i || k < i - 10) views.delete(k);
  const v = makeView(i, hash, view.tab);
  history[instead ? "replaceState" : "pushState"](entry(v), "", hash);
  show(v);
}
addEventListener("popstate", () => {
  const st = history.state, at = parse(location.hash);
  if (st?.key === at.key) {
    if (st.i === view.i && at.key === view.key) return;
    const v = views.get(st.i);
    show(v?.key === at.key ? v : makeView(st.i, location.hash, st.tab));
  } else if (at.key !== view.key) { // Adresse von Hand geändert
    const v = makeView(view.i + 1, location.hash, view.tab);
    history.replaceState(entry(v), "");
    show(v);
  }
});
function back() {
  if (going) return; // ein zweiter Tipp vor dem Wechsel darf keine zwei Schritte gehen
  const v = view, up = () => v === view && visit("#/" + PARENT[v.page], true);
  if (!v.i) return up();
  going = setTimeout(() => { going = 0; up(); }, 1000);
  history.back(); // iOS hat den Verlauf verworfen
}
/** Zeichnet die jetzige Ansicht neu. quiet: im Hintergrund, ohne Abdunkeln und nie mitten in einer Berührung */
async function draw(quiet) {
  quiet = quiet === true;
  const v = view, my = ++v.turn, first = !v.at, base = basis();
  const fill = (...kids) => v.el.replaceChildren(...kids.flat(9).filter(Boolean));
  v.loading = true;
  if (!quiet && !first) main.classList.add("busy");
  try {
    const jump = state.draft, kids = await PAGES[v.page](decodeURIComponent(v.arg), v);
    if (my !== v.turn || quiet && !first && (touching() || state.busy)) return;
    const y = scrollY;
    if (!first) { // Historie und Nachrichten kommen etwas später, bis dahin darf die Seite nicht zusammenfallen und springen
      v.el.style.minHeight = v.el.offsetHeight + "px";
      setTimeout(() => (v.el.style.minHeight = ""), 4000);
    }
    fill(...kids);
    if (calm()) v.el.querySelectorAll(".head h1, .head .switch, .head + .bar-row > .switch").forEach((x) => x.remove()); // steht schon in der Leiste
    $("#tip").hidden = true;
    Object.assign(v, { at: Date.now(), basis: base, version: status.version });
    frame(v);
    scrollTo(0, first ? v.y : y);
    if (v.page === "settings" && jump) $("#variante").scrollIntoView();
  } catch (e) {
    if (my !== v.turn || e instanceof Left) return;
    if (e.status === 503) fill(h("div.empty", null, h("h2", null, "Gleich geht es los"), h("p", { style: "margin-top:6px" }, "Beim ersten Start werden echte Kurse geladen und alle Bots zurückgerechnet. Das dauert ein paar Minuten.")));
    else if (e.status === 404 && v.page === "wert") fill(h("div.empty", null, "Für diesen Wert gibt es gerade keine Kurse."));
    else if (e.status === 404 && v.page === "bot") fill(h("div.empty", null, "Diesen Bot gibt es noch nicht oder nicht mehr. ", h("a.more", { href: "#/charts" }, "Zu den Charts")));
    else if (first) fill(h("div.empty", null, e instanceof TypeError ? "Keine Verbindung zum Server. Neuer Versuch läuft." : e.message));
    if (e.status === 503 || e.status === 404) v.at = 0;
  } finally { if (my === v.turn) { v.loading = false; main.classList.remove("busy"); } }
}
let timer;
async function tick() {
  clearTimeout(timer);
  let busy = false;
  try {
    const st = await api("status"), was = status;
    status = st;
    busy = !["ok"].includes(st.phase);
    const b = $("#banner");
    b.hidden = !busy;
    b.className = st.phase === "error" ? "err" : "";
    if (busy) b.replaceChildren(st.text, st.phase === "error" ? "" : h("div.bar", null, h("i", { style: `width:${st.pct}%` })));
    $("#nav .state").replaceChildren(h("span.dot" + (st.open ? ".live" : "")), st.open ? "Börse offen" : "Börse geschlossen", st.asof ? h("div", null, "Kurse von " + when(st.asof, true)) : "");
    if (state.await && !busy && state.awaitFrom !== st.version) {
      const link = botLink(state.await);
      state.await = null;
      if (view.page === "settings") visit(link); else toast("Deine Variante ist fertig gerechnet");
    } else if (!state.busy && !touching() && !view.loading && view.page !== "settings" && (was.version !== undefined && was.version !== st.version || was.ready !== st.ready && was.ready !== undefined || !view.at && st.ready || st.open && Date.now() - view.at > 60000)) draw(true);
    else if (view.page === "settings" && !view.at && !view.loading) draw();
  } catch { busy = true; }
  timer = setTimeout(tick, busy ? 2000 : 10000);
}
$("#nav").append(h("div.brand", null, "Sim-Broker"), ...NAV.map(([p, i, t]) => h("a", { href: "#/" + p, "data-page": p }, icon(i), h("span", null, t))), h("div.state"));
themeColor();
$("#back").onclick = back;
document.addEventListener("click", (e) => {
  const a = e.target.closest('a[href^="#/"]');
  if (!a || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey) return;
  e.preventDefault();
  const own = a.closest("#nav") && a.dataset.page === view.tab && !(view.page in PARENT) && !view.arg;
  if (own) scrollTo({ top: 0, behavior: "smooth" }); // der Reiter, auf dem man schon ist
  else visit(a.dataset.page === "" ? homeLink() : a.getAttribute("href"));
});
for (const t of ["touchstart", "touchmove"]) document.addEventListener(t, () => { touched = Date.now(); }, { passive: true, capture: true });
for (const t of ["touchend", "touchcancel"]) document.addEventListener(t, (e) => { if (!e.touches.length) touched = 0; }, { passive: true, capture: true });
narrow.addEventListener("change", () => draw());
document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });
/** Aus einer Mitteilung zum Bot, gleich mit dem passenden Startbudget */
const pickBudget = (b) => { if (BUDGETS.includes(+b)) save("budget", +b); };
if (canPush) navigator.serviceWorker.addEventListener("message", ({ data }) => {
  if (!data?.vid) return;
  pickBudget(data.budget);
  parse(botLink(data.vid)).key === view.key ? draw() : visit(botLink(data.vid));
});
if (location.search) {
  pickBudget(new URLSearchParams(location.search).get("budget"));
  history.replaceState(history.state, "", location.pathname + location.hash);
}
{
  const st = history.state, hash = location.hash.length > 2 ? location.hash : homeLink(), at = parse(hash);
  let v;
  if (st?.key === at.key) v = makeView(st.i, hash, st.tab); // neu geladen, der Verlauf besteht noch
  else if (at.page in PARENT) { // direkt auf einer Unterseite gestartet: den Reiter darunterlegen, damit auch Wischen dorthin führt
    const up = makeView(0, "#/" + PARENT[at.page]);
    history.replaceState(entry(up), "", "#/" + up.page);
    v = makeView(1, hash);
    history.pushState(entry(v), "", hash);
  } else { v = makeView(0, hash); history.replaceState(entry(v), "", hash); }
  show(v);
}
tick();
device.renew().catch(() => {});
