"""Was reines Glück gebracht hätte: Zufallsdepots aus denselben Werten, mit derselben Zahl Positionen im selben Zeitraum."""
import numpy as np

RUNS, HOLD, COST = 200, 21, 0.002  # Depots, Handelstage bis zum nächsten Tausch, Kosten je Tausch als Anteil am Depot
FIXED = {"dual": "etf", "tsmom": "breit", **dict.fromkeys(("zahlen", "residual", "frog", "steady", "nomax", "lowbeta", "reversal"), "aktien")}


def choice(v):
    """(Auswahl, Positionen) eines Bots oder None, wenn er gar nicht zwischen Werten wählt."""
    if v.cat == "Meta" or v.family == "blend":
        return "alle", 10
    pool = v.p.get("pool") or FIXED.get(v.family)
    return (pool, v.p["top"]) if pool else None


def paths(m, first, pool, top):
    """Verlauf der Zufallsdepots [Depot, Tag] ab dem Schluss vor Zeile first, beginnend bei 1."""
    rng = np.random.default_rng(1)
    ok, px = m.pool(pool) & np.isfinite(m.dC), m.dC
    out, start = [np.ones((RUNS, 1))], max(first - 1, 0)
    for a in range(start, len(px) - 1, HOLD):
        z = min(a + HOLD, len(px) - 1)
        can = np.flatnonzero(ok[a])
        k = min(top, len(can))
        if not k:
            grow = np.ones((RUNS, z - a))
        else:
            pick = can[np.argsort(rng.random((RUNS, len(can))), axis=1)[:, :k]]
            grow = (px[a + 1:z + 1][:, pick] / px[a][pick]).mean(-1).T * (k / top) + 1 - k / top
        out.append(out[-1][:, -1:] * (1 - COST) * grow)
    return np.concatenate(out, 1)


def band(path, base, lev=1, rate=0.0):
    """Rendite des 5. und des 95. von 100 Zufallsdepots seit dem Tag base. Hebel mit täglichem Kreditzins."""
    seg = path[:, base:]
    if lev > 1 and seg.shape[1] > 1:
        r = seg[:, 1:] / seg[:, :-1] - 1
        end = np.prod(np.maximum(1 + lev * r - (lev - 1) * rate / 252, 0), 1)
    else:
        end = seg[:, -1] / seg[:, 0]
    return np.percentile(end - 1, [5, 95])
