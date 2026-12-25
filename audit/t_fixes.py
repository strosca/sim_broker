"""Wirkung der Fixes, Schritt für Schritt auf demselben Snapshot. Aufruf: t_fixes.py [daten|kosten|liste] [Monate]"""
from lib import *
from simbroker import members
step, months = sys.argv[1], int(sys.argv[2])
new = {s for s in members.SPANS} & {"RI.PA", "BN.PA", "AD.AS", "NDA-FI.HE", "SGO.PA", "WKL.AS", *market.HOME} - {k for k in list(market.HOME)[:21]}
old = {s: x for s, x in INFO.items() if s not in new}
if step == "liste":
    m = Market.load(Store(str(DB)), INFO, NOW, {s: members.windows(s) for s, x in INFO.items() if x[1] == "stock"})
else:
    m = Market.load(Store(str(DB)), old, NOW)
if step == "daten":
    m.turn = None
vs = [v for v in defaults() if v.lev == 1]
with np.errstate(all="ignore"):
    sig = compute(m, vs)
r = run(m, vs, sig, months, budgets=[2000.0, 50000.0], us=step != "daten")
x = [stats(r, i) for i in range(len(vs))]
ix = {v.vid: i for i, v in enumerate(vs)}
k = int(np.searchsorted(m.days, m.bar_day[np.searchsorted(m.ts, start_ts(m, months))])) - 1
print(f"== {step} {months} M, {sum(m.kinds == 'stock')} Aktien geladen, am Start kaufbar {int((m.pool('aktien')[k] & np.isfinite(m.dC[k])).sum())}, am Ende {int(m.pool('aktien')[-1].sum())}")
for v in KEY + [v for v in vs if v.family in ("zahlen", "frog", "steady", "nomax", "lowbeta", "reversal", "residual") and v.vid != ZAHLEN] + [v for v in vs if v.vid == "hold-EUNL.DE"]:
    print(line(v.vid, x[ix[v.vid]]), f"| 50k {stats(r, ix[v.vid], 1)[0] * 100:+7.1f} %")
bots = [i for i, v in enumerate(vs) if v.cat != "Vergleich"]
b = x[ix["hold-EUNL.DE"]][0]
L = [ix[v.vid] for v in LEARN]
print(f"Mittel 6 Lernende {np.mean([x[i][0] for i in L]) * 100:+.1f} % | alle {len(bots)} Bots Median {np.median([x[i][0] for i in bots]) * 100:+.1f} %, besser als MSCI World {sum(x[i][0] > b for i in bots)} | ausgebucht {sum(t[9] == 'gone' for t in r.trades)}")
