"""Tests B, C, D, E, F und die Verzögerung der Bilanzdaten."""
import pickle, sys
from lib import *

m = load()
vs = defaults()
with np.errstate(all="ignore"):
    sig = compute(m, vs)
print("Werte:", len(m.syms), "Fehlend:", sorted(set(INFO) - set(m.syms)), "| Kerzen", len(m.ts), "| Stand", market.local(int(m.ts[-1])))
base = {}
for mon in (12, 23):
    r = run(m, vs, sig, mon)
    base[mon] = r
    print(f"\n### {mon} Monate, Beginn {market.local(int(r.ts[0])).date()}  (2.000 € | 10.000 € | 50.000 €)")
    for i, v in enumerate(vs):
        if v.vid in {k.vid for k in KEY} or v.family in ("zahlen", "hold", "reversal", "frog", "residual", "volmarkt"):
            print(line(v.vid + f" x{v.lev}", stats(r, i)), "".join(f" {stats(r, i, b)[0]*100:+8.1f} %" for b in (1, 2)))
    from simbroker import labs
    for t in labs.METHODS:
        ix = [i for i, v in enumerate(vs) if v.lev == 1 and t[5](v)]
        print(f"   Labs {t[0]:32s} n={len(ix):2d} " + " ".join(f"{np.mean([stats(r, i, b)[0] for i in ix])*100:+7.1f}" for b in range(3)))
    ex = np.array([stats(r, i)[0] for i, v in enumerate(vs) if v.lev == 1 and v.cat != "Vergleich"])
    print("   Bots ohne Hebel:", len(ex), "Median %.1f" % (np.median(ex) * 100), "schlagen EUNL:", (ex > stats(r, [v.vid for v in vs].index("hold-EUNL.DE"))[0]).sum())
pickle.dump({k: (r.ts, r.eq, r.trades, r.book.qty, r.book.cash) for k, r in base.items()}, open(DATA / "base.pkl", "wb"))
