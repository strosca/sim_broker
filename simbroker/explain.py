"""Erklärt jede Strategie in einfachen Worten und zeigt sie an einem echten Trade des Bots."""
from types import SimpleNamespace

import numpy as np

from .strategies import BLENDS, ema, highest, lowest, sma, std

POOL = {"alle": "allen Aktien und großen Aktien-ETFs", "rohstoffe": "Gold, Silber, Öl und den anderen Rohstoffen", "breit": "allen ETFs, Anleihen und Rohstoffen", "aktien": "allen Aktien", "etf": "den großen Aktien-ETFs"}
TAKT = {1: "jeden Handelstag", 5: "zu Beginn jeder Woche", 21: "zu Beginn jedes Monats"}
places = lambda n: "in den stärksten Wert" if n == 1 else f"zu gleichen Teilen in die {n} stärksten"


def article(v, wert=""):
    """Idee, Regeln und Grenzen einer Variante mit ihren echten Einstellungen."""
    p, pool, takt = v.p, POOL.get(v.p.get("pool")), TAKT.get(v.p.get("takt"))
    alle = pool and pool.replace("allen", "alle", 1)
    slots = lambda: f"Er hält höchstens {p['top']} Werte gleichzeitig, jeder bekommt den gleichen Anteil am Geld." if p["top"] > 1 else "Er setzt alles auf einen einzigen Wert."
    f = v.family
    if f == "hold":
        out = (f"Dieser Bot kauft am ersten Tag {wert} und verkauft nie. Er zeigt, was du ganz ohne Strategie bekommen hättest.",
               ["Am Anfang wird das ganze Startbudget angelegt.", "Danach passiert nichts mehr, bis auf Dividenden, die gutgeschrieben werden."],
               "In langen Aufwärtsphasen, weil keine Gebühren anfallen und kein Anstieg verpasst wird.", "In einem Crash, denn er macht jeden Rückgang voll mit.")
    elif f == "momentum":
        out = ("Was zuletzt stark gestiegen ist, steigt oft noch eine Weile weiter. Darauf setzt dieser Bot: Er führt eine Bestenliste und hält immer deren Spitze.",
               [f"Er misst bei {pool}, wie stark der Kurs in den letzten {p['tage']} Handelstagen gestiegen ist" + (f", lässt dabei aber die letzten {p['pause']} Tage weg, weil kurze Ausschläge gern zurückkommen." if p["pause"] else "."),
                f"Er prüft die Liste {takt} und legt das Geld {places(p['top'])}. Werte, die gefallen sind, kauft er nie.",
                "Wer aus der Spitzengruppe fällt, wird verkauft und durch den Nachrücker ersetzt.",
                *(["Ruhige Werte bekommen mehr Geld als stark schwankende."] if p["risiko"] else [])],
               "In klaren Trends, wenn einzelne Branchen über Monate laufen.", "Bei plötzlichen Kehrtwenden: Die Gewinner von gestern fallen dann oft am stärksten.")
    elif f == "dual":
        out = ("Der Bot stellt zwei Fragen. Welcher ETF läuft am besten? Und läuft er überhaupt besser als Geld auf dem Konto? Nur bei zweimal Ja geht er ins Risiko.",
               [f"Er vergleicht {takt} die großen Aktien-ETFs nach ihrer Rendite der letzten {p['tage']} Handelstage.",
                f"Schlägt die Spitze den Geldmarkt, legt er das Geld {places(p['top'])}.",
                "Sonst wechselt er in den stärksten sicheren Hafen: Gold, Anleihen oder Geldmarkt."],
               "Wenn auf lange Trends lange Abschwünge folgen, denn dann steht er im Abschwung an der Seite.", "Bei kurzen, heftigen Einbrüchen, die sich sofort erholen. Dann verkauft er unten und kauft oben zurück.")
    elif f == "trend":
        out = ("Durchschnittskurse glätten das tägliche Hin und Her. Liegt der kurze Durchschnitt über dem langen, zeigt der Trend nach oben.",
               [f"Er berechnet für {alle} den Durchschnitt der letzten {p['kurz']} und der letzten {p['lang']} Tage.",
                "Er kauft, wenn der kurze Durchschnitt über dem langen liegt und der Kurs noch darüber steht.", "Er verkauft, sobald der kurze unter den langen fällt.", slots()],
               "Bei langen, ruhigen Aufwärtstrends. Gewinne laufen, Verluste werden abgeschnitten.", "Wenn Kurse seitwärts pendeln. Dann kreuzen sich die Linien oft und jeder Fehlalarm kostet Geld.")
    elif f in ("breakout", "hbreak"):
        unit = "Tage" if f == "breakout" else "Handelsstunden"
        out = ("Steigt ein Kurs über alles, was er in letzter Zeit erreicht hat, sind die alten Verkäufer aus dem Weg. Viele Trends beginnen genau so.",
               [f"Er merkt sich für {alle} das höchste Hoch der letzten {p['hoch']} {unit}.", "Er kauft, sobald der Kurs darüber schließt.",
                f"Er verkauft, wenn der Kurs unter das tiefste Tief der letzten {p['tief']} {unit} fällt.", slots()],
               "Wenn aus einer langen Ruhephase ein kräftiger Trend entsteht.", "Bei Fehlausbrüchen, die sofort wieder zurückfallen.")
    elif f == "high52":
        out = ("Werte nahe an ihrem Jahreshoch wirken teuer, laufen aber oft weiter, weil viele Anleger zu früh verkaufen.",
               [f"Er sucht in {pool} die Werte, die höchstens {p['abstand']} % unter ihrem Hoch der letzten 12 Monate stehen.",
                f"Er legt das Geld {takt} {places(p['top'])}, also in die mit dem kleinsten Abstand.", "Wer sich zu weit vom Hoch entfernt, fliegt raus."],
               "In stabilen Aufwärtsmärkten.", "Wenn der ganze Markt nach einem Hoch dreht.")
    elif f in ("rsi", "hrsi"):
        t = "" if f == "rsi" else "Stunden-"
        out = ("Auch gute Aktien fallen manchmal kurz und heftig. Dieser Bot kauft solche Rücksetzer und verkauft die Erholung. Der RSI zeigt mit 0 bis 100 an, wie stark ein Kurs gerade gefallen oder gestiegen ist.",
               [f"Er achtet bei {pool} nur auf Werte, die über ihrem langen Durchschnitt liegen, " + (f"hier {p['filter']} Tage." if f == "rsi" else "hier 450 Stunden."),
                f"Fällt der {t}RSI unter {p['kauf']}, kauft er.", f"Steigt der {t}RSI über {p['verkauf']}, verkauft er mit der Erholung.", slots()],
               "In Aufwärtsmärkten mit kurzen Schreckmomenten.", "Wenn der Rücksetzer der Anfang eines echten Absturzes ist.")
    elif f == "bollinger":
        out = ("Die meiste Zeit bewegt sich ein Kurs in einem Band um seinen Durchschnitt. Verlässt er es nach unten, war der Ausschlag oft übertrieben.",
               [f"Er zeichnet um den Durchschnitt der letzten {p['tage']} Tage ein Band, {str(p['breite']).replace('.', ',')} Mal so breit wie die übliche Schwankung.",
                f"Fällt ein Wert unter das Band und ist sein langer Trend intakt, kauft er.", "Er verkauft, sobald der Kurs den Durchschnitt wieder erreicht.", slots()],
               "In ruhigen Märkten, in denen Kurse pendeln.", "Wenn schlechte Nachrichten den Kurs dauerhaft senken.")
    elif f == "macd":
        out = ("Der MACD misst, ob ein Trend gerade schneller oder langsamer wird. Der Bot steigt ein, wenn der Schwung nach oben dreht.",
               [f"Er vergleicht einen schnellen Durchschnitt ({p['kurz']} Tage) mit einem langsamen ({p['lang']} Tage) und glättet den Abstand über {p['signal']} Tage.",
                f"Dreht der Schwung bei einem Wert ins Plus und steht der Kurs über seinem 100-Tage-Schnitt, kauft er.", "Dreht der Schwung ins Minus, verkauft er.", slots()],
               "Am Anfang neuer Aufwärtswellen.", "In nervösen Märkten, in denen der Schwung ständig dreht.")
    elif f == "lowvol":
        out = ("Langweilige Aktien bringen oft mehr, als ihr Risiko erwarten lässt. Dieser Bot sucht ruhige Werte, die trotzdem steigen.",
               [f"Er misst bei {pool} die Schwankung der letzten {p['tage']} Tage.", "Er streicht alle Werte, die im letzten halben Jahr gefallen sind.",
                f"Zu Beginn jedes Monats verteilt er das Geld auf die {p['top']} ruhigsten. Je ruhiger, desto größer der Anteil."],
               "In unsicheren Zeiten, weil er weniger mitschwankt.", "In wilden Rallys. Da hängen ihn Technologiewerte ab.")
    elif f == "factors":
        w = [("Momentum: der Anstieg im letzten halben Jahr", p["w_momentum"]), ("Trend: der Abstand zum 200-Tage-Schnitt", p["w_trend"]), ("Ruhe: wenig Schwankung", p["w_ruhe"]), ("Rücksetzer: in den letzten Tagen gefallen", p["w_dip"])]
        out = ("Statt auf ein Merkmal zu setzen, vergibt dieser Bot Punkte für mehrere und kauft die mit der höchsten Summe.",
               ["Diese Merkmale zählen: " + "; ".join(f"{t} ({x}-fach)" for t, x in w if x) + ".", "Nur Werte über ihrem 200-Tage-Schnitt kommen infrage.", f"Er legt das Geld {takt} {places(p['top'])}."],
               "Auf Dauer ausgeglichener als ein einzelnes Merkmal.", "Wenn alle Merkmale gleichzeitig versagen, etwa bei einem schnellen Wechsel der Lieblingsbranchen.")
    elif f == "learner":
        out = ("Dieser Bot bekommt keine feste Regel. Er schaut sich an, welche Merkmale in der Vergangenheit vor steigenden Kursen auftraten, und leitet daraus selbst eine Formel ab.",
               [f"Zu Beginn jedes Monats lernt er neu aus den letzten {p['gedaechtnis']} Handelstagen. Er nutzt 11 Merkmale wie Anstieg, Schwankung und RSI.",
                f"Damit schätzt er, welche Aktien in den nächsten {p['horizont']} Tagen besser laufen als der Rest.", f"Zu Beginn jeder Woche legt er das Geld {places(p['top'])}, aber nur bei positiver Prognose."],
               "Wenn die Muster der letzten Monate anhalten.", "Wenn sich der Markt ändert. Dann passt das Gelernte erst einmal nicht mehr.")
    elif f == "season":
        out = (f"Rund um den Monatswechsel fließt viel frisches Geld an die Börse, etwa aus Gehältern und Sparplänen. Dieser Bot hält {wert} nur in diesen Tagen.",
               [f"Er kauft ab dem {p['ab']}. eines Monats.", f"Er hält bis zum {p['bis']}. des Folgemonats und verkauft danach.", "Den Rest des Monats liegt das Geld bereit."],
               "Wenn der Effekt auftritt. Außerdem ist er selten investiert und schwankt darum wenig.", "Wenn die großen Anstiege mitten im Monat passieren.")
    elif f == "zahlen":
        w = [("günstig", p["w_guenstig"], "Günstig: Buchwert und Gewinn im Verhältnis zum heutigen Kurs."), ("profitabel", p["w_gut"], "Profitabel: Bruttogewinn je Bilanzsumme und Gewinn je Eigenkapital."),
             ("stabil", p["w_stabil"], "Stabil: wenig Schulden im Verhältnis zur Bilanzsumme."), ("Momentum", p["w_momentum"], "Momentum: der Anstieg der letzten zwölf Monate ohne den letzten.")]
        out = ("Dieser Bot liest Jahresberichte statt nur Kurse. Er vergleicht, was eine Firma verdient und besitzt, mit dem, was sie an der Börse kostet. Dafür braucht er keine KI, nur Teilen und Sortieren.",
               ["Er vergibt für jede Aktie 0 bis 100 Punkte nach ihrem Rang: " + ", ".join(f"{n} ({x}-fach)" for n, x, _ in w if x) + ".", *(t for _, x, t in w if x),
                "Banken und Versicherer vergleicht er nur untereinander, weil ihre Bilanzen anders aussehen.",
                "Einen Jahresbericht darf er erst 120 Tage nach dem Stichtag kennen. So rechnet er auch rückwirkend nur mit Zahlen, die damals schon veröffentlicht waren.",
                f"Zu Beginn jedes Quartals legt er das Geld {places(p['top']).replace('stärksten', 'besten')}."],
               "Wenn Anleger wieder auf Gewinne und Preise achten statt auf Geschichten.", "Wenn billige Firmen zu Recht billig sind, oder wenn sehr teure Wachstumswerte den Markt anführen.")
    elif f == "residual":
        out = ("Manche Aktien steigen nur, weil alles steigt. Dieser Bot rechnet den Gesamtmarkt heraus und kauft, was aus eigener Kraft vorn liegt.",
               [f"Er misst über {p['fenster']} Handelstage, wie stark jede Aktie am Durchschnitt aller Aktien hängt.", "Was im letzten Jahr darüber hinaus dazukam, teilt er durch die Schwankung. Den letzten Monat lässt er weg.",
                f"Zu Beginn jedes Monats legt er das Geld {places(p['top'])}."],
               "Wenn einzelne Firmen eigene gute Nachrichten haben.", "Wenn der ganze Markt stark steigt. Dann fehlt ihm der Rückenwind der anderen.")
    elif f == "frog":
        out = ("Einen Sprung nach oben bemerkt jeder sofort. Viele kleine Schritte fallen kaum auf, darum reagieren Anleger zu spät und der Anstieg geht weiter.",
               [f"Er sucht die {p['auswahl']} Aktien, die im letzten Jahr am stärksten gestiegen sind. Den letzten Monat lässt er weg.", "Er zählt, an wie vielen Tagen jede davon im Plus war.",
                f"Zu Beginn jedes Monats kauft er die {p['top']} mit den meisten Gewinntagen."],
               "In ruhigen Aufwärtstrends.", "Wenn der Markt plötzlich dreht und gerade die Dauerläufer verkauft werden.")
    elif f == "steady":
        out = ("Momentum bringt viel, stürzt aber manchmal heftig ab. Kurz vorher schwanken die Kurse meist schon stark. Dann nimmt dieser Bot Geld heraus.",
               [f"Zu Beginn jedes Monats wählt er die {p['top']} Aktien, die im letzten Jahr am stärksten gestiegen sind. Den letzten Monat lässt er weg.", "Er misst, wie stark seine Auswahl im letzten halben Jahr geschwankt hat.",
                f"Lag das über {p['ziel']} % im Jahr, legt er entsprechend weniger an. Bei doppelter Schwankung nur die Hälfte."],
               "Vor und in turbulenten Zeiten.", "In wilden Rallys, denn da ist er nur zum Teil dabei.")
    elif f == "nomax":
        out = ("Aktien mit riesigen Tagessprüngen wirken wie Lottoscheine. Viele zahlen zu viel dafür. Dieser Bot kauft das Gegenteil.",
               ["Er sucht für jede Aktie den größten Tagesgewinn des letzten Monats.", f"Zu Beginn jedes Monats kauft er die {p['top']} mit den kleinsten Sprüngen."],
               "Wenn die Luft aus heiß gelaufenen Aktien entweicht.", "In Rallys, die gerade von den Springern angeführt werden. Außerdem wechselt er oft, das kostet Gebühren.")
    elif f == "lowbeta":
        out = ("Das Beta sagt, wie stark eine Aktie mitgeht, wenn sich der Markt bewegt. Bei 0,5 macht sie nur die halbe Bewegung mit. Solche Aktien sind oft unterschätzt.",
               [f"Er misst das Beta jeder Aktie über {p['tage']} Handelstage gegen den Durchschnitt aller Aktien.", f"Zu Beginn jedes Monats kauft er die {p['top']} mit dem niedrigsten."],
               "In fallenden und in nervösen Märkten.", "Wenn alles steigt, denn er macht den Anstieg nur teilweise mit.")
    elif f == "reversal":
        out = ("Nach einem schlechten Monat folgt bei vielen Aktien eine Gegenbewegung. Dieser Bot kauft die Verlierer und hofft auf die Erholung.",
               [f"Zu Beginn jedes Monats kauft er die {p['top']} Aktien, die in den letzten 21 Handelstagen am meisten verloren haben.", "Einen Monat später tauscht er sie gegen die nächsten Verlierer."],
               "Wenn der Markt übertreibt und schnell wieder dreht.", "Wenn die Verlierer weiter verlieren. Weil er ständig wechselt, zahlt er auch viele Gebühren.")
    elif f == "tsmom":
        out = ("Dieser Bot fragt nicht, wer am besten läuft, sondern bei jedem Markt einzeln: Steht er höher als vor einem Jahr? Nur dann ist er dabei.",
               [f"Er prüft bei {POOL['breit']} die Rendite der letzten {p['tage']} Handelstage.", f"Zu Beginn jedes Monats kauft er die {p['top']} mit dem ruhigsten Anstieg. Ruhige Märkte bekommen mehr Geld.", "Steigen weniger als so viele, bleibt der Rest Bargeld."],
               "Bei langen Trends in verschiedenen Märkten, auch wenn Aktien gerade fallen.", "Bei schnellen Kehrtwenden, denn er schaut nur einmal im Monat.")
    elif f == "faber":
        out = (f"Große Abstürze passieren meist, wenn der Kurs schon unter seinem langen Durchschnitt liegt. Dann hält dieser Bot {wert} nicht mehr.",
               [f"Zu Beginn jedes Monats vergleicht er den Kurs mit dem Durchschnitt der letzten {p['tage']} Handelstage, das sind rund {round(p['tage'] / 21)} Monate.", f"Liegt der Kurs darüber, hält er {wert}.", "Liegt er darunter, legt er alles in einen Geldmarkt-ETF."],
               "In langen Abschwüngen wie 2000 bis 2003 oder 2008.", "Bei kurzen Einbrüchen. Dann verkauft er unten und kauft teurer zurück.")
    elif f == "volmarkt":
        out = (f"Unruhige Wochen kommen selten allein. Dieser Bot hält {wert}, nimmt aber Geld heraus, sobald die Kurse stark schwanken.",
               ["Zu Beginn jedes Monats misst er die Schwankung der letzten 21 Handelstage.", f"Bis {p['ziel']} % im Jahr ist er voll investiert. Bei doppelter Schwankung bleibt nur ein Viertel im Markt.", "Der Rest liegt in einem Geldmarkt-ETF."],
               "In langen, unruhigen Abschwüngen.", "Wenn sich der Markt mitten in der Unruhe schnell erholt.")
    elif f == "hema":
        out = ("Wie die Trendfolge, aber mit Stundenkursen. Der Bot reagiert dadurch viel schneller.",
               [f"Er vergleicht bei {pool} den Durchschnitt der letzten {p['kurz']} Stunden mit dem der letzten {p['lang']}.",
                f"Liegt der kurze um mehr als {p['puffer']} Promille über dem langen, kauft er.", "Fällt er entsprechend darunter, verkauft er. Der Puffer verhindert ständiges Hin und Her.", slots()],
               "Bei kräftigen Bewegungen über mehrere Tage.", "In Seitwärtsphasen. Viele Trades bedeuten viele Gebühren, das trifft kleine Budgets hart.")
    elif f == "follow":
        n = p["anzahl"]
        out = ("Dieser Bot hat keine eigene Meinung. Er schaut auf die anderen Bots und kopiert, wer zuletzt vorn lag.",
               [f"Er vergleicht zu Beginn jeder Woche alle Bots ohne Hebel nach ihrer Rendite der letzten {p['tage']} Handelstage.",
                "Er übernimmt das Portfolio des besten." if n == 1 else f"Er verteilt sein Geld auf die Portfolios der {n} besten.", "Bots im Minus kopiert er nicht. Ihr Anteil bleibt Bargeld."],
               "Wenn gute Strategien eine Zeit lang gut bleiben.", "Wenn die Führung ständig wechselt. Dann springt er immer zu spät auf.")
    elif f == "sweet":
        out = ("Wie „Folge den Besten“, aber mit einem anderen Maßstab. Kopiert wird nicht, wer am meisten verdient hat, sondern wer für seine Rückschläge am meisten verdient hat.",
               [f"Er teilt zu Beginn jeder Woche für jeden Bot ohne Hebel die Rendite der letzten {p['tage']} Handelstage durch den größten Rückgang in dieser Zeit.",
                f"Er verteilt sein Geld auf die Portfolios der {p['anzahl']} mit dem höchsten Ergebnis." if p["anzahl"] > 1 else "Er übernimmt das Portfolio mit dem höchsten Ergebnis.", "Bots im Minus kopiert er nicht."],
               "Wenn ruhige Gewinner auch weiter ruhig gewinnen.", "In einer plötzlichen Wende, die auch die bisher ruhigen Bots trifft.")
    else:
        names = [t for t, _, _ in BLENDS[p["mix"]][1]]
        out = ("Verschiedene Strategien machen selten zur gleichen Zeit Fehler. Dieser Bot teilt sein Geld auf mehrere auf, damit sich Rückschläge teilweise ausgleichen.",
               [f"Das Geld ist zu gleichen Teilen auf {len(names)} Strategien verteilt: " + ", ".join(names) + ".", "Jede entscheidet weiter für sich nach ihren eigenen Regeln.", "Halten zwei denselben Wert, wird die Position entsprechend größer."],
               "Über wechselnde Marktphasen hinweg, weil fast immer ein Teil funktioniert.", "Im Vergleich zum Spitzenreiter: Eine Mischung liegt nie ganz vorn, weil sie auch die schwächeren Teile trägt.")
    idea, steps, good, bad = out
    if v.lev > 1:
        steps = [*steps, f"Er handelt mit {v.lev}-fachem Hebel, also mit geliehenem Geld. Gewinne, Verluste und Zinsen fallen entsprechend größer aus."]
    return {"idea": idea, "steps": steps, "good": good, "bad": bad}


