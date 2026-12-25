import pickle
from lib import *
base = pickle.load(open(DATA / "base.pkl", "rb")); m = load(); vs = defaults()
for mon in (12, 23):
    ts, eq, tr, qty, cash = base[mon]
    for v in KEY:
        i = [x.vid for x in vs].index(v.vid); f = {}
        for vid, b, t, s, side, q, px, fee, pnl, why in tr:
            if vid == v.vid and b == 1: f[s] = f.get(s, 0) + (q * px - fee if side == "S" else -q * px - fee)
        for j, s in enumerate(m.syms):
            if qty[i, 1, j] > 0: f[s] = f.get(s, 0) + qty[i, 1, j] * m.C[-1, j]
        o = sorted(f.items(), key=lambda x: -x[1])
        n = sum(1 for x in tr if x[0] == v.vid and x[1] == 1)
        print(mon, v.vid, "Trades", n, "beste", [(INFO[s][0], round(g / 100, 1)) for s, g in o[:6]], "schlechteste", [(INFO[s][0], round(g / 100, 1)) for s, g in o[-3:]], "| UPAB/LAR0", [(s, round(f[s] / 100, 1)) for s in ("UPAB.DE", "LAR0.DE", "NOV.DE", "NOT.DE") if s in f])
