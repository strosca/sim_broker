"""Datenfehler reparieren, Bereinigungsfaktoren prüfen, Empfindlichkeit gegen winzige Kursänderungen, Lücken in den Bilanzdaten."""
import sys
from lib import *
MON = 20; BB = [2000.0, 10000.0]
def rets(m, vs, s, mon=MON): r = run(m, vs, s, mon, budgets=BB); return [stats(r, i) for i in range(len(vs))]
def comp(m, vs):
    m.cache = {}
    with np.errstate(all="ignore"): return compute(m, vs)
part = sys.argv[1]
if part == "data":
    m = load(); print("Tageskurse LAR0/UPAB rund um den Bruch:")
    for s in ("LAR0.DE", "UPAB.DE"):
        d = [(str(market.local(b[0]).date()), round(b[4], 2)) for b in parse_chart(raw(s, "1d"))[0]]; h = {}
        for b in parse_chart(raw(s, "1h"))[0]: h[str(market.local(b[0]).date())] = round(b[4], 2)
        k = [i for i, x in enumerate(d) if x[0] >= "2025-08-28"][:14]; print(" ", s, [(a, c, h.get(a)) for a, c in (d[i] for i in k)])
        k = [i for i, x in enumerate(d) if x[0] >= "2025-11-03"][:6]; print("     ", [(a, c, h.get(a)) for a, c in (d[i] for i in k)])
    vs = KEY; print("\nBasis", [f"{x[0]*100:+.1f}" for x in rets(m, vs, comp(m, vs))])
    m2 = load({k: x for k, x in INFO.items() if k not in ("LAR0.DE", "UPAB.DE")})
    print("ohne LAR0/UPAB", [f"{x[0]*100:+.1f}" for x in rets(m2, vs, comp(m2, vs))])
    # Tageskurse, die erkennbar falsch skaliert sind, auf den Stundenkurs umrechnen (nur bis zum Bruch)
    for s, cut in (("LAR0.DE", "2025-11-07"), ("UPAB.DE", "2025-11-07")):
        j, c = m.col[s], market.date.fromisoformat(cut).toordinal(); k = np.searchsorted(m.days, c)
        f = m.C[np.searchsorted(m.bar_day, m.days[k - 1], "right") - 1, j] / m.dC[k - 1, j]
        for A in (m.dC, m.dH, m.dL): A[:k, j] *= f
        print(s, "Faktor", round(f, 3))
    print("LAR0/UPAB repariert", [f"{x[0]*100:+.1f}" for x in rets(m, vs, comp(m, vs))])
    m = load(); n = 0
    for s in m.syms:  # Faktor am Ex-Tag gegen Dividende/Vortagskurs
        b, dv, sp, *_ = parse_chart(raw(s, "1d")); pos = {day_of(x[0]): i for i, x in enumerate(b)}; bad = []
        amt = {}
        for d, a in dv: amt[d] = amt.get(d, 0) + a
        for i in range(1, len(b)):
            jump = 1 - b[i-1][5] / b[i][5]; want = amt.get(day_of(b[i][0]), 0) / b[i-1][4]
            if abs(jump - want) > .02: bad.append((str(market.local(b[i][0]).date()), f"Faktor {jump*100:.1f}% statt {want*100:.1f}%"))
        if bad: print("  Bereinigung passt nicht:", s, INFO[s][0], len(bad), bad[-3:]); n += 1
    j = m.col["NOV.DE"]; print("Werte mit falscher Bereinigung", n)
    m2 = load({k: x for k, x in INFO.items() if k != "NOV.DE"}); print("ohne NOV", [f"{x[0]*100:+.1f}" for x in rets(m2, vs, comp(m2, vs))])
