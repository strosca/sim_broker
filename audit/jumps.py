"""Künstliche Sprünge in den Stundenkursen (damit wird gehandelt) und Abweichung zu den Tageskursen (daraus kommen die Signale)."""
from lib import *
m = load()
i0 = np.searchsorted(m.ts, start_ts(m, 23))
r = m.C[1:] / m.C[:-1] - 1; o = m.O[1:] / m.C[:-1] - 1
print("Stundensprünge über 20 % (Schluss zu Schluss):")
for i, j in zip(*np.nonzero(np.abs(np.nan_to_num(r[i0:])) > .20)):
    i += i0
    k = np.searchsorted(m.days, m.bar_day[i + 1]); print(" ", m.syms[j], market.local(int(m.ts[i + 1])), f"{r[i, j]*100:+.0f}%  Kurs {m.C[i, j]:.2f} -> {m.C[i+1, j]:.2f}  Tageskurse (ber.) {np.round(m.dC[k-2:k+2, j], 2)}")
# Renditeunterschied je Wert: Stundenkurse samt Dividenden gegen bereinigte Tageskurse
div = {}
for d, items in m.divs.items():
    for j, a in items: div.setdefault(j, []).append((d, a))
out = []
for j, s in enumerate(m.syms):
    v = np.flatnonzero(m.valid[:, j]); v = v[v >= i0]
    last = {}
    for i in v: last[int(m.bar_day[i])] = m.C[i, j]
    ds = sorted(last); k = [np.searchsorted(m.days, d) for d in ds]
    c = np.array([last[d] for d in ds]); q = 1.0
    for d, a in div.get(j, []):
        p = np.searchsorted(ds, d)
        if 0 < p < len(ds): q *= 1 + a / c[p]
    out.append((c[-1] / c[0] * q - m.dC[k[-1], j] / m.dC[k[0], j], s, c[-1] / c[0] * q - 1, m.dC[k[-1], j] / m.dC[k[0], j] - 1))
out.sort()
print("\nGesamtrendite Stundenkurse+Dividenden minus bereinigte Tageskurse, die größten:")
for x in out[:8] + out[-8:]: print("  %-9s Differenz %+.1f Punkte (Stunden %+.1f %%, Tage %+.1f %%)" % (x[1], x[0]*100, x[2]*100, x[3]*100))
print("Median der Differenz %.2f Punkte" % (np.median([x[0] for x in out])*100))
# Lücken in den Tageskursen
print("\nHandelstage mit Stundenkursen, aber ohne Tageskerze (Signal sieht den Vortag):")
s = Store(str(DB)); n = {}
for sym in m.syms:
    dd = {x for x, in s.q("SELECT day FROM bars_d WHERE sym=?", (sym,))}; hh = set(m.bar_day[m.valid[:, m.col[sym]]].tolist())
    for d in hh - dd: n.setdefault(d, []).append(sym)
for d in sorted(n): print("  ", market.date.fromordinal(d), len(n[d]), n[d][:5])
bad = sum(sum(x is None for x in raw(sy, "1d")["chart"]["result"][0]["indicators"]["quote"][0]["close"]) for sy in m.syms)
print("Leere Tageskerzen in der Yahoo-Antwort:", bad)
# _plausible: gelöschte Kerzen
print("\nVon _plausible verworfen:")
for sym in m.syms:
    a = np.array(s.q("SELECT ts,c FROM bars_h WHERE sym=? ORDER BY ts", (sym,)), float); ok = market._plausible(a[:, 1])
    for i in np.flatnonzero(~ok): print("  ", sym, market.local(int(a[i, 0])), a[max(0,i-1):i+2, 1])
