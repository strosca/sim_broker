"""Strategien als reine Funktionen über Kursmatrizen.

Jede Strategie liefert ein Signal(W, dec, power, note):
  W      Zielgewichte je Zeitpunkt und Wert (Summe höchstens 1)
  dec    Zeitpunkte, an denen der Bot tatsächlich entscheidet
  power  Signalstärke je Wert zum letzten Zeitpunkt, 0 bis 100
  note   kurze Begründung je Wert zum letzten Zeitpunkt
Zeile t darf nur Kurse bis einschließlich t benutzen (tests/test_strategies.py prüft das).
"""
from collections import namedtuple
from datetime import date

import numpy as np

from .market import REPORT_LAG
from .universe import BASKET

Signal = namedtuple("Signal", "W dec power note")


# ---------------------------------------------------------------- Indikatoren
def memo(fn):
    def wrap(m, tf, *args):
        key = (fn.__name__, tf, *args)
        if key not in m.cache:
            with np.errstate(all="ignore"):
                m.cache[key] = fn(m, tf, *args)
        return m.cache[key]
    return wrap


def close(m, tf):
    return m.dC if tf == "d" else m.C


def _window(a, n, f):
    """Gleitendes Fenster in Blöcken: np.std legt sonst eine Kopie von mehreren GB an."""
    out = np.full(a.shape, np.nan)
    if len(a) >= n:
        view = np.lib.stride_tricks.sliding_window_view(a, n, axis=0)
        block = max(1, 4_000_000 // (n * a.shape[1]))
        for i in range(0, len(view), block):
            out[n - 1 + i:n - 1 + i + block] = f(view[i:i + block], axis=-1)
    return out


@memo
def sma(m, tf, n):
    return _window(close(m, tf), n, np.mean)


@memo
def std(m, tf, n):
    return _window(close(m, tf), n, np.std)


@memo
def highest(m, tf, n):
    """Höchstes Hoch der n Kerzen VOR der aktuellen."""
    a = _window(m.dH if tf == "d" else m.H, n, np.max)
    return np.vstack([np.full((1, a.shape[1]), np.nan), a[:-1]])


@memo
def lowest(m, tf, n):
    a = _window(m.dL if tf == "d" else m.L, n, np.min)
    return np.vstack([np.full((1, a.shape[1]), np.nan), a[:-1]])


@memo
def ret(m, tf, n):
    c = close(m, tf)
    out = np.full(c.shape, np.nan)
    out[n:] = c[n:] / c[:-n] - 1
    return out


@memo
def vol(m, tf, n):
    """Annualisierte Schwankung."""
    c = close(m, tf)
    r = np.full(c.shape, np.nan)
    r[1:] = np.log(c[1:] / c[:-1])
    return _window(r, n, np.std) * np.sqrt(252 if tf == "d" else 252 * 9)


def _smooth(x, alpha):
    out = np.full(x.shape, np.nan)
    prev = np.full(x.shape[1], np.nan)
    for t in range(len(x)):
        prev = np.where(np.isnan(prev), x[t], np.where(np.isnan(x[t]), prev, prev + alpha * (x[t] - prev)))
        out[t] = prev
    return out


@memo
def ema(m, tf, n):
    return _smooth(close(m, tf), 2 / (n + 1))


@memo
def rsi(m, tf, n):
    c = close(m, tf)
    d = np.full(c.shape, np.nan)
    d[1:] = c[1:] - c[:-1]
    up, dn = _smooth(np.maximum(d, 0), 1 / n), _smooth(np.maximum(-d, 0), 1 / n)
    return 100 * up / np.maximum(up + dn, 1e-12)


@memo
def macd_hist(m, tf, fast, slow, sig):
    line = ema(m, tf, fast) - ema(m, tf, slow)
    return (line - _smooth(line, 2 / (sig + 1))) / close(m, tf)


# ---------------------------------------------------------------- Bausteine
def every(m, n):
    """Entscheidung alle n Handelstage: 1 täglich, 5 am Wochenanfang, 21 am Monatsanfang, 63 am Quartalsanfang."""
    d = m.days
    if n <= 1:
        return np.ones(len(d), bool)
    if n <= 5:
        key = np.array([(x - 1) // 7 for x in d])
    else:
        key = np.array([date.fromordinal(int(x)).year * 12 + date.fromordinal(int(x)).month - 1 for x in d]) // (1 if n <= 21 else 3)
    return np.concatenate([[True], key[1:] != key[:-1]])


def fill(W, dec):
    """Gewichte zwischen zwei Entscheidungen halten."""
    idx = np.where(dec, np.arange(len(W)), 0)
    return W[np.maximum.accumulate(idx)]


def top(score, ok, k, weight=None):
    """Je Zeile die k besten zulässigen Werte, gleich oder nach weight gewichtet."""
    s = np.where(ok & np.isfinite(score), score, -np.inf)
    order = np.argsort(-s, axis=1, kind="stable")[:, :k]
    pick = np.zeros(s.shape, bool)
    np.put_along_axis(pick, order, True, axis=1)
    pick &= np.isfinite(s)
    if weight is None:
        return pick / k
    w = np.where(pick & np.isfinite(weight), weight, 0)
    total = w.sum(1, keepdims=True)
    return np.divide(w, total, out=np.zeros_like(w), where=total > 0) * pick.sum(1, keepdims=True) / k


def slots(entry, leave, score, k):
    """Bis zu k gleich große Positionen, jede bis zu ihrem Ausstiegssignal gehalten."""
    T, N = entry.shape
    held = np.zeros(N, bool)
    H, dec = np.zeros((T, N), bool), np.zeros(T, bool)
    sc = np.where(np.isfinite(score), score, -np.inf)
    for t in range(T):
        now = held & ~leave[t]
        free = k - int(now.sum())
        if free > 0:
            c = np.flatnonzero(entry[t] & ~leave[t] & ~held)
            if len(c):
                now[c[np.argsort(-sc[t, c], kind="stable")[:free]]] = True
        dec[t] = (now != held).any()
        held = now
        H[t] = held
    return H / k, dec


def rank100(x, ok):
    """Letzte Zeile als Rang 0 bis 100."""
    s = np.where(ok & np.isfinite(x), x, np.nan)
    n = np.isfinite(s).sum()
    out = np.zeros(len(s))
    if n:
        out[np.argsort(np.where(np.isnan(s), -np.inf, s), kind="stable")] = np.arange(len(s))
        out = np.where(np.isfinite(s), (out - (len(s) - n) + 1) / n * 100, 0)
    return out


def scale100(x):
    return np.clip(np.nan_to_num(x, nan=0, posinf=0, neginf=0), 0, 100)


def notes(fmt, *cols):
    return ["" if any(not np.isfinite(v) for v in row) else fmt.format(*row).replace(".", ",") for row in zip(*cols)]


# ---------------------------------------------------------------- Strategien
def hold(m, p):
    N = len(m.syms)
    w = np.zeros(N)
    if p["wert"] in m.col:
        w[m.col[p["wert"]]] = 1
    elif p["wert"] == "KORB":
        ok = np.isin(m.syms, BASKET)
        w[ok] = 1 / max(1, ok.sum())
    dec = np.zeros(len(m.days), bool)
    r = ret(m, "d", 21)[-1]
    return Signal(np.tile(w, (len(m.days), 1)), dec, w / max(w.max(), 1e-9) * 100, notes("{:+.1f} % im Monat", r * 100))


def momentum(m, p):
    n, skip = p["tage"], p["pause"]
    c = m.dC
    r = np.full(c.shape, np.nan)
    if len(c) > n:
        r[n:] = c[n - skip:len(c) - skip] / c[:len(c) - n] - 1
    ok = m.pool(p["pool"]) & (r > 0)
    dec = every(m, p["takt"])
    w = 1 / vol(m, "d", 63) if p["risiko"] else None
    return Signal(fill(top(r, ok, p["top"], w), dec), dec, rank100(r[-1], ok[-1]),
                  notes("{:+.0f} % in " + str(n) + " Tagen", r[-1] * 100))


def dual(m, p):
    """Beste Aktien-ETFs, solange sie steigen und den Geldmarkt schlagen, sonst sicherer Hafen."""
    r = ret(m, "d", p["tage"])
    cash = r[:, m.col["XEON.DE"]][:, None] if "XEON.DE" in m.col else 0
    ok = m.pool("etf") & (r > np.maximum(np.nan_to_num(cash), 0))
    W = top(r, ok, p["top"])
    rest = 1 - W.sum(1)
    safe = m.kinds == "safe"
    W = W + top(r, safe & (r > -1), 1) * rest[:, None]
    dec = every(m, p["takt"])
    return Signal(fill(W, dec), dec, rank100(r[-1], np.isin(m.kinds, ["etf", "safe"])),
                  notes("{:+.1f} % in " + str(p["tage"]) + " Tagen", r[-1] * 100))


def trend(m, p):
    f, s = sma(m, "d", p["kurz"]), sma(m, "d", p["lang"])
    gap = f / s - 1
    ok = m.pool(p["pool"])
    W, dec = slots(ok & (gap > 0) & (m.dC > f), ~(ok & (gap > 0)), gap / vol(m, "d", 63), p["top"])
    return Signal(W, dec, np.where(ok[-1], scale100(50 + gap[-1] * 500), 0),
                  notes("Schnitt {:+.1f} % über dem langen", gap[-1] * 100))


def breakout(m, p):
    hi, lo = highest(m, "d", p["hoch"]), lowest(m, "d", p["tief"])
    c, ok = m.dC, m.pool(p["pool"])
    W, dec = slots(ok & (c > hi), ~(ok & (c >= lo)), ret(m, "d", 63) / vol(m, "d", 63), p["top"])
    dist = (c / hi - 1)[-1] * 100
    return Signal(W, dec, np.where(ok[-1], scale100(100 + dist * 5), 0), notes("{:+.1f} % zum Ausbruch", dist))


def rsi_dip(m, p):
    r, c, ok = rsi(m, "d", p["rsi"]), m.dC, m.pool(p["pool"])
    up = c > sma(m, "d", p["filter"])
    W, dec = slots(ok & up & (r < p["kauf"]), ~(ok & (r < p["verkauf"])), -r, p["top"])
    pw = np.where((ok & up)[-1], scale100(100 - (r[-1] - p["kauf"]) * 1.5), 0)
    return Signal(W, dec, pw, notes("RSI {:.0f}", r[-1]))


def bollinger(m, p):
    z = (m.dC - sma(m, "d", p["tage"])) / std(m, "d", p["tage"])
    ok, up = m.pool(p["pool"]), m.dC > sma(m, "d", 200)
    W, dec = slots(ok & up & (z < -p["breite"]), ~(ok & (z < 0)), -z, p["top"])
    pw = np.where((ok & up)[-1], scale100(100 - (z[-1] + p["breite"]) * 40), 0)
    return Signal(W, dec, pw, notes("{:+.1f} Standardabw.", z[-1]))


def macd(m, p):
    h = macd_hist(m, "d", p["kurz"], p["lang"], p["signal"])
    ok, up = m.pool(p["pool"]), m.dC > sma(m, "d", 100)
    prev = np.vstack([np.full((1, h.shape[1]), np.nan), h[:-1]])
    W, dec = slots(ok & up & (h > 0) & (prev <= 0), ~(ok & (h > 0)), ret(m, "d", 63), p["top"])
    return Signal(W, dec, np.where((ok & up)[-1], scale100(50 + h[-1] * 5000), 0), notes("MACD {:+.2f} %", h[-1] * 100))


def high52(m, p):
    x = m.dC / np.maximum(highest(m, "d", 251), m.dC)
    ok = m.pool(p["pool"]) & (x > 1 - p["abstand"] / 100)
    dec = every(m, p["takt"])
    return Signal(fill(top(x + ret(m, "d", 126) / 100, ok, p["top"]), dec), dec,
                  np.where(m.pool(p["pool"])[-1], scale100(100 + (x[-1] - 1) * 400), 0),
                  notes("{:.1f} % vom Jahreshoch", (x[-1] - 1) * 100))


def lowvol(m, p):
    v, r = vol(m, "d", p["tage"]), ret(m, "d", 126)
    ok = m.pool(p["pool"]) & (r > 0)
    dec = every(m, 21)
    return Signal(fill(top(-v, ok, p["top"], 1 / v), dec), dec, rank100(-v[-1], ok[-1]),
                  notes("Schwankung {:.0f} %", v[-1] * 100))


def _z(x, ok):
    x = np.where(ok & np.isfinite(x), x, np.nan)
    n = np.isfinite(x).sum(1, keepdims=True)
    mu = np.nansum(x, 1, keepdims=True) / np.maximum(n, 1)
    sd = np.sqrt(np.nansum((x - mu) ** 2, 1, keepdims=True) / np.maximum(n, 1))
    return np.clip((x - mu) / np.maximum(sd, 1e-12), -3, 3)


def factors(m, p):
    """Gewichtete Mischung aus Momentum, Trend, Ruhe und kurzfristigem Rücksetzer."""
    ok = m.pool(p["pool"])
    s = (p["w_momentum"] * _z(ret(m, "d", 126), ok) + p["w_trend"] * _z(m.dC / sma(m, "d", 200), ok)
         - p["w_ruhe"] * _z(vol(m, "d", 63), ok) - p["w_dip"] * _z(ret(m, "d", 5), ok))
    good = ok & (m.dC > sma(m, "d", 200))
    dec = every(m, p["takt"])
    return Signal(fill(top(s, good, p["top"]), dec), dec, rank100(s[-1], good[-1]), notes("Punktzahl {:+.1f}", s[-1]))


def month_turn(m, p):
    dom = np.array([date.fromordinal(int(d)).day for d in m.days])
    on = (dom >= p["ab"]) | (dom <= p["bis"])
    W = np.zeros(m.dC.shape)
    if p["wert"] in m.col:
        W[on, m.col[p["wert"]]] = 1
    dec = np.concatenate([[True], on[1:] != on[:-1]])
    return Signal(W, dec, W[-1] * 100, ["Monatswechsel" if x else "" for x in W[-1]])


def learner(m, p):
    """Ridge-Regression, die monatlich neu lernt, welche Merkmale die nächsten Tage tragen."""
    ok, h, c = m.pool(p["pool"]), p["horizont"], m.dC
    feats = [ret(m, "d", 5), ret(m, "d", 21), ret(m, "d", 63), ret(m, "d", 126), vol(m, "d", 21), vol(m, "d", 63),
             c / sma(m, "d", 50), c / sma(m, "d", 200), rsi(m, "d", 2), rsi(m, "d", 14), macd_hist(m, "d", 12, 26, 9)]
    X = np.stack([_z(f, ok) for f in feats], -1)
    y = np.full(c.shape, np.nan)
    y[:-h] = c[h:] / c[:-h] - 1
    y = _z(y, ok)
    good = np.isfinite(X).all(-1)
    train = good & np.isfinite(y)
    pred = np.full(c.shape, np.nan)
    beta, F = None, X.shape[-1]
    for t in range(260, len(c)):
        # Kalendermonat als Lernrhythmus, damit der Zeitpunkt nicht vom Datenanfang abhängt
        if beta is None or date.fromordinal(int(m.days[t])).month != date.fromordinal(int(m.days[t - 1])).month:
            a = max(0, t - p["gedaechtnis"])
            mask = train[a:t - h + 1]
            A, b = X[a:t - h + 1][mask], y[a:t - h + 1][mask]
            if len(b) > 200:
                beta = np.linalg.solve(A.T @ A + p["daempfung"] * len(b) * np.eye(F), A.T @ b)
        if beta is not None:
            pred[t] = np.where(good[t], np.nan_to_num(X[t]) @ beta, np.nan)
    use = ok & (pred > 0)
    dec = every(m, 5)
    return Signal(fill(top(pred, use, p["top"]), dec), dec, rank100(pred[-1], use[-1]), notes("Prognose {:+.2f}", pred[-1]))


# ---------------------------------------------------------------- Methoden aus Studien (Reiter Labs)
def _lagged(m, long, skip):
    """Rendite über long Tage, ohne die letzten skip Tage."""
    c, r = m.dC, np.full(m.dC.shape, np.nan)
    if len(c) > long:
        r[long:] = c[long - skip:len(c) - skip] / c[:len(c) - long] - 1
    return r


@memo
def _daily(m, tf):
    """Tagesrenditen der Werte und als Markt der Durchschnitt aller Aktien, die ein Bot damals kaufen durfte."""
    r = np.full(m.dC.shape, np.nan)
    r[1:] = np.log(m.dC[1:] / m.dC[:-1])
    r = np.where(np.isfinite(r), r, np.nan)
    s = np.where(m.pool("aktien"), r, np.nan)
    return r, np.nansum(s, 1) / np.maximum(np.isfinite(s).sum(1), 1)


def _sum(x, n):
    """Gleitende Summe über n Zeilen, NaN sobald eine fehlt."""
    out = np.full(x.shape, np.nan)
    if len(x) >= n:
        pad = lambda a: np.vstack([np.zeros((1, x.shape[1])), np.cumsum(a, 0)])
        c, k = pad(np.nan_to_num(x)), pad(np.isfinite(x).astype(float))
        out[n - 1:] = np.where(k[n:] - k[:-n] == n, c[n:] - c[:-n], np.nan)
    return out


@memo
def beta(m, tf, n):
    """Wie stark ein Wert mitgeht, wenn sich der Markt um 1 % bewegt, samt dem Anteil, der nicht am Markt hängt."""
    r, mk = _daily(m, "d")
    x = np.where(np.isfinite(r), mk[:, None], np.nan)
    sx, sy = _sum(x, n), _sum(r, n)
    b = (_sum(x * r, n) - sx * sy / n) / (_sum(x * x, n) - sx * sx / n)
    return b, (sy - b * sx) / n


def residual(m, p):
    """Blitz, Huij, Martens: Momentum nur aus dem Teil der Rendite, den der Markt nicht erklärt."""
    r, mk = _daily(m, "d")
    b, a = beta(m, "d", p["fenster"])
    x = np.where(np.isfinite(r), mk[:, None], np.nan)
    n = 231  # zwölf Monate ohne den letzten
    late = lambda z: np.vstack([np.full((21, z.shape[1]), np.nan), z[:-21]])[:len(z)]
    sy, sx, syy, sxx, sxy = (late(_sum(z, n)) for z in (r, x, r * r, x * x, x * r))
    e = sy - a * n - b * sx
    ee = syy + n * a * a + b * b * sxx - 2 * a * sy - 2 * b * sxy + 2 * a * b * sx
    s = e / np.sqrt(np.maximum(ee - e * e / n, 1e-12))
    ok = m.pool("aktien") & (s > 0)
    dec = every(m, 21)
    return Signal(fill(top(s, ok, p["top"]), dec), dec, rank100(s[-1], ok[-1]), notes("{:+.0f} % unabhängig vom Markt", e[-1] * 100))


def frog(m, p):
    """Da, Gurun, Warachka: Gewinner, die in vielen kleinen Schritten gestiegen sind."""
    r, past = _daily(m, "d")[0], _lagged(m, 252, 21)
    up = np.vstack([np.full((21, r.shape[1]), np.nan), _sum(np.where(np.isfinite(r), (r > 0).astype(float), np.nan), 231)[:-21]])[:len(r)] / 231
    ok = m.pool("aktien") & (past > 0)
    lead = top(past, ok, p["auswahl"]) > 0
    dec = every(m, 21)
    return Signal(fill(top(up, lead, p["top"]), dec), dec, rank100(up[-1], lead[-1]), notes("an {:.0f} % der Tage gestiegen", up[-1] * 100))


def steady(m, p):
    """Barroso, Santa-Clara: Momentum, das bei hoher eigener Schwankung weniger Geld einsetzt."""
    past = _lagged(m, 252, 21)
    ok = m.pool("aktien") & (past > 0)
    dec = every(m, 21)
    W = fill(top(past, ok, p["top"]), dec)
    g = np.zeros((len(W), 1))
    g[1:, 0] = (W[:-1] * np.nan_to_num(m.dC[1:] / m.dC[:-1] - 1)).sum(1)
    risk = _window(g, 126, np.std) * np.sqrt(252)
    use = np.minimum(1, p["ziel"] / 100 / np.where(risk > 0, risk, np.nan))
    W = fill(W * np.nan_to_num(use), dec)
    return Signal(W, dec, rank100(past[-1], ok[-1]), notes("{:+.0f} % in 12 Monaten", past[-1] * 100))


def calm_max(m, p):
    """Bali, Cakici, Whitelaw: einen Bogen um Aktien machen, die zuletzt einen großen Sprung hatten."""
    r = np.expm1(_daily(m, "d")[0])
    x = _window(r, 21, np.max)
    ok = m.pool("aktien")
    dec = every(m, 21)
    return Signal(fill(top(-x, ok, p["top"]), dec), dec, rank100(-x[-1], ok[-1]), notes("größter Sprung {:+.1f} %", x[-1] * 100))


def low_beta(m, p):
    """Frazzini, Pedersen: Aktien, die wenig am Markt hängen."""
    b = beta(m, "d", p["tage"])[0]
    ok = m.pool("aktien")
    dec = every(m, 21)
    return Signal(fill(top(-b, ok, p["top"]), dec), dec, rank100(-b[-1], ok[-1]), notes("Beta {:.2f}", b[-1]))


def reversal(m, p):
    """Jegadeesh: die Verlierer des letzten Monats."""
    r, ok = ret(m, "d", 21), m.pool("aktien")
    dec = every(m, 21)
    return Signal(fill(top(-r, ok, p["top"]), dec), dec, rank100(-r[-1], ok[-1]), notes("{:+.0f} % im Monat", r[-1] * 100))


def own_trend(m, p):
    """Moskowitz, Ooi, Pedersen: Jeder Markt wird nur mit seiner eigenen Vergangenheit verglichen."""
    r, s = ret(m, "d", p["tage"]), vol(m, "d", 63)
    ok = m.pool("breit") & (r > 0)
    dec = every(m, 21)
    return Signal(fill(top(r / s, ok, p["top"], 1 / s), dec), dec, rank100((r / s)[-1], ok[-1]), notes("{:+.0f} % in " + str(p["tage"]) + " Tagen", r[-1] * 100))


def _switch(m, p, share, note):
    """Ein ETF mit dem Anteil share, der Rest liegt im Geldmarkt."""
    W = np.zeros(m.dC.shape)
    if p["wert"] in m.col:
        x = np.nan_to_num(share(m.dC[:, [m.col[p["wert"]]]]))[:, 0]
        W[:, m.col[p["wert"]]] = x
        if "XEON.DE" in m.col and p["wert"] != "XEON.DE":
            W[:, m.col["XEON.DE"]] = np.where(np.isfinite(m.dC[:, m.col["XEON.DE"]]), 1 - x, 0)
    dec = every(m, 21)
    W = fill(W, dec)
    return Signal(W, dec, W[-1] * 100, ["" if w <= 0 else "Geldmarkt" if s == "XEON.DE" else note(w) for s, w in zip(m.syms, W[-1])])


def faber(m, p):
    """Faber: investiert, solange der Kurs über seinem Zehn-Monats-Schnitt liegt."""
    return _switch(m, p, lambda c: (c > _window(c, p["tage"], np.mean)).astype(float), lambda w: f"über dem {p['tage']}-Tage-Schnitt")


def vol_market(m, p):
    """Moreira, Muir: je stärker der Markt schwankt, desto weniger Geld steckt darin."""
    def share(c):
        r = np.full(c.shape, np.nan)
        r[1:] = np.log(c[1:] / c[:-1])
        return np.minimum(1, (p["ziel"] / 100) ** 2 / (_window(r, 21, np.var) * 252))
    return _switch(m, p, share, lambda w: f"{w * 100:.0f} % Anteil")


@memo
def figures(m, tf):
    """Kennzahlen je Tag und Aktie, so wie man sie damals kennen konnte: erst REPORT_LAG Tage nach dem Stichtag.

    Der Buchwert wird mit dem heutigen Kurs verglichen, darum ändert sich „günstig“ jeden Tag.
    """
    out = {k: np.full(m.dC.shape, np.nan) for k in ("buch", "gewinn", "roe", "gpa", "schulden")}
    num = lambda x: np.nan if x is None else x
    for j, rows in m.reports.items():
        c = m.dU[:, j]  # der Kurs von damals, nicht um spätere Dividenden gekürzt
        for day, pb, bps, roe, gpa, debt in rows:
            a = np.searchsorted(m.days, day + REPORT_LAG)
            k = np.searchsorted(m.days, day, "right") - 1
            if a >= len(c):
                break
            if pb and k >= 0:
                bp = c[k] / c[a:] / pb
            else:
                bp = num(bps) / c[a:]
            out["buch"][a:, j], out["gewinn"][a:, j] = bp, bp * num(roe)
            out["roe"][a:, j], out["gpa"][a:, j], out["schulden"][a:, j] = num(roe), num(gpa), num(debt)
            old = np.searchsorted(m.days, day + REPORT_LAG + 500)  # fehlt der Nachfolger, veraltet der Bericht
            for x in out.values():
                x[old:, j] = np.nan
    return out


def _place(x, ok):
    """Rang je Zeile von 0 (schlechtester) bis 1 (bester)."""
    s = np.where(ok & np.isfinite(x), x, np.inf)
    n = np.isfinite(s).sum(1, keepdims=True)
    r = np.argsort(np.argsort(s, axis=1, kind="stable"), axis=1, kind="stable") / np.maximum(n - 1, 1)
    return np.where(np.isfinite(s), r, np.nan)


@memo
def marks(m, tf):
    """Noten von 0 bis 1 für günstig, profitabel und stabil. Banken und Versicherer werden nur untereinander verglichen."""
    f, stock = figures(m, "d"), m.pool("aktien")
    trade = np.isfinite(f["gpa"])  # Finanzfirmen weisen keinen Bruttogewinn aus
    out = {k: np.full(m.dC.shape, np.nan) for k in ("guenstig", "gut", "stabil")}
    for bank, group in ((False, stock & trade), (True, stock & ~trade)):
        rank = lambda x: _place(x, group)
        good = rank(f["roe"]) if bank else (rank(f["gpa"]) + rank(f["roe"])) / 2
        for k, v in (("guenstig", (rank(f["buch"]) + rank(f["gewinn"])) / 2), ("gut", good), ("stabil", rank(-f["schulden"]))):
            out[k] = np.where(group, v, out[k])
    return out


def numbers(m, p):
    """Punkte nach Firmenzahlen, auf Wunsch zusammen mit Momentum."""
    k = marks(m, "d")
    past = _lagged(m, 252, 21)
    parts = [(p["w_guenstig"], k["guenstig"]), (p["w_gut"], k["gut"]), (p["w_stabil"], k["stabil"]), (p["w_momentum"], _place(past, m.pool("aktien")))]
    total = sum(w for w, _ in parts)
    s = sum(w * x for w, x in parts if w) / total if total else np.full(m.dC.shape, np.nan)
    ok = m.pool("aktien") & np.isfinite(s)
    dec = every(m, 63)
    return Signal(fill(top(s, ok, p["top"]), dec), dec, rank100(s[-1], ok[-1]), notes("{:.0f} von 100 Punkten", s[-1] * 100))


def h_ema(m, p):
    f, s = ema(m, "h", p["kurz"]), ema(m, "h", p["lang"])
    gap, ok = f / s - 1, m.pool(p["pool"], "h")
    band = p["puffer"] / 1000
    W, dec = slots(ok & (gap > band), ~(ok & (gap > -band)), gap / vol(m, "h", 90), p["top"])
    return Signal(W, dec, np.where(ok[-1], scale100(50 + (gap[-1] - band) * 1500), 0),
                  notes("Stundentrend {:+.1f} %", gap[-1] * 100))


def h_breakout(m, p):
    hi, lo = highest(m, "h", p["hoch"]), lowest(m, "h", p["tief"])
    c, ok = m.C, m.pool(p["pool"], "h")
    W, dec = slots(ok & (c > hi), ~(ok & (c >= lo)), ret(m, "h", 90) / vol(m, "h", 90), p["top"])
    dist = (c / hi - 1)[-1] * 100
    return Signal(W, dec, np.where(ok[-1], scale100(100 + dist * 8), 0), notes("{:+.1f} % zum Ausbruch", dist))


def h_dip(m, p):
    r, c, ok = rsi(m, "h", p["rsi"]), m.C, m.pool(p["pool"], "h")
    up = c > sma(m, "h", 450)
    W, dec = slots(ok & up & (r < p["kauf"]), ~(ok & (r < p["verkauf"])), -r, p["top"])
    return Signal(W, dec, np.where((ok & up)[-1], scale100(100 - (r[-1] - p["kauf"]) * 2), 0),
                  notes("Stunden-RSI {:.0f}", r[-1]))


# Mischungen nach Bauart gewählt, nicht nach Ergebnis: die Teile sollen verschieden ticken
BLENDS = {
    "ruhe": ("Momentum und Ruhe", [("Momentum", "momentum", dict(tage=126, pause=0, top=5, takt=21, pool="aktien", risiko=0)),
                                   ("Ruhige Werte", "lowvol", dict(tage=126, top=8, pool="alle"))]),
    "wechsel": ("Trend und Rücksetzer", [("Trendfolge", "trend", dict(kurz=50, lang=200, top=5, pool="alle")),
                                         ("RSI-Rücksetzer", "rsi", dict(rsi=14, kauf=35, verkauf=55, filter=200, top=3, pool="aktien"))]),
    "schutz": ("Aktien mit Absicherung", [("Faktor-Mix", "factors", dict(w_momentum=1, w_trend=1, w_ruhe=3, w_dip=0, top=5, takt=21, pool="aktien")),
                                          ("Dual Momentum", "dual", dict(tage=126, top=2, takt=21))]),
    "alle": ("Vier Richtungen", [("Momentum", "momentum", dict(tage=126, pause=0, top=5, takt=21, pool="aktien", risiko=0)),
                                 ("Trendfolge", "trend", dict(kurz=20, lang=100, top=3, pool="etf")),
                                 ("Ruhige Werte", "lowvol", dict(tage=126, top=8, pool="alle")),
                                 ("Dual Momentum", "dual", dict(tage=252, top=1, takt=21))]),
}


def blend(m, p):
    """Teilt das Geld gleichmäßig auf mehrere Strategien auf."""
    sig = []
    for _, family, params in BLENDS[p["mix"]][1]:
        key = (family, tuple(params.items()))
        if key not in m.cache:
            m.cache[key] = FAMILIES[family]["fn"](m, params)
        sig.append(m.cache[key])
    W = sum(s.W for s in sig) / len(sig)
    return Signal(W, np.any([s.dec for s in sig], axis=0), np.max([s.power for s in sig], axis=0),
                  notes("{:.0f} % Gewicht in der Mischung", W[-1] * 100))


POOL = ("Auswahl", "alle|aktien|etf|rohstoffe|breit")
TOP = ("Positionen", (1, 15, 1))
TAKT = ("Takt", "1|5|21")
FAMILIES = {
    "hold": dict(name="Kaufen und Halten", cat="Vergleich", tf="d", fn=hold, label="{wertname} halten",
                 desc="Kauft einmal und hält. Der Maßstab für alle anderen.",
                 params=dict(wert=("Wert", "SYM"))),
    "momentum": dict(name="Momentum", cat="Momentum", tf="d", fn=momentum, label="Momentum {tage}T · Top {top}{pooltxt}{risikotxt}",
                     desc="Hält die Werte mit dem stärksten Kursanstieg im gewählten Zeitraum.",
                     params=dict(tage=("Rückblick in Tagen", (20, 252, 1)), pause=("Letzte Tage auslassen", (0, 21, 1)),
                                 top=TOP, takt=TAKT, pool=POOL, risiko=("Nach Risiko gewichten", "0|1"))),
    "dual": dict(name="Dual Momentum", cat="Momentum", tf="d", fn=dual, label="Dual Momentum {tage}T · Top {top}",
                 desc="Stärkste ETFs, solange sie steigen, sonst Gold, Anleihen oder Geldmarkt.",
                 params=dict(tage=("Rückblick in Tagen", (20, 252, 1)), top=("Positionen", (1, 5, 1)), takt=TAKT)),
    "trend": dict(name="Trendfolge", cat="Trend", tf="d", fn=trend, label="Trend {kurz}/{lang} · Top {top}{pooltxt}",
                  desc="Kauft, wenn der kurze Durchschnitt über dem langen liegt, verkauft beim Kreuzen nach unten.",
                  params=dict(kurz=("Kurzer Schnitt", (5, 100, 1)), lang=("Langer Schnitt", (20, 250, 1)), top=TOP, pool=POOL)),
    "breakout": dict(name="Ausbruch", cat="Trend", tf="d", fn=breakout, label="Ausbruch {hoch}/{tief} · Top {top}{pooltxt}",
                     desc="Kauft neue Hochs und steigt beim Bruch des letzten Tiefs aus.",
                     params=dict(hoch=("Hoch über Tage", (10, 250, 1)), tief=("Tief über Tage", (5, 120, 1)), top=TOP, pool=POOL)),
    "high52": dict(name="Jahreshoch", cat="Momentum", tf="d", fn=high52, label="Jahreshoch {abstand} % · Top {top}{pooltxt}",
                   desc="Hält Werte, die nahe an ihrem 52-Wochen-Hoch notieren.",
                   params=dict(abstand=("Höchster Abstand in %", (1, 30, 1)), top=TOP, takt=TAKT, pool=POOL)),
    "rsi": dict(name="RSI-Rücksetzer", cat="Rücksetzer", tf="d", fn=rsi_dip, label="RSI{rsi} unter {kauf} · Top {top}{pooltxt}",
                desc="Kauft kurze Einbrüche in einem intakten Aufwärtstrend.",
                params=dict(rsi=("RSI-Länge", (2, 21, 1)), kauf=("Kauf unter RSI", (2, 50, 1)),
                            verkauf=("Verkauf über RSI", (40, 95, 1)), filter=("Trendfilter in Tagen", (50, 250, 1)), top=TOP, pool=POOL)),
    "bollinger": dict(name="Bollinger", cat="Rücksetzer", tf="d", fn=bollinger, label="Bollinger {tage}/{breite} · Top {top}{pooltxt}",
                      desc="Kauft am unteren Band und verkauft am Mittelwert.",
                      params=dict(tage=("Tage", (10, 60, 1)), breite=("Bandbreite", (1, 3, 0.1)), top=TOP, pool=POOL)),
    "macd": dict(name="MACD", cat="Trend", tf="d", fn=macd, label="MACD {kurz}/{lang}/{signal} · Top {top}{pooltxt}",
                 desc="Kauft, wenn das MACD-Signal im Aufwärtstrend nach oben dreht.",
                 params=dict(kurz=("Kurz", (3, 30, 1)), lang=("Lang", (10, 60, 1)), signal=("Signal", (3, 20, 1)), top=TOP, pool=POOL)),
    "lowvol": dict(name="Ruhige Werte", cat="Faktoren", tf="d", fn=lowvol, label="Ruhige Werte {tage}T · Top {top}{pooltxt}",
                   desc="Hält die steigenden Werte mit der geringsten Schwankung.",
                   params=dict(tage=("Messzeitraum", (20, 252, 1)), top=TOP, pool=POOL)),
    "factors": dict(name="Faktor-Mix", cat="Faktoren", tf="d", fn=factors,
                    label="Mix M{w_momentum} T{w_trend} R{w_ruhe} D{w_dip} · Top {top}{pooltxt}",
                    desc="Punktzahl aus Momentum (M), Trend (T), Ruhe (R) und Rücksetzer (D) mit eigenen Gewichten.",
                    params=dict(w_momentum=("Gewicht Momentum", (0, 5, 1)), w_trend=("Gewicht Trend", (0, 5, 1)),
                                w_ruhe=("Gewicht Ruhe", (0, 5, 1)), w_dip=("Gewicht Rücksetzer", (0, 5, 1)), top=TOP, takt=TAKT, pool=POOL)),
    "learner": dict(name="Lernendes Modell", cat="Lernend", tf="d", fn=learner, label="Lernend {horizont}T/{gedaechtnis}T · Top {top}{pooltxt}",
                    desc="Lernt jeden Monat neu, welche Merkmale steigende Kurse ankündigen.",
                    params=dict(horizont=("Prognose in Tagen", (2, 21, 1)), gedaechtnis=("Gedächtnis in Tagen", (120, 750, 1)),
                                daempfung=("Dämpfung", (0.01, 2, 0.01)), top=TOP, pool=POOL)),
    "season": dict(name="Monatswechsel", cat="Saison", tf="d", fn=month_turn, label="Monatswechsel {wertname} ab {ab}.",
                   desc="Ist nur rund um den Monatswechsel investiert.",
                   params=dict(wert=("Wert", "SYM"), ab=("Kauf ab Kalendertag", (20, 30, 1)), bis=("Halten bis Kalendertag", (1, 10, 1)))),
    "hema": dict(name="Stundentrend", cat="Stundentakt", tf="h", fn=h_ema, label="Stundentrend {kurz}/{lang} · Top {top}{pooltxt}",
                 desc="Folgt dem Trend auf Stundenkerzen.",
                 params=dict(kurz=("Kurz in Stunden", (4, 100, 1)), lang=("Lang in Stunden", (20, 450, 1)),
                             puffer=("Puffer in Promille", (0, 30, 1)), top=TOP, pool=POOL)),
    "hbreak": dict(name="Stundenausbruch", cat="Stundentakt", tf="h", fn=h_breakout, label="Stundenausbruch {hoch}/{tief} · Top {top}{pooltxt}",
                   desc="Kauft neue Hochs auf Stundenkerzen.",
                   params=dict(hoch=("Hoch über Stunden", (9, 450, 1)), tief=("Tief über Stunden", (5, 250, 1)), top=TOP, pool=POOL)),
    "hrsi": dict(name="Stunden-RSI", cat="Stundentakt", tf="h", fn=h_dip, label="Stunden-RSI{rsi} unter {kauf} · Top {top}{pooltxt}",
                 desc="Kauft Einbrüche innerhalb des Tages, solange der Trend hält.",
                 params=dict(rsi=("RSI-Länge", (2, 30, 1)), kauf=("Kauf unter RSI", (2, 50, 1)), verkauf=("Verkauf über RSI", (40, 95, 1)), top=TOP, pool=POOL)),
    "zahlen": dict(name="Firmenzahlen", cat="Firmenzahlen", tf="d", fn=numbers, reports=True, label="{zahlentxt} · Top {top}",
                   desc="Punkte dafür, wie günstig, profitabel und stabil eine Firma laut Jahresbericht ist, auf Wunsch dazu Momentum.",
                   params=dict(w_guenstig=("Gewicht günstig", (0, 5, 1)), w_gut=("Gewicht profitabel", (0, 5, 1)), w_stabil=("Gewicht stabil", (0, 5, 1)),
                               w_momentum=("Gewicht Momentum", (0, 5, 1)), top=TOP)),
    "residual": dict(name="Eigenes Momentum", cat="Momentum", tf="d", fn=residual, label="Eigenes Momentum {fenster}T · Top {top}",
                     desc="Momentum nur aus dem Teil des Anstiegs, den der Gesamtmarkt nicht erklärt.",
                     params=dict(fenster=("Vergleich mit dem Markt in Tagen", (231, 756, 1)), top=TOP)),
    "frog": dict(name="Stetige Gewinner", cat="Momentum", tf="d", fn=frog, label="Stetige Gewinner · Top {top} aus {auswahl}",
                 desc="Kauft Gewinner, die in vielen kleinen Schritten gestiegen sind statt in einem Sprung.",
                 params=dict(auswahl=("Auswahl aus den stärksten", (10, 100, 1)), top=TOP)),
    "steady": dict(name="Gebremstes Momentum", cat="Momentum", tf="d", fn=steady, label="Gebremstes Momentum {ziel} % · Top {top}",
                   desc="Momentum, das weniger Geld einsetzt, sobald die eigenen Werte stark schwanken.",
                   params=dict(ziel=("Zielschwankung in %", (5, 40, 1)), top=TOP)),
    "nomax": dict(name="Ohne Lottoscheine", cat="Faktoren", tf="d", fn=calm_max, label="Ohne Lottoscheine · Top {top}",
                  desc="Hält Aktien, die im letzten Monat keinen großen Tagessprung hatten.", params=dict(top=TOP)),
    "lowbeta": dict(name="Niedriges Beta", cat="Faktoren", tf="d", fn=low_beta, label="Niedriges Beta {tage}T · Top {top}",
                    desc="Hält Aktien, die sich am wenigsten vom Gesamtmarkt mitziehen lassen.", params=dict(tage=("Messzeitraum in Tagen", (60, 756, 1)), top=TOP)),
    "reversal": dict(name="Verlierer des Monats", cat="Rücksetzer", tf="d", fn=reversal, label="Verlierer des Monats · Top {top}",
                     desc="Kauft jeden Monat die Aktien, die im letzten Monat am meisten verloren haben.", params=dict(top=TOP)),
    "tsmom": dict(name="Eigener Trend", cat="Trend", tf="d", fn=own_trend, label="Eigener Trend {tage}T · Top {top} ETFs und Rohstoffe",
                  desc="Hält jeden Markt nur, solange er gegenüber seiner eigenen Vergangenheit steigt. Ruhige Märkte bekommen mehr Geld.",
                  params=dict(tage=("Rendite über Tage", (21, 252, 1)), top=TOP)),
    "faber": dict(name="Zehn-Monats-Regel", cat="Trend", tf="d", fn=faber, label="Zehn-Monats-Regel {wertname}" , desc="Hält einen ETF nur, solange er über seinem langen Durchschnitt liegt, sonst Geldmarkt.",
                  params=dict(wert=("Wert", "SYM"), tage=("Durchschnitt in Tagen", (50, 300, 1)))),
    "volmarkt": dict(name="Schwankungsbremse", cat="Faktoren", tf="d", fn=vol_market, label="Schwankungsbremse {wertname} {ziel} %", desc="Je unruhiger der Markt, desto mehr Geld liegt im Geldmarkt.",
                     params=dict(wert=("Wert", "SYM"), ziel=("Zielschwankung in %", (5, 40, 1)))),
    "follow": dict(name="Folge den Besten", cat="Meta", tf="d", fn=None, label="Folge Top {anzahl} · {tage}T",
                   desc="Kopiert jede Woche die Bots, die zuletzt am besten liefen. Zeigt, ob sich Nachmachen lohnt.",
                   params=dict(tage=("Bestenliste über Tage", (10, 252, 1)), anzahl=("Anzahl Bots", (1, 15, 1)))),
    "sweet": dict(name="Folge dem Sweetspot", cat="Meta", tf="d", fn=None, label="Sweetspot Top {anzahl} · {tage}T",
                  desc="Kopiert jede Woche die Bots mit dem meisten Gewinn je Rückschlag.",
                  params=dict(tage=("Vergleich über Tage", (20, 252, 1)), anzahl=("Anzahl Bots", (1, 15, 1)))),
    "blend": dict(name="Kombination", cat="Meta", tf="d", fn=blend, label="Kombi {mixname}",
                  desc="Verteilt das Geld auf mehrere Strategien, die verschieden ticken.",
                  params=dict(mix=("Mischung", "|".join(BLENDS)))),
}
COPIES = ("follow", "sweet")  # bilden andere Bots nach

CASTS = {"takt": int, "risiko": int}


def clean(family, params):
    """Eingaben gegen das Schema prüfen; wirft ValueError mit verständlichem Text."""
    if family not in FAMILIES:
        raise ValueError("Unbekannte Strategie")
    out = {}
    for k, (label, rule) in FAMILIES[family]["params"].items():
        if k not in params:
            raise ValueError(f"{label} fehlt")
        v = params[k]
        if rule == "SYM":
            out[k] = str(v)[:20]
        elif isinstance(rule, str):
            if str(v) not in rule.split("|"):
                raise ValueError(f"{label}: ungültige Auswahl")
            out[k] = CASTS.get(k, str)(v)
        else:
            lo, hi, step = rule
            v = float(v)
            if not lo <= v <= hi:
                raise ValueError(f"{label} muss zwischen {lo} und {hi} liegen")
            out[k] = int(v) if step >= 1 else round(v, 4)
    if family in ("trend", "macd", "hema") and out["kurz"] >= out["lang"]:
        raise ValueError("Der kurze Wert muss kleiner als der lange sein")
    if family == "momentum" and out["pause"] >= out["tage"]:
        raise ValueError("Es werden mehr Tage ausgelassen als betrachtet")
    if family in ("rsi", "hrsi") and out["kauf"] >= out["verkauf"]:
        raise ValueError("Der Kaufwert muss unter dem Verkaufswert liegen")
    return out


class Variant:
    def __init__(self, family, params, lev=1, custom=False):
        self.family, self.p, self.lev, self.custom = family, clean(family, params), int(lev), custom
        self.f = FAMILIES[family]
        self.tf, self.cat = self.f["tf"], self.f["cat"]
        self.vid = "-".join([family, *(str(v) for v in self.p.values())]) + (f"-x{lev}" if lev > 1 else "")

    def title(self, names):
        extra = dict(self.p, mixname=BLENDS.get(self.p.get("mix"), ("",))[0], wertname="Aktienkorb" if self.p.get("wert") == "KORB" else names.get(self.p.get("wert"), self.p.get("wert")),
                     pooltxt={"aktien": " Aktien", "etf": " ETFs", "rohstoffe": " Rohstoffe", "breit": " ETFs und Rohstoffe"}.get(self.p.get("pool"), ""),
                     risikotxt=" · risikogewichtet" if self.p.get("risiko") else "")
        if self.family == "zahlen":
            use = [(n, self.p[k]) for k, n in (("w_guenstig", "günstig"), ("w_gut", "profitabel"), ("w_stabil", "stabil"), ("w_momentum", "Momentum")) if self.p[k]]
            same = len({w for _, w in use}) < 2
            extra["zahlentxt"] = "Firmenzahlen " + ", ".join(n if same else f"{w}× {n}" for n, w in use)
        t = self.f["label"].format(**extra)
        return t.replace(".", ",") if self.family == "bollinger" else t


def V(family, lev=(1,), **p):
    return [Variant(family, p, x) for x in lev]


def defaults():
    L = (1, 2, 3)
    out = []
    for s in ("EUNL.DE", "SXR8.DE", "SXRV.DE", "EXS1.DE", "4GLD.DE", "8PSB.DE", "SXRS.DE", "KORB"):
        out += V("hold", L if s in ("EUNL.DE", "SXRV.DE") else (1,), wert=s)
    for n, skip, k, t, pool, r in [(126, 0, 3, 5, "alle", 0), (126, 0, 5, 21, "aktien", 0), (252, 21, 5, 21, "aktien", 0),
                                   (252, 21, 10, 21, "alle", 1), (63, 0, 3, 5, "aktien", 0), (63, 0, 5, 21, "alle", 1),
                                   (21, 0, 3, 5, "aktien", 0), (126, 5, 1, 21, "aktien", 0), (90, 0, 8, 5, "aktien", 1)]:
        out += V("momentum", L if k in (3, 5) and n > 21 else (1,), tage=n, pause=skip, top=k, takt=t, pool=pool, risiko=r)
    for n, k, t in [(252, 1, 21), (126, 1, 21), (126, 2, 21), (63, 2, 5), (63, 1, 5)]:
        out += V("dual", L if k == 1 else (1,), tage=n, top=k, takt=t)
    for a, b, k, pool in [(50, 200, 5, "alle"), (20, 100, 5, "aktien"), (10, 50, 5, "aktien"), (20, 100, 3, "etf"), (50, 200, 10, "aktien")]:
        out += V("trend", (1, 2) if k == 5 else (1,), kurz=a, lang=b, top=k, pool=pool)
    for a, b, k, pool in [(55, 20, 5, "aktien"), (20, 10, 5, "aktien"), (100, 50, 5, "alle"), (55, 20, 3, "etf")]:
        out += V("breakout", (1, 2) if pool == "aktien" else (1,), hoch=a, tief=b, top=k, pool=pool)
    for a, k, t, pool in [(5, 5, 5, "aktien"), (10, 3, 21, "alle"), (3, 8, 5, "aktien")]:
        out += V("high52", (1, 2) if k == 5 else (1,), abstand=a, top=k, takt=t, pool=pool)
    for n, b, s, f, k, pool in [(2, 10, 70, 200, 3, "aktien"), (2, 5, 60, 200, 2, "aktien"), (2, 15, 80, 100, 5, "alle"),
                                (3, 20, 70, 200, 3, "etf"), (14, 35, 55, 200, 3, "aktien")]:
        out += V("rsi", L if (n, k) == (2, 3) else (1,), rsi=n, kauf=b, verkauf=s, filter=f, top=k, pool=pool)
    for n, b, k, pool in [(20, 2, 3, "aktien"), (20, 1.5, 5, "alle"), (50, 2, 3, "aktien")]:
        out += V("bollinger", (1, 2) if b == 2 and n == 20 else (1,), tage=n, breite=b, top=k, pool=pool)
    for a, b, s, k, pool in [(12, 26, 9, 5, "aktien"), (8, 21, 5, 3, "aktien"), (12, 26, 9, 3, "etf")]:
        out += V("macd", kurz=a, lang=b, signal=s, top=k, pool=pool)
    for n, k, pool in [(63, 5, "aktien"), (126, 8, "alle")]:
        out += V("lowvol", (1, 2) if k == 5 else (1,), tage=n, top=k, pool=pool)
    for a, b, c, d, k, t in [(1, 1, 1, 1, 5, 5), (3, 1, 0, 1, 5, 5), (1, 3, 1, 0, 5, 21), (1, 1, 3, 0, 5, 21),
                             (2, 0, 0, 3, 3, 5), (2, 1, 2, 1, 8, 21)]:
        out += V("factors", (1, 2) if (a, k) in ((1, 5), (3, 5)) and t == 5 else (1,), w_momentum=a, w_trend=b, w_ruhe=c, w_dip=d, top=k, takt=t, pool="aktien")
    for h, g, d, k in [(5, 500, 0.1, 5), (10, 500, 0.5, 3), (5, 250, 0.1, 3), (21, 750, 0.1, 5)]:
        out += V("learner", (1, 2) if k == 5 else (1,), horizont=h, gedaechtnis=g, daempfung=d, top=k, pool="aktien")
    out += V("season", wert="EUNL.DE", ab=26, bis=4) + V("season", (1, 3), wert="SXRV.DE", ab=25, bis=5)
    for a, b, u, k, pool in [(20, 90, 5, 3, "aktien"), (9, 45, 5, 5, "aktien"), (45, 200, 10, 5, "alle"), (20, 90, 3, 2, "etf")]:
        out += V("hema", (1, 2) if a == 20 else (1,), kurz=a, lang=b, puffer=u, top=k, pool=pool)
    for a, b, k, pool in [(90, 45, 3, "aktien"), (45, 18, 5, "aktien"), (180, 90, 5, "alle")]:
        out += V("hbreak", (1, 2) if a == 90 else (1,), hoch=a, tief=b, top=k, pool=pool)
    for n, b, s, k, pool in [(14, 25, 60, 3, "aktien"), (7, 20, 65, 3, "aktien"), (14, 30, 55, 5, "alle")]:
        out += V("hrsi", (1, 2) if n == 7 else (1,), rsi=n, kauf=b, verkauf=s, top=k, pool=pool)
    for n, k in [(21, 1), (63, 1), (63, 3), (63, 10), (126, 5)]:
        out += V("follow", (1, 2) if (n, k) == (63, 3) else (1,), tage=n, anzahl=k)
    for n, k in [(63, 3), (126, 5)]:
        out += V("sweet", tage=n, anzahl=k)
    # Dieselben Ideen wie oben ohne Einzelaktien: ETFs streuen schon in sich, Rohstoffe laufen oft anders als Aktien
    for pool in ("etf", "breit"):
        out += V("momentum", tage=126, pause=0, top=3, takt=5, pool=pool, risiko=0) + V("learner", horizont=10, gedaechtnis=500, daempfung=0.5, top=3, pool=pool)
        out += V("factors", w_momentum=1, w_trend=1, w_ruhe=1, w_dip=1, top=5, takt=5, pool=pool)
    out += V("momentum", tage=126, pause=0, top=2, takt=5, pool="rohstoffe", risiko=0)
    out += V("trend", kurz=20, lang=100, top=3, pool="rohstoffe") + V("breakout", hoch=55, tief=20, top=3, pool="rohstoffe")
    # Methoden aus Studien, mit den Einstellungen der Studien und nicht nach dem besten Ergebnis hier ausgesucht
    for a, b, c, d in [(1, 0, 0, 0), (0, 1, 0, 0), (1, 1, 1, 0), (1, 1, 0, 1)]:
        out += V("zahlen", w_guenstig=a, w_gut=b, w_stabil=c, w_momentum=d, top=10)
    out += V("residual", fenster=756, top=10) + V("frog", auswahl=40, top=10) + V("steady", ziel=12, top=10)
    out += V("nomax", top=10) + V("lowbeta", tage=252, top=10) + V("reversal", top=10) + V("tsmom", tage=252, top=10)
    out += V("faber", wert="EUNL.DE", tage=210) + V("volmarkt", wert="EUNL.DE", ziel=12)
    for x in BLENDS:
        out += V("blend", (1, 2) if x in ("ruhe", "alle") else (1,), mix=x)
    return out


def _per_setback(eq, n, days):
    """Rendite der letzten n Tage geteilt durch den größten Rückgang darin, an den Tagen aus days."""
    out = np.full(eq.shape, -np.inf)
    for t in days[days >= n]:
        x = eq[:, t - n:t + 1]
        dd = 1 - np.exp((x - np.maximum.accumulate(x, axis=1)).min(1))
        out[:, t] = np.expm1(x[:, -1] - x[:, 0]) / np.maximum(dd, 0.01)
    return out


def follow(m, p, base, by_setback=False):
    """Kopiert die nach nachlaufender Rendite besten Bots, wahlweise gemessen an ihren Rückschlägen. base: Liste von Tagesgewichten [D, N]."""
    B = np.stack(base)  # [Bots, Tage, Werte]
    key = "follow_returns"
    if key not in m.cache:
        r = np.zeros(m.dC.shape)
        r[1:] = np.nan_to_num(m.dC[1:] / m.dC[:-1] - 1)
        g = np.zeros(B.shape[:2])
        g[:, 1:] = (B[:, :-1] * r[1:]).sum(-1)
        g[:, 1:] -= np.abs(B[:, 1:] - B[:, :-1]).sum(-1) * 0.0015
        m.cache[key] = np.cumsum(np.log1p(np.maximum(g, -0.9)), axis=1)
    eq = m.cache[key]
    n, k = p["tage"], p["anzahl"]
    trail = np.full(eq.shape, -np.inf)
    dec = every(m, 5)
    if by_setback:
        trail = _per_setback(eq, n, np.flatnonzero(dec))
    else:
        trail[:, n:] = eq[:, n:] - eq[:, :-n]
    order = np.argsort(-trail, axis=0, kind="stable")[:k]
    D = np.arange(B.shape[1])
    good = np.take_along_axis(trail, order, 0) > 0
    W = sum(B[order[i], D] * good[i][:, None] for i in range(len(order))) / k
    W = np.where(m.usable, W, 0)  # Was das Vorbild noch hält, darf man vielleicht nicht mehr kaufen
    return Signal(fill(W, dec), dec, scale100(W[-1] * 100 * 2), notes("{:.0f} % Gewicht bei den Besten", W[-1] * 100))


def compute(m, variants, progress=lambda i, n: None):
    """Signale aller Varianten; Hebelversionen teilen sich das Signal ihrer Grundversion."""
    out, daily = {}, None
    todo = sorted(variants, key=lambda v: v.family in COPIES)
    with np.errstate(all="ignore"):
        for i, v in enumerate(todo):
            progress(i, len(todo))
            key = (v.family, tuple(v.p.items()))
            if key not in m.cache:
                if v.family in COPIES:
                    if daily is None:
                        daily = follow_base(m)
                    m.cache[key] = follow(m, v.p, daily, v.family == "sweet")
                else:
                    m.cache[key] = v.f["fn"](m, v.p)
            out[v.vid] = m.cache[key]
    return out


def follow_base(m):
    """Feste Grundlage: alle mitgelieferten Bots ohne Hebel, Vergleich und Meta."""
    daily = []
    last = {int(d): i for i, d in enumerate(m.bar_day)}  # letzte Kerze je Tag
    at = np.array([last.get(int(d), -1) for d in m.days])
    for v in defaults():
        if v.lev > 1 or v.cat in ("Vergleich", "Meta"):
            continue
        key = (v.family, tuple(v.p.items()))
        if key not in m.cache:
            m.cache[key] = v.f["fn"](m, v.p)
        W = m.cache[key].W
        daily.append(W if v.tf == "d" else np.where((at >= 0)[:, None], W[at], 0))
    return daily
