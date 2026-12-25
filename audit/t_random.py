"""Test C: 200 Zufallsläufe. Gleiche Termine, gleich viele Wechsel, gleiche Positionsgröße, gleiche Auswahl an Aktien wie der Bot."""
import sys
from lib import *
MON = int(sys.argv[1]); N = 200; BB = [2000.0, 10000.0]
m = load()
with np.errstate(all="ignore"): sig = compute(m, KEY)
i0 = int(np.searchsorted(m.ts, start_ts(m, MON))); k0 = int(np.searchsorted(m.days, m.bar_day[i0])) - 1
seen = np.maximum.accumulate(m.valid, axis=0); lastbar = np.searchsorted(m.bar_day, m.days, "right") - 1
def path(v, rng):
    s = sig[v.vid]; W = np.zeros_like(s.W); pool = np.isin(m.kinds, ["stock"]) if v.p.get("pool", "aktien") == "aktien" else m.pool(v.p["pool"])
    held = []
    old = set()
    for t in range(k0, len(m.days)):
        if t == k0 or s.dec[t]:
            new = set(np.flatnonzero(s.W[t] > 0)); w = s.W[t][s.W[t] > 0].mean() if new else 0
            ok = pool & np.isfinite(m.dC[t]) & seen[max(lastbar[t], i0)]
            out = min(len(old - new), len(held)); keep = [held[x] for x in rng.permutation(len(held))[out:]][:len(new)]
            cand = np.array([j for j in np.flatnonzero(ok) if j not in keep]); held = keep + rng.permutation(cand)[:len(new) - len(keep)].tolist()
            old = new
        W[t, held] = w
    return Signal(W, s.dec, None, None)
for v in KEY:
    if v.p.get("pool", "aktien") != "aktien": continue
    rng = np.random.default_rng(7); vs = [fake(f"z{i}") for i in range(N)]
    r = run(m, vs, {x.vid: path(v, rng) for x in vs}, MON, budgets=BB); b = run(m, [v], sig, MON, budgets=BB)
    for k in range(2):
        e = r.eq[-1, :, k] / BB[k] - 1; me = b.eq[-1, 0, k] / BB[k] - 1
        sh = np.array([stats(r, i, k)[2] for i in range(N)])
        print(f"{MON} M {v.vid} {BB[k]:.0f} €: Bot {me*100:+.1f} % (Sharpe {stats(b,0,k)[2]:.2f}) | Zufall Mittel {e.mean()*100:+.1f} Median {np.median(e)*100:+.1f} 5% {np.quantile(e,.05)*100:+.1f} 95% {np.quantile(e,.95)*100:+.1f} Max {e.max()*100:+.1f} | besser als {(e<me).mean()*100:.1f} % | Sharpe besser als {(sh<stats(b,0,k)[2]).mean()*100:.1f} % | Trades Bot {b.book.count[0,k]:.0f} Zufall {r.book.count[:,k].mean():.0f}", flush=True)
