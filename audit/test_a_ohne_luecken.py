"""Test A: Alles nach dem Stichtag abschneiden bzw. verfälschen, vor Market.load. Signale bis zum Stichtag müssen gleich bleiben."""
import shutil, sqlite3
from datetime import date
from lib import *

vs = [v for v in defaults() if v.lev == 1] + [Variant("residual", {"fenster": 252, "top": 10})]
import sys
INFO = {k: x for k, x in INFO.items() if k not in ("LAR0.DE", "UPAB.DE")}
ALL = Market.load(Store(str(DB)), INFO, NOW)
ends = [date(2025, 11, 5)]
rng = np.random.default_rng(1)
for mode in sys.argv[1:]:
    for e in ends:
        cut, tmp = e.toordinal(), DATA / f"tmp-{mode}.db"
        for s in ("", "-wal", "-shm"):
            Path(str(tmp) + s).unlink(missing_ok=True)
        src = sqlite3.connect(DB); dst = sqlite3.connect(tmp); src.backup(dst); src.close()
        t1 = at(cut + 1, 0)
        if mode == "abgeschnitten":
            dst.execute("DELETE FROM bars_h WHERE ts>=?", (t1,)); dst.execute("DELETE FROM bars_d WHERE day>?", (cut,)); dst.execute("DELETE FROM divs WHERE day>?", (cut,))
            dst.execute("DELETE FROM reports WHERE day>?", (cut,)); now = at(cut, 23)
        else:
            f = {s: float(np.exp(rng.normal(0, .7))) for s in ALL.syms}
            dst.executemany("UPDATE bars_h SET o=o*?,h=h*?,l=l*?,c=c*? WHERE sym=? AND ts>=?", [(x, x, x, x, s, t1) for s, x in f.items()])
            dst.executemany("UPDATE bars_d SET h=h*?,l=l*?,c=c*? WHERE sym=? AND day>?", [(x, x, x, s, cut) for s, x in f.items()])
            dst.execute("UPDATE reports SET pb=pb*3,roe=-roe,gpa=gpa/2,debt=debt*2 WHERE day>?", (cut - 119,)); now = NOW
        dst.commit(); dst.close()
        m = Market.load(Store(str(tmp)), INFO, now)
        with np.errstate(all="ignore"):
            B = compute(m, vs)
        # Werte ohne Stundenkurse bis zum Stichtag fehlen im gekürzten Lauf (market.py:403). Für einen fairen Vergleich fehlen sie dann in beiden.
        full = ALL if len(m.syms) == len(ALL.syms) else Market.load(Store(str(DB)), {s: INFO[s] for s in m.syms}, NOW)
        with np.errstate(all="ignore"):
            A = compute(full, vs)
        cols = [full.col[s] for s in m.syms]
        lost = sorted(set(ALL.syms) - set(m.syms))
        out = []
        for v in vs:
            a, b = A[v.vid], B[v.vid]
            if v.tf == "d":
                n = int(np.searchsorted(full.days, cut, "right")); k = int(np.searchsorted(m.days, cut, "right"))
                same_axis = np.array_equal(full.days[:n], m.days[:k])
            else:
                n = int(np.searchsorted(full.ts, t1)); k = int(np.searchsorted(m.ts, t1)); same_axis = np.array_equal(full.ts[:n], m.ts[:k])
            if not same_axis:
                out.append((v.vid, "Zeitachse")); continue
            d = np.abs(a.W[:n][:, cols] - b.W[:k]).max(1)
            if d.max() > 1e-9 or not np.array_equal(a.dec[:n], b.dec[:k]):
                out.append((v.vid, f"{(d > 1e-9).sum()} Zeilen, erste {d.argmax()} von {n}, max {d.max():.2f}"))
        print(mode, e, "Bots geprüft", len(vs), "abweichend", len(out), out[:12], "fehlende Werte", lost, flush=True)