if part == "rep":
    m = load(); z = [v for v in defaults() if v.family == "zahlen"]; k0 = np.searchsorted(m.days, market.date(2025, 4, 28).toordinal())
    st = np.flatnonzero(m.kinds == "stock"); first = [m.reports[j][0][0] for j in st if j in m.reports]; cnt = [len(m.reports[j]) for j in st if j in m.reports]
    print("Aktien", len(st), "mit Berichten", len(first), "Berichte je Aktie", dict(zip(*np.unique(cnt, return_counts=True))), "ältester Stichtag Verteilung", dict(zip(*np.unique([market.date.fromordinal(x).year for x in first], return_counts=True))))
    print("ohne Berichte", [m.syms[j] for j in st if j not in m.reports])
    pb = [r for j in st for r in m.reports.get(j, [])]; print("Berichtszeilen", len(pb), "ohne Kurs-Buchwert", sum(r[1] is None for r in pb), "davon mit Buchwert je Aktie in Euro", sum(r[1] is None and r[2] is not None for r in pb))
    with np.errstate(all="ignore"): S = compute(m, z); f = strategies.figures(m, "d")
    s = strategies.marks(m, "d"); past = strategies._lagged(m, 252, 21)
    for d in (k0, len(m.days) - 1):
        ok = np.isfinite(s["guenstig"][d]) & np.isfinite(s["gut"][d]) & np.isfinite(past[d]) & (m.kinds == "stock"); print(market.date.fromordinal(int(m.days[d])), "bewertbar", ok.sum(), "nicht bewertbar", [m.syms[j] for j in st if not ok[j]])
    base = rets(m, z, S)
    dc = m.dC.copy()  # Rückfall "Buchwert je Aktie / bereinigter Kurs": Kurs ohne spätere Dividenden einsetzen
    m2 = load(); 
    F = np.ones_like(m2.dC)
    for j, sy in enumerate(m2.syms):
        b = parse_chart(raw(sy, "1d"))[0]; dd = np.array([day_of(x[0]) for x in b]); ff = np.array([x[5] for x in b]); k = np.clip(np.searchsorted(dd, m2.days, "right") - 1, 0, None); F[:, j] = ff[k]
    orig = {j: list(r) for j, r in m2.reports.items()}
    used = [(m2.syms[j], market.date.fromordinal(r[0]).year) for j in orig for r in orig[j] if r[1] is None and r[2] is not None and r[0] + 620 > m.days[k0]]
    print("Rückfall auf bereinigten Kurs, im Testzeitraum wirksam:", used)
    r0 = strategies.figures.__wrapped__ if hasattr(strategies.figures, "__wrapped__") else None
    m2.cache = {}; g = strategies.figures(m2, "d")
    for j, rows in orig.items():
        for r in rows:
            if r[1] is None and r[2] is not None:
                a = np.searchsorted(m2.days, r[0] + 120); nx = [x for x in rows if x[0] > r[0]]; e = np.searchsorted(m2.days, nx[0][0] + 120) if nx else len(m2.days)
                g["buch"][a:e, j] *= F[a:e, j]; g["gewinn"][a:e, j] *= F[a:e, j]
    with np.errstate(all="ignore"): S2 = compute(m2, z)
    print("Basis", [f"{x[0]*100:+.1f}" for x in base], "Rückfall ohne Zukunftsdividenden", [f"{x[0]*100:+.1f}" for x in rets(m2, z, S2)])
    # Beginn verschieben: wie viel hängt am Starttag?
    print("\nStartdatum verschoben (2.000 €): Bot | MSCI World")
    zz = [v for v in defaults() if v.vid in (ZAHLEN, "learner-5-250-0.1-3-aktien", "hold-EUNL.DE")] ; SS = comp(m, zz)
    for d in (market.date(2025, 1, 27), market.date(2025, 3, 3), market.date(2025, 4, 1), market.date(2025, 4, 28), market.date(2025, 5, 5), market.date(2025, 6, 2), market.date(2025, 7, 1), market.date(2025, 10, 1), market.date(2026, 1, 2)):
        r = run(m, zz, SS, budgets=[2000.0], start=at(d.toordinal(), 0)); print("  ", d, {v.vid: f"{(r.eq[-1, i, 0]/2000-1)*100:+.1f}" for i, v in enumerate(zz)})
if part == "noise":
    m = load(); vs = KEY; D = (m.dC.copy(), m.dH.copy(), m.dL.copy()); out = []
    for i in range(int(sys.argv[2]), int(sys.argv[2]) + 7):
        e = np.exp(np.random.default_rng(i).normal(0, .001, m.dC.shape)); m.dC, m.dH, m.dL = (x * e for x in D); out.append([x[0] * 100 for x in rets(m, vs, comp(m, vs))])
    np.save(DATA / f"noise{sys.argv[2]}.npy", np.array(out))
if part == "cut":  # Datenbeginn um wenige Tage verschoben, wie bei einem späteren ersten Abruf
    for n in (0, 1, 2, 5, 20):
        m = load(); 
        if n: 
            for a in ("dC", "dH", "dL"): setattr(m, a, getattr(m, a)[n:])
            m.days = m.days[n:]
        x = rets(m, KEY, comp(m, KEY)); print("Datenbeginn +", n, "Tage", [f"{y[0]*100:+.1f}" for y in x], "Mittel der 6 Lernenden %.1f" % (np.mean([y[0] for y in x[1:]]) * 100), flush=True)
