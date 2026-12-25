"""Kontrolle zu t_pit: 80 beliebige Aktien statt gezielt der nachträglich aufgenommenen streichen. Liegt der Einbruch nur an der kleineren Liste?"""
import sys
from lib import *
from pit import *
P = DATA / "pit.db"; vs = [v for v in KEY if v.p.get("pool", "aktien") == "aktien"]; rest = {k: x for k, x in INFO.items() if x[1] != "stock"}; now = [k for k, x in INFO.items() if x[1] == "stock" and k != "ZEG.DE"]
s = Store(str(P))
for seed in range(int(sys.argv[1]), int(sys.argv[1]) + 10):
    keep = set(np.random.default_rng(seed).permutation(now)[:116]); I = {**{k: INFO[k] for k in now if k in keep}, **rest}
    m = Market.load(s, I, NOW)
    with np.errstate(all="ignore"): sig = compute(m, vs)
    out = []
    for mon in (20, 23): r = run(m, vs, sig, mon, sp=spread(m, I), budgets=[2000.0]); out += [stats(r, 0)[0] * 100, np.mean([stats(r, i)[0] for i in range(1, 5)]) * 100]
    print(*[f"{x:.1f}" for x in out], flush=True)