def lines(v, m, j):
    """Die Linien, nach denen der Bot bei einem Wert entscheidet."""
    p, tf = v.p, v.tf
    one = SimpleNamespace(cache={}, **{k: getattr(m, k)[:, [j]] for k in ("dC", "dH", "dL", "C", "H", "L")})
    with np.errstate(all="ignore"):
        if v.family == "trend":
            out = [(f"Schnitt {p['kurz']} Tage", sma(one, tf, p["kurz"])), (f"Schnitt {p['lang']} Tage", sma(one, tf, p["lang"]))]
        elif v.family == "hema":
            out = [(f"Schnitt {p['kurz']} Stunden", ema(one, tf, p["kurz"])), (f"Schnitt {p['lang']} Stunden", ema(one, tf, p["lang"]))]
        elif v.family in ("breakout", "hbreak"):
            out = [("Altes Hoch", highest(one, tf, p["hoch"])), ("Altes Tief", lowest(one, tf, p["tief"]))]
        elif v.family == "bollinger":
            mid = sma(one, tf, p["tage"])
            out = [("Durchschnitt", mid), ("Unteres Band", mid - p["breite"] * std(one, tf, p["tage"]))]
        elif v.family == "macd":
            out = [(f"Schnitt {p['kurz']} Tage", ema(one, tf, p["kurz"])), (f"Schnitt {p['lang']} Tage", ema(one, tf, p["lang"]))]
        elif v.family == "faber":
            out = [(f"Schnitt {p['tage']} Tage", sma(one, tf, p["tage"]))]
        elif v.family == "high52":
            out = [("Jahreshoch", highest(one, tf, 251))]
        elif v.family in ("rsi", "hrsi"):
            n = p["filter"] if v.family == "rsi" else 450
            out = [("Langer Durchschnitt", sma(one, tf, n))]
        else:
            out = []
    return [(name, a[:, 0]) for name, a in out]


def trips(rows):
    """Abgeschlossene Runden aus Kauf und Verkauf je Wert. rows: (ts, sym, side, qty, px, pnl) nach Zeit."""
    open_, out = {}, []
    for ts, sym, side, qty, px, pnl in rows:
        t = open_.setdefault(sym, {"sym": sym, "start": ts, "buy": px, "qty": 0.0, "cost": 0.0, "pnl": 0.0})
        if side == "B":
            t["qty"] += qty
            t["cost"] += qty * px
        else:
            t["qty"] -= qty
            t["pnl"] += pnl or 0
            if t["qty"] <= 1e-6 * max(qty, 1):
                out.append({**t, "end": ts, "sell": px, "ret": t["pnl"] / max(t["cost"], 1)})
                del open_[sym]
    return out
