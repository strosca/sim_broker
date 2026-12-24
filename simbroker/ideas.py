"""Was die besten Bots gerade halten, warum, wann sie wieder verkaufen und wie gut das bisher ankam.

Alles hier stammt aus den Regeln und Trades der Bots. Einzige Ausnahme ist guard(): Das ist ein
allgemeiner Abstand nach Schwankung für alle, die einen Stop setzen möchten, und wird auch so benannt.
"""
from types import SimpleNamespace

import numpy as np

from .strategies import COPIES, ema

META = (*COPIES, "blend")  # setzen sich aus anderen Bots zusammen, zählen also nicht als eigene Meinung
AHEAD = 21      # Handelstage, über die eine Idee bewertet wird
WHEN = {1: "jeden Handelstag", 5: "am ersten Handelstag jeder Woche", 21: "am ersten Handelstag jedes Monats", 63: "am ersten Handelstag jedes Quartals"}


def column(m, j):
    """Kleiner Markt mit nur einem Wert. Die letzten 1500 Stunden reichen für alle Durchschnitte."""
    c = lambda a, n=None: a[-n:, j:j + 1] if n else a[:, j:j + 1]
    return SimpleNamespace(dC=c(m.dC), dH=c(m.dH), dL=c(m.dL), C=c(m.C, 1500), H=c(m.H, 1500), L=c(m.L, 1500), cache={})


def exit_rule(v, one, kind="stock"):
    """Wann verkauft dieser Bot? Liefert {kind, px, text, top}. top: So viele Werte hält er höchstens, falls er nach Rang auswählt.

    kind: 'stop' fällt der Kurs bis px, verkauft er. 'target' steigt er bis px, verkauft er.
    'rule' kein fester Kurs. px gilt für den Schluss der nächsten Kerze.
    """
    p, f = v.p, v.family
    tf = v.tf
    c = one.dC if tf == "d" else one.C
    unit = "Tage" if tf == "d" else "Handelsstunden"
    last = float(c[-1, 0])
    val = lambda a: float(a[-1, 0])

    def out(kind, text, px=None, top=None):
        if px is not None and not (np.isfinite(px) and 0 < px):
            px = None
        return {"kind": kind if px is not None else "rule", "px": px, "text": text, "top": top}

    if f in ("breakout", "hbreak"):
        n = p["tief"]
        # Die nächste Kerze vergleicht sich mit dem tiefsten Tief einschließlich der jetzigen
        px = float((one.dL if tf == "d" else one.L)[-n:, 0].min())
        return out("stop", f"fällt der Kurs unter sein tiefstes Tief der letzten {n} {unit}", px)
    if f == "trend":
        k, l = p["kurz"], p["lang"]
        a, b = float(c[-(k - 1):, 0].sum()), float(c[-(l - 1):, 0].sum())
        px = (b / l - a / k) / (1 / k - 1 / l)
        return out("stop", f"fällt der {k}-Tage-Schnitt unter den {l}-Tage-Schnitt. Der Kurs gilt für einen Sturz an einem Tag, bei langsamem Rückgang steigt der Bot schon höher aus", px if px < last else None)
    if f == "hema":
        k, l, band = 2 / (p["kurz"] + 1), 2 / (p["lang"] + 1), p["puffer"] / 1000
        a, b = val(ema(one, "h", p["kurz"])), val(ema(one, "h", p["lang"]))
        q = 1 - band  # Verkauf, sobald kurz <= q * lang
        px = (q * b * (1 - l) - a * (1 - k)) / (k - q * l)
        return out("stop", f"fällt der {p['kurz']}-Stunden-Schnitt unter den {p['lang']}-Stunden-Schnitt. Der Kurs gilt für einen Sturz in einer Stunde, bei langsamem Rückgang steigt der Bot schon höher aus", px if px < last else None)
    if f == "bollinger":
        n = p["tage"]
        return out("target", f"erreicht der Kurs wieder seinen {n}-Tage-Schnitt", float(c[-(n - 1):, 0].mean()))
    if f in ("rsi", "hrsi"):
        n, x = p["rsi"], p["verkauf"]
        d = np.diff(c[:, 0])
        up = dn = np.nan
        for y in d[np.isfinite(d)]:  # wie _smooth in strategies.py
            u, w = max(y, 0), max(-y, 0)
            up, dn = (u, w) if np.isnan(up) else (up + (u - up) / n, dn + (w - dn) / n)
        need = x / (100 - x) * dn * (1 - 1 / n)
        step = (need - up * (1 - 1 / n)) * n
        return out("target", f"steigt der RSI über {x}, der Rücksetzer ist dann aufgeholt", last + step if step > 0 else None)
    if f == "macd":
        return out("rule", "verliert der Trend an Schwung und der MACD dreht ins Minus")
    if f == "season":
        return out("rule", f"nach dem {p['bis']}. des Monats")
    if f == "hold":
        return out("rule", "gar nicht, er hält dauerhaft")
    if f in COPIES:
        return out("rule", "wenn die Bots, die er nachmacht, nicht mehr vorn liegen oder selbst verkaufen. Geprüft wird " + WHEN[5])
    if f == "blend":
        return out("rule", "wenn die Teilstrategie verkauft, die den Wert ausgesucht hat")
    if f == "dual" and kind == "safe":
        return out("rule", "sobald wieder genug Aktien-ETFs steigen. Bis dahin parkt er das Geld hier. Geprüft wird " + WHEN[p["takt"]])
    when = WHEN[p.get("takt", {"learner": 5, "zahlen": 63}.get(f, 21))]
    if f in ("faber", "volmarkt") and kind == "safe":
        return out("rule", f"sobald der ETF wieder an der Reihe ist. Bis dahin liegt das Geld hier im Geldmarkt. Geprüft wird {when}")
    if f == "faber":
        n = p["tage"]
        return out("stop", f"schließt der Kurs unter seinem {n}-Tage-Schnitt. Geprüft wird {when}", float(c[-(n - 1):, 0].mean()) if len(c) >= n else None)
    if f == "volmarkt":
        return out("rule", f"in Teilen, je unruhiger der Markt wird. Geprüft wird {when}")
    if f == "tsmom":
        return out("stop", f"liegt der Kurs unter dem Stand von vor {p['tage']} Handelstagen oder steigen {p['top']} andere Werte ruhiger. Geprüft wird {when}", float(c[-p["tage"], 0]) if len(c) >= p["tage"] else None)
    if f == "high52":
        px = float(max(np.nanmax(one.dH[-251:, 0]), last)) * (1 - p["abstand"] / 100)
        return out("stop", f"liegt der Kurs mehr als {p['abstand']} % unter dem Jahreshoch oder sind {p['top']} andere Werte näher dran. Geprüft wird {when}", px)
    what = {"momentum": "stärksten", "dual": "stärksten", "lowvol": "ruhigsten", "factors": "besten nach Punkten", "learner": "besten nach Prognose",
            "zahlen": "besten nach Firmenzahlen", "residual": "stärksten unabhängig vom Markt", "frog": "stetigsten", "steady": "stärksten", "nomax": "ruhigsten nach Tagessprüngen",
            "lowbeta": "unabhängigsten vom Markt", "reversal": "größten Verlierern des Monats"}.get(f, "besten")
    top = p["top"]
    return out("rule", (f"wenn der Wert nicht mehr zu den {top} {what} gehört." if top > 1 else "wenn ein anderer Wert vorn liegt.") + f" Geprüft wird {when}", top=top)


