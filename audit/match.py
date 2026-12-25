"""Welche Einstellung (Monate, Budget) erzeugt die Zahlen in den Screenshots?"""
from lib import *
from simbroker import labs
SHOT0 = {"Günstige Firmen": 20.4, "Profitable Firmen": 16.7, "Günstig, profitabel und stabil": 59.8, "Firmenzahlen plus Momentum": 71.3, "Momentum": 61.2, "Momentum ohne den Markt": 5.0,
        "Stetig statt sprunghaft": 34.9, "Verlierer des Monats": -24.5, "Schwankungsbremse": 26.0, "Lernendes Modell": 86.4, "Chartregeln, täglich": 17.1, "Chartregeln, stündlich": 7.9,
        "Den Besten folgen": 6.1, "Eigene Mischungen": 51.0}
SHOT = {k: v for k, v in SHOT0.items() if not k.startswith(("Chart", "Den", "Eigene"))}
BUDGETS = [1000, 2000, 5000, 10000, 50000]
m = load(); vs = [v for v in defaults() if v.lev == 1 and v.family in ("zahlen","learner","residual","frog","reversal","volmarkt","momentum")]
with np.errstate(all="ignore"):
    sig = compute(m, vs)
end = int(np.searchsorted(m.days, day_of(NOW)))
t = {x[0]: x[5] for x in labs.METHODS}
res = []
for mon in map(int, __import__("sys").argv[1:]):
    r = run(m, vs, sig, mon, budgets=[float(x) for x in BUDGETS])
    for b, bud in enumerate(BUDGETS):
        got = {k: 100 * np.mean([r.eq[-1, i, b] / bud - 1 for i, v in enumerate(vs) if t[k](v)]) for k in SHOT}
        res.append((np.sqrt(np.mean([(got[k] - SHOT[k]) ** 2 for k in SHOT])), mon, bud, got))
    print(mon, market.local(int(r.ts[0])).date(), "bestes Budget", min(x[0:3] for x in res if x[1] == mon), flush=True)
for e, mon, bud, got in sorted(res, key=lambda x: x[0])[:4]:
    print(f"\nAbweichung {e:.1f} Punkte: {mon} Monate, {bud} €"); print({k: (SHOT[k], round(got[k], 1)) for k in SHOT})
