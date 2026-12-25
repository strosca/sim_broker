"""Tests B (Verzögerung), D (Kosten), E (ohne die besten Trades), F (Vergleich), Bilanzverzögerung, Buchhaltung, Teilzeiträume."""
import sys
from lib import *
MON = int(sys.argv[1]); BB = [2000.0, 10000.0]
m = load(); allv = defaults()
with np.errstate(all="ignore"):
    sig = compute(m, KEY + [v for v in allv if v.vid in ("zahlen-1-1-1-0-10",)] + [v for v in allv if v.family == "hold" and v.lev == 1])
def go(vs, s=None, **k): return run(m, vs, s or sig, MON, budgets=BB, **k)
def show(t, r, vs):
    print("\n##", t, MON, "Monate")
    for i, v in enumerate(vs): print(line(v.vid, stats(r, i)), "| 10k:", " ".join(f"{x:8.2f}" for x in np.array(stats(r, i, 1)) * [100, 100, 1]))
base = go(KEY); show("Basis ab " + str(market.local(int(base.ts[0])).date()), base, KEY)
hv = [v for v in allv if v.vid in ("hold-EUNL.DE", "hold-SXR8.DE", "hold-KORB")]
mom = Variant("hold", {"wert": "IS3R.DE"}); ew = fake("Gleichgewicht alle Aktien")
with np.errstate(all="ignore"): sig.update(compute(m, [mom]))
st = (m.kinds == "stock") & np.isfinite(m.dC[np.searchsorted(m.days, m.bar_day[np.searchsorted(m.ts, start_ts(m, MON))]) - 1])
sig[ew.vid] = Signal(np.tile(st / st.sum(), (len(m.days), 1)), np.zeros(len(m.days), bool), None, None)
f = go(hv + [mom]); show("F Vergleich", f, hv + [mom])
r = run(m, [ew], sig, MON, budgets=[50000.0], fee=0); print(line("Alle Aktien der Liste gleich gewichtet (50k)", stats(r, 0)))
for lag in (1, 2, 5):
    late = {v.vid: Signal(np.vstack([sig[v.vid].W[:1].repeat(lag, 0), sig[v.vid].W[:-lag]]), np.append(np.zeros(lag, bool), sig[v.vid].dec[:-lag]), None, None) for v in KEY}
    show(f"B Ausführung {lag} Handelstag(e) später", go(KEY, late), KEY)
for bp in (0, 10, 25, 50): show(f"D {bp} Basispunkte je Trade statt Spread, dazu 1 €", go(KEY, sp=np.full(len(m.syms), float(bp))), KEY)
print("\n## E ohne die 3 besten Trades (Position von Kauf bis vollständigem Verkauf)")
for i, v in enumerate(KEY):
    out = []
    for b, bud in enumerate(BB):
        q, cash, trips = {}, {}, []
        for vid, bb, t, s, side, n, px, fee, pnl, why in base.trades:
            if vid != v.vid or bb != b: continue
            sg = 1 if side == "B" else -1
            q[s] = q.get(s, 0) + sg * n; cash[s] = cash.get(s, 0) - sg * n * px - fee
            if q[s] < 1e-6: trips.append((cash.pop(s), s, t)); q.pop(s)
        for s in q: trips.append((cash[s] + q[s] * m.C[-1, m.col[s]], s, 0))
        trips.sort(reverse=True); tot = base.eq[-1, i, b] - bud
        out.append(f"{bud:.0f} €: {tot/bud*100:+.1f} % -> {(tot - sum(x[0] for x in trips[:3]))/bud*100:+.1f} %, Positionen {len(trips)}, Gewinner {sum(x[0]>0 for x in trips)}, beste {[(INFO[x[1]][0], round(x[0]/bud*100,1)) for x in trips[:3]]}")
    print(v.vid, *out, sep="\n   ")
print("\n## Neu gerechnet ohne die 3 Aktien mit dem höchsten Gewinn")
for i, v in enumerate(KEY):
    g = {}
    for vid, bb, t, s, side, n, px, fee, pnl, why in base.trades:
        if vid == v.vid and bb == 0: g[s] = g.get(s, 0) + (n * px if side == "S" else -n * px)
    for j, s in enumerate(m.syms): g[s] = g.get(s, 0) + base.book.qty[i, 0, j] * m.C[-1, j]
    top = sorted(g, key=g.get)[-3:]
    m2 = load({k: x for k, x in INFO.items() if k not in top})
    with np.errstate(all="ignore"): s2 = compute(m2, [v])
    print(line(v.vid + " ohne " + ",".join(INFO[x][0] for x in top), stats(run(m2, [v], s2, MON, budgets=BB), 0)))
print("\n## Bilanzverzögerung")
z = [v for v in allv if v.family == "zahlen"]
for lag in (0, 60, 90, 120, 180):
    strategies.REPORT_LAG = lag; m.cache = {}
    with np.errstate(all="ignore"): s2 = compute(m, z)
    r = go(z, s2); print(lag, "Tage", " | ".join(f"{v.vid[7:]} {stats(r, i)[0]*100:+.1f} %" for i, v in enumerate(z)))
strategies.REPORT_LAG = 120
print("\n## Buchhaltung")
lo = np.inf; b = Book(len(KEY), 2, len(m.syms), BB); ex = Exchange(m, KEY, sig, b, spread(m), 1.0, .06)
i0 = int(np.searchsorted(m.ts, start_ts(m, MON))); of = ex._fill; mins = []
def chk(i): of(i); mins.append(b.cash.min())
ex._fill = chk; ts, eq, _ = replay(m, ex, i0, int(m.bar_day[i0]) - 1)
print("Kleinstes Bargeld nach allen Kerzen:", min(mins))
err = 0; hrs = {}
for vid, bb, t, s, side, n, px, fee, pnl, why in base.trades:
    i, j = np.searchsorted(m.ts, t), m.col[s]
    want = m.O[i, j] * (1 + (1 if side == "B" else -1) * INFO[s][2] / 1e4); err = max(err, abs(px / want - 1)); assert m.valid[i, j]
    h = market.local(t).hour; hrs[h] = hrs.get(h, 0) + 1
print("Größte Abweichung Ausführung zu Eröffnung±Spread:", err, "Uhrzeiten", hrs)
for i, v in enumerate(KEY):  # Kapital unabhängig aus Trades, Dividenden und Endbestand
    c = BB[1]; q = np.zeros(len(m.syms)); tr = [x for x in base.trades if x[0] == v.vid and x[1] == 1]; k = 0; dsum = 0
    for d in sorted(set(m.bar_day[i0:].tolist())):
        if d > m.bar_day[i0]:
            for j, a in m.divs.get(d, ()): c += q[j] * a; dsum += q[j] * a
        while k < len(tr) and day_of(tr[k][2]) == d:
            x = tr[k]; sg = 1 if x[4] == "B" else -1; q[m.col[x[3]]] += sg * x[5]; c -= sg * x[5] * x[6] + x[7]; k += 1
    print(v.vid, "Engine %.2f, unabhängig nachgerechnet %.2f, davon Dividenden %.2f" % (base.eq[-1, i, 1], c + np.nansum(q * m.C[-1]), dsum))
print("\n## Monatsrenditen Halbjahre")
D = np.array([day_of(int(t)) for t in base.ts]); half = np.linspace(0, len(D) - 1, 5).astype(int)
for i, v in enumerate(KEY): print(v.vid, [f"{(base.eq[half[k+1], i, 1]/base.eq[half[k], i, 1]-1)*100:+.0f} %" for k in range(4)])