def reason(v, note, place):
    """Warum hält der Bot den Wert? Ein kurzer Satz aus seiner eigenen Messgröße."""
    f = v.family
    if f == "learner" and place:
        return f"Platz {place} in der Prognose für die nächsten {v.p['horizont']} Tage"
    if f == "factors" and place:
        parts = [n for k, n in (("w_momentum", "Momentum"), ("w_trend", "Trend"), ("w_ruhe", "Ruhe"), ("w_dip", "Rücksetzer")) if v.p[k]]
        return f"Platz {place} nach Punkten für {', '.join(parts)}"
    if f in ("momentum", "dual", "steady", "reversal", "tsmom"):
        return f"Kurs {note}" + (f", Platz {place}" if place else "")
    return note


def guard(one):
    """Abstand nach Schwankung: höchster Schluss der letzten 22 Tage minus drei durchschnittliche Tagesspannen."""
    h, l, c = one.dH[-23:, 0], one.dL[-23:, 0], one.dC[-23:, 0]
    if len(c) < 23 or not np.isfinite(c).all():
        return None
    span = np.maximum(h[1:], c[:-1]) - np.minimum(l[1:], c[:-1])
    px = float(c[1:].max() - 3 * np.nanmean(span))
    return px if 0 < px else None


def holdings(m, trades, days):
    """Bestand zum Schluss jedes Tages [Tag, Wert] als Ja/Nein. trades: [(Tag, Spalte, Stück mit Vorzeichen)]."""
    dq = np.zeros((len(days) + 1, len(m.syms)))
    for d, j, q in trades:
        dq[np.searchsorted(days, d), j] += q
    return np.cumsum(dq, 0)[:-1] > 1e-6


