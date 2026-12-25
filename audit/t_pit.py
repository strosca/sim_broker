"""Survivorship: dieselben Bots auf einer Werteliste, die schon VOR Testbeginn feststand (Euro Stoxx 50 April 2023, S&P 100 Ende 2024)."""
from lib import *
from pit import *
BB = [2000.0, 10000.0]
rest = {k: x for k, x in INFO.items() if x[1] != "stock"}
old = {**{s: INFO.get(s, (EXTRA.get(s, ("",))[0], "stock", 6)) for s in ESTX}, **{s: INFO[s] for s in SP100_IN}, **{s: (n, "stock", 6 if s in ESTX else 13) for s, (n, _) in EXTRA.items()}}
P = DATA / "pit.db"
s, f = build(P, info={**INFO, **old, **rest}) if not P.exists() else (Store(str(P)), None)
usable = {}
for k, x in old.items():
    n = s.q("SELECT COUNT(*), MIN(day) FROM bars_d WHERE sym=?", (k,))[0]; h = s.q("SELECT MIN(ts) FROM bars_h WHERE sym=?", (k,))[0][0]
    if n[0] and n[1] < market.date(2024, 1, 1).toordinal() and h: usable[k] = x
print("Alte Liste", len(old), "davon mit Kursen vor 2024", len(usable), "fehlt", {k: old[k][0] for k in old if k not in usable})
now = {k: x for k, x in INFO.items() if x[1] == "stock"}
common = {k: x for k, x in now.items() if k in usable}
later = {k: x for k, x in now.items() if k not in old}
print("Heutige Liste", len(now), "davon schon damals im Index", len(common), "nicht im alten Index", len(later))
allv = [v for v in defaults() if v.lev == 1]
from simbroker import labs
momf = [v for v in allv if v.family == "momentum" and v.p["pool"] == "aktien"]
vs = [v for v in KEY if v.p.get("pool", "aktien") == "aktien"] + momf + [v for v in allv if v.vid == "zahlen-1-1-1-0-10"]
for name, info in (("Heutige Liste des Repos", now), ("Liste vor Testbeginn", usable), ("Nur die Schnittmenge", common)):
    m = Market.load(Store(str(P)), {**info, **rest}, NOW); I = {**info, **rest}
    with np.errstate(all="ignore"): sig = compute(m, vs)
    for mon in (20, 23):
        r = run(m, vs, sig, mon, sp=spread(m, I), budgets=BB)
        k = np.searchsorted(m.days, m.bar_day[np.searchsorted(m.ts, start_ts(m, mon))]) - 1
        st = (m.kinds == "stock") & np.isfinite(m.dC[k]); g = fake("ew")
        e = run(m, [g], {"ew": Signal(np.tile(st / st.sum(), (len(m.days), 1)), np.zeros(len(m.days), bool), None, None)}, mon, sp=spread(m, I), budgets=[50000.0], fee=0)
        x = [stats(r, i) for i in range(len(vs))]; L = [i for i, v in enumerate(vs) if v.family == "learner"]; M = [i for i, v in enumerate(vs) if v.family == "momentum"]
        print(f"{name} ({len(info)} Aktien), {mon} Monate: gleich gewichtet {stats(e,0)[0]*100:+.1f} % | Firmenzahlen+Momentum {x[0][0]*100:+.1f} % (DD {x[0][1]*100:.0f}, S {x[0][2]:.2f}) | G+P+S {x[-1][0]*100:+.1f} % | 4 Lernende {[round(x[i][0]*100) for i in L]} Mittel {np.mean([x[i][0] for i in L])*100:+.1f} % (DD {np.mean([x[i][1] for i in L])*100:.0f}, S {np.mean([x[i][2] for i in L]):.2f}) | Momentum Aktien n={len(M)} Mittel {np.mean([x[i][0] for i in M])*100:+.1f} %", flush=True)
