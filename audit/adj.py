"""Bereinigungsfaktoren (adjclose/close) und Lücken bei auffälligen Werten."""
from lib import *
for s in ("NOV.DE", "NOT.DE", "TKA.DE", "CON.DE", "LAR0.DE", "UPAB.DE", "CTP2.DE", "LLY.DE"):
    b, dv, sp, *_ = parse_chart(raw(s, "1d")); h, *_ = parse_chart(raw(s, "1h"))
    prev = None; print(s, "Dividenden", [(str(market.date.fromordinal(d)), round(a, 2)) for d, a in dv][-6:])
    for t, o, hi, lo, c, f in b:
        if prev and abs(f / prev - 1) > .06: print("   Faktor springt", market.local(t).date(), f"{prev:.3f} -> {f:.3f}")
        prev = f
    last = {}
    for x in h: last[day_of(x[0])] = x[4]
    q = [(day_of(x[0]), last[day_of(x[0])] / x[4]) for x in b if day_of(x[0]) in last]
    st = None
    for d, r in q:
        g = round(r, 1)
        if g != st: print("   Stunden/Tag", market.date.fromordinal(d), round(r, 3)); st = g
