"""Prüft den Snapshot: Stimmen Stunden- und Tageskurse überein, sind Eröffnungen echt, Dividenden in Euro und nicht doppelt?"""
from lib import *

bad, gaps, stale, divrows = [], [], [], []
agg = {}
for sym, (name, kind, sp) in INFO.items():
    h, d = raw(sym, "1h"), raw(sym, "1d")
    if "error" in h or "error" in d or not h["chart"]["result"][0].get("timestamp"):
        bad.append((sym, name, (h.get("error") or d.get("error") or "keine Stundenkurse"))); continue
    H, D = h["chart"]["result"][0], d["chart"]["result"][0]
    hb, hd, hs, *_ = parse_chart(h); db, dd, ds, *_ = parse_chart(d)
    q = D["indicators"]["quote"][0]
    day = {day_of(t): (q["open"][i], q["close"][i], (q.get("volume") or {}) and q["volume"][i]) for i, t in enumerate(D["timestamp"]) if q["close"][i]}
    hv = H["indicators"]["quote"][0].get("volume") or [0]*len(H.get("timestamp") or [])
    vol = dict(zip(H["timestamp"], hv))
    first, last = {}, {}
    for b in hb:
        k = day_of(b[0]); first.setdefault(k, b); last[k] = b
    ks = [k for k in sorted(last) if k in day]
    r = np.array([last[k][4] / day[k][1] - 1 for k in ks])
    o = np.array([first[k][1] / day[k][0] - 1 for k in ks if day[k][0]])
    prev = [k for k in ks[1:]]
    same = np.mean([abs(first[k][1] / day[ks[i]][1] - 1) < 1e-6 for i, k in enumerate(prev)]) if prev else np.nan
    zero = np.mean([(vol.get(first[k][0]) or 0) == 0 for k in ks])
    agg[sym] = (kind, np.median(np.abs(r)), np.mean(np.abs(r) > .02), np.max(np.abs(r)), np.median(np.abs(o)), np.mean(np.abs(o) > .01), same, zero, len(hb), len(ks), np.median([ (day[k][1] or 0)*(day[k][2] or 0) for k in ks]))
    e1, e2 = dict(hd), dict(dd)
    lo = ks[0]
    if {k for k in e1} != {k for k in e2 if k >= day_of(H["timestamp"][0])}:
        gaps.append((sym, sorted(set(e1) ^ {k for k in e2 if k >= day_of(H['timestamp'][0])})))
    for k, a in dd:
        if k in day: divrows.append((sym, k, a, a / day[k][1]))
    if ds: stale.append((sym, ds, hs))
print("Keine Daten:", *bad, sep="\n  ")
print("Splits:", *stale, sep="\n  ")
print("Dividendentage 1h/1d verschieden:", len(gaps), gaps[:10])
print("\nSymbol  |Stunden- vs Tagesschluss| Median, Anteil>2%, Max | Eröffnung Median, >1% | Eröffnung==Vortagsschluss | Volumen 0 in 1. Stunde | Kerzen, Tage, Umsatz/Tag")
for s, a in sorted(agg.items(), key=lambda x: -x[1][2])[:25]:
    print(f"{s:9s} {a[1]*100:.3f} {a[2]*100:5.1f}% {a[3]*100:6.1f}% | {a[4]*100:.3f} {a[5]*100:5.1f}% | {a[6]*100:5.1f}% | {a[7]*100:5.1f}% | {a[8]} {a[9]} {a[10]:,.0f}")
A = np.array([x[1:] for x in agg.values()], float); kinds = np.array([x[0] for x in agg.values()])
us = np.array([s in {e[0] for e in __import__('simbroker.universe',fromlist=['GROUPS']).GROUPS['USA']} for s in agg])
for n, mk in (("alle", kinds != ""), ("Aktien Europa", (kinds == "stock") & ~us), ("US-Aktien Xetra", us), ("ETF usw.", kinds != "stock")):
    print(n, mk.sum(), "Median: Schlussabw. %.4f%%, Eröffnungsabw. %.4f%%, >1%% %.1f%%, Eröffnung=Vortagsschluss %.1f%%, Volumen0 %.1f%%, Umsatz/Tag %.0f" % tuple(np.nanmedian(A[mk][:, [0, 3, 4, 5, 6, 9]], 0) * [100, 100, 100, 100, 100, 1]))
    x = A[mk][:, 9]; print("   Umsatz/Tag 10%-Quantil", f"{np.quantile(x,.1):,.0f}")
big = sorted(divrows, key=lambda x: -x[3])[:12]
print("Größte Dividendenrenditen je Zahlung:", *[(s, day_, round(a, 3), f"{y*100:.1f}%") for s, day_, a, y in big], sep="\n  ")