def record(m, days, E, H, kinds, meta, bench):
    """Wie liefen frühere Ideen? Jede Woche zählt nur, was damals schon bekannt war.

    E: Kapital [Bot, Tag], H: Bestand [Bot, Tag, Wert], kinds: Strategieart je Bot, meta: kopiert der Bot andere?
    Gekauft wird gedanklich zum Schluss des Folgetags und AHEAD Handelstage gehalten.
    """
    row = np.searchsorted(m.days, days)
    cases = {"some": [], "broad": []}
    for t in range(42, len(days), 5):
        r = row[t] + 1
        if r + AHEAD >= len(m.dC):
            break
        best = np.argsort(-np.nan_to_num(E[:, t], nan=-1), kind="stable")[:10]
        n = H[best, t].sum(0)
        own = [i for i in best if not meta[i]]
        art = sum((H[[i for i in own if kinds[i] == k], t].any(0)).astype(int) for k in {kinds[i] for i in own}) if own else np.zeros(len(n), int)
        fwd = m.dC[r + AHEAD] / m.dC[r] - 1
        stock = (m.kinds == "stock") & np.isfinite(fwd)
        for key, mask in (("some", n >= 3), ("broad", (n >= 4) & (art >= 3))):
            mask = mask & np.isfinite(fwd)
            if mask.any():
                cases[key].append((fwd[mask], float(fwd[bench]), float(fwd[stock].mean())))
    out = {}
    for key, c in cases.items():
        if len(c) < 8:
            continue
        x = np.concatenate([a for a, _, _ in c])
        ref = np.concatenate([np.full(len(a), b) for a, b, _ in c])
        # Wochen gleich gewichten, damit eine Woche mit vielen Werten nicht alles bestimmt
        out[key] = {"n": len(x), "weeks": len(c), "mean": float(np.mean([a.mean() for a, _, _ in c])), "bench": float(np.mean([b for _, b, _ in c])),
                    "all": float(np.mean([s for _, _, s in c])), "beat": float((x > ref).mean()), "up": float((x > 0).mean()),
                    "low": float(np.quantile(x, 0.1)), "high": float(np.quantile(x, 0.9))}
    return out


def pros_cons(x):
    """Gründe dafür und dagegen, jeder mit seiner Zahl. x: Angaben aus Service.ideas."""
    pro, con = [], []
    pc = lambda v: f"{v * 100:+.0f} %".replace("-", "−")
    if x["kinds"] >= 3:
        pro.append(f"{x['kinds']} verschiedene Strategiearten kommen auf denselben Wert.")
    elif x["own"] and x["kinds"] == 1:
        con.append("Alle eigenständigen Bots dahinter nutzen dieselbe Strategieart, das ist im Grunde eine einzige Meinung.")
    if not x["own"]:
        con.append("Nur Bots halten ihn, die andere Bots nachmachen.")
    if x["late"] is not None:
        if x["late"] > 0.1:
            con.append(f"Die Bots sind im Schnitt schon {pc(x['late'])} vorn. Wer jetzt kauft, hat diesen Anstieg verpasst.")
        elif x["late"] < -0.03:
            con.append(f"Die Bots liegen mit diesem Wert im Schnitt {pc(x['late'])} zurück.")
        else:
            pro.append(f"Der Kurs liegt noch nah am Einstieg der Bots ({pc(x['late'])}).")
    if x["trend"] is not None and abs(x["trend"]) >= 0.02:
        (pro if x["trend"] > 0 else con).append(f"Der Kurs liegt {abs(x['trend']) * 100:.0f} % {'über' if x['trend'] > 0 else 'unter'} dem Schnitt der letzten 200 Tage.")
    if x["vol"] is not None and x["vol"] > 0.4:
        con.append(f"Er schwankt stark: {x['vol'] * 100:.0f} % im Jahr, der MSCI World kommt auf {x['bench_vol'] * 100:.0f} %.")
    elif x["vol"] is not None and x["vol"] < 0.22:
        pro.append(f"Er schwankt wenig: {x['vol'] * 100:.0f} % im Jahr.")
    if x["leaving"]:
        con.append(f"{x['leaving']} {'Bots würden' if x['leaving'] > 1 else 'Bot würde'} ihn nach heutigem Stand beim nächsten Prüftermin verkaufen, weil andere Werte vorbeigezogen sind.")
    if x["selling"]:
        con.append(f"{x['selling']} {'Bots verkaufen' if x['selling'] > 1 else 'Bot verkauft'} zur nächsten Kerze.")
    if x["buying"]:
        pro.append(f"{x['buying']} {'Bots kaufen' if x['buying'] > 1 else 'Bot kauft'} zur nächsten Kerze.")
    return pro, con
