"""Reiter Labs: Welche Forschung hinter welcher Methode steht und was die Bots hier daraus machen.

Jeder Befund gibt nur wieder, was in der verlinkten Zusammenfassung steht. level sagt, wie gut die Methode belegt ist:
'ja' mehrfach veröffentlicht und bestätigt, 'offen' umstritten oder hier nur in Anlehnung gebaut, 'nein' in Studien ohne Wert nach Kosten, 'eigen' ohne Studie.
"""
REPEC = "https://ideas.repec.org/"
P = {
    "momentum": ("Jegadeesh, Titman 1993", REPEC + "a/bla/jfinan/v48y1993i1p65-91.html"),
    "high52": ("George, Hwang 2004", "https://doi.org/10.1111/j.1540-6261.2004.00695.x"),
    "trend": ("Moskowitz, Ooi, Pedersen 2012", "https://econpapers.repec.org/RePEc:eee:jfinec:v:104:y:2012:i:2:p:228-250"),
    "steady": ("Barroso, Santa-Clara 2015", "https://econpapers.repec.org/RePEc:eee:jfinec:v:116:y:2015:i:1:p:111-120"),
    "max": ("Bali, Cakici, Whitelaw 2011", REPEC + "a/eee/jfinec/v99y2011i2p427-446.html"),
    "frog": ("Da, Gurun, Warachka 2014", REPEC + "a/oup/rfinst/v27y2014i7p2171-2218..html"),
    "residual": ("Blitz, Huij, Martens 2011", REPEC + "a/eee/empfin/v18y2011i3p506-521.html"),
    "beta": ("Frazzini, Pedersen 2010", REPEC + "p/nbr/nberwo/16601.html"),
    "season": ("McConnell, Xu 2008", REPEC + "a/taf/ufajxx/v64y2008i2p49-64.html"),
    "reversal": ("Jegadeesh 1990", "https://econpapers.repec.org/RePEc:bla:jfinan:v:45:y:1990:i:3:p:881-98"),
    "faber": ("Faber, Fassung 2013", "https://mebfaber.com/wp-content/uploads/2016/05/SSRN-id962461.pdf"),
    "volmarkt": ("Moreira, Muir 2016", "https://www.nber.org/papers/w22208"),
    "volcontra": ("Gegenstudie: Cederburg u. a. 2020", REPEC + "a/eee/jfinec/v138y2020i1p95-117.html"),
    "ml": ("Gu, Kelly, Xiu 2018", REPEC + "p/nbr/nberwo/25398.html"),
    "lowvol": ("Blitz, van Vliet 2007", REPEC + "p/ems/eureri/10460.html"),
    "dual": ("Antonacci 2012", "https://alphaarchitect.com/2012/07/risk-premia-harvesting-through-momentum/"),
    "rules": ("Bajgrowicz, Scaillet 2012", REPEC + "a/eee/jfinec/v106y2012i3p473-491.html"),
    "intraday": ("Marshall, Cahan, Cahan 2008", REPEC + "a/eee/empfin/v15y2008i2p199-210.html"),
    "value": ("Fama, French 1992", REPEC + "a/bla/jfinan/v47y1992i2p427-65.html"),
    "profit": ("Novy-Marx 2013", REPEC + "a/eee/jfinec/v108y2013i1p1-28.html"),
    "quality": ("Asness, Frazzini, Pedersen 2019", "https://econpapers.repec.org/article/sprreaccs/v_3a24_3ay_3a2019_3ai_3a1_3ad_3a10.1007_5fs11142-018-9470-2.htm"),
    "both": ("Asness, Moskowitz, Pedersen 2013", "https://www.aqr.com/library/journal-articles/value-and-momentum-everywhere"),
    "carhart": ("Carhart 1997", REPEC + "a/bla/jfinan/v52y1997i1p57-82.html"),
    "decay": ("McLean, Pontiff 2016", "https://rpc.cfainstitute.org/research/cfa-digest/2016/06/does-academic-research-destroy-stock-return-predictability-digest-summary"),
}


def fam(*names):
    return lambda v: v.family in names


def numbers(g, q, s, m):
    want = tuple(bool(x) for x in (g, q, s, m))
    return lambda v: v.family == "zahlen" and tuple(v.p[k] > 0 for k in ("w_guenstig", "w_gut", "w_stabil", "w_momentum")) == want


# (Titel, Beleg, Quellen, Befund, Umsetzung hier, welche Bots)
METHODS = [
    ("Günstige Firmen", "ja", ["value"], "Größe einer Firma und Buchwert im Verhältnis zum Börsenwert erklären zusammen gut, warum sich Aktien im Schnitt verschieden entwickeln.",
     "Der Bot hält die Firmen, die für ihren Buchwert und ihren Gewinn am wenigsten kosten.", numbers(1, 0, 0, 0)),
    ("Profitable Firmen", "ja", ["profit"], "Bruttogewinn im Verhältnis zur Bilanzsumme sagt Renditen etwa so gut voraus wie der Buchwert, obwohl profitable Firmen teurer sind.",
     "Der Bot hält Firmen mit viel Bruttogewinn je Bilanzsumme und hoher Eigenkapitalrendite.", numbers(0, 1, 0, 0)),
    ("Günstig, profitabel und stabil", "ja", ["quality", "value"], "Profitable, wachsende und sichere Firmen kosten nur wenig mehr und brachten in den USA und 24 weiteren Ländern mehr, als ihr Risiko erwarten lässt.",
     "Der Bot vergibt gleich viele Punkte für günstig, profitabel und wenig Schulden. Wachstum misst er nicht.", numbers(1, 1, 1, 0)),
    ("Firmenzahlen plus Momentum", "ja", ["both"], "Günstig und Momentum zahlen sich in acht Märkten und Anlageklassen aus. Weil beide selten zur gleichen Zeit schwächeln, ergänzen sie sich.",
     "Der Bot vergibt Punkte für günstig, profitabel und den Anstieg der letzten zwölf Monate.", numbers(1, 1, 0, 1)),
    ("Momentum", "ja", ["momentum"], "Aktien, die 3 bis 12 Monate vorn lagen, liefen danach weiter besser als die Verlierer. Ein Teil davon ging in den folgenden zwei Jahren wieder verloren.",
     "Viele Varianten mit verschiedenen Zeiträumen, auch für ETFs und Rohstoffe.", fam("momentum")),
    ("Momentum ohne den Markt", "ja", ["residual"], "Rechnet man den Anteil des Gesamtmarkts heraus, ist der Gewinn von Momentum gemessen am Risiko etwa doppelt so hoch.",
     "Der Bot vergleicht jede Aktie über drei Jahre mit dem Durchschnitt aller Aktien und wertet nur den Rest.", fam("residual")),
    ("Stetig statt sprunghaft", "ja", ["frog"], "Wer in vielen kleinen Schritten steigt, läuft weiter: 5,94 % Momentum-Gewinn gegenüber −2,07 % bei sprunghaften Aktien.",
     "Aus den 40 stärksten Aktien nimmt der Bot die mit den meisten Gewinntagen.", fam("frog")),
    ("Momentum mit Bremse", "ja", ["steady"], "Wer den Einsatz senkt, sobald Momentum stark schwankt, vermeidet die großen Abstürze fast ganz und verdoppelt ungefähr den Ertrag je Risiko.",
     "Der Bot peilt 12 % Schwankung im Jahr an. Der Rest liegt als Bargeld bereit.", fam("steady")),
    ("Nähe zum Jahreshoch", "ja", ["high52"], "Der Abstand zum 52-Wochen-Hoch erklärt einen großen Teil von Momentum, und die Gewinne kehren sich später nicht um.",
     "Die Bots halten Aktien knapp unter ihrem Jahreshoch.", fam("high52")),
    ("Eigener Trend", "ja", ["trend"], "In 58 Märkten für Indizes, Währungen, Rohstoffe und Anleihen hielt eine Richtung 1 bis 12 Monate an und kehrte sich danach teilweise um.",
     "Der Bot hält ETFs und Rohstoffe, die auf Jahressicht im Plus sind. Auf fallende Kurse setzt er nicht.", fam("tsmom")),
    ("Dual Momentum", "ja", ["dual"], "Relative Stärke zusammen mit einem Trendfilter brachte seit 1974 mehr Ertrag und etwa halbierte Rückgänge.",
     "Die Bots wechseln zwischen den stärksten ETFs und einem sicheren Hafen.", fam("dual")),
    ("Zehn-Monats-Regel", "ja", ["faber"], "Beim S&P 500 brachte die Regel von 1901 bis 2012 im Jahr 10,18 % statt 9,32 %. Der größte Rückgang war mit 42 % etwa halb so groß wie die 84 % ohne Regel.",
     "MSCI World über seinem Zehn-Monats-Schnitt, sonst Geldmarkt.", fam("faber")),
    ("Ruhige Aktien", "ja", ["lowvol"], "Ruhige Aktien brachten von 1986 bis 2006 gemessen am Risiko 12 Prozentpunkte im Jahr mehr als die unruhigsten.",
     "Die Bots halten die ruhigsten Werte, die in den letzten Monaten gestiegen sind.", fam("lowvol")),
    ("Niedriges Beta", "ja", ["beta"], "Aktien, die wenig am Markt hängen, brachten je Risiko mehr, in den USA und 20 weiteren Aktienmärkten.",
     "Die Studie hebelt diese Aktien und wettet gegen die anderen. Der Bot kauft sie nur.", fam("lowbeta")),
    ("Keine Lottoscheine", "ja", ["max"], "Aktien mit einem sehr großen Tagesgewinn im letzten Monat liefen danach schlechter, der Unterschied lag bei über 1 % im Monat.",
     "Der Bot hält die Aktien mit den kleinsten Sprüngen.", fam("nomax")),
    ("Monatswechsel", "ja", ["season"], "Von 1926 bis 2005 fiel in den USA fast der ganze Anstieg auf vier Tage um den Monatswechsel. In 31 von 35 Ländern war es ähnlich.",
     "Die Bots halten einen ETF nur in diesen Tagen.", fam("season")),
    ("Verlierer des Monats", "offen", ["reversal"], "Von 1934 bis 1987 drehten sich Monatsrenditen oft um. Zwischen den besten und schlechtesten Prognosen lagen 2,49 % im Monat, allerdings vor Gebühren.",
     "Der Bot kauft die zehn größten Verlierer des Monats und wechselt dafür ständig, was Gebühren kostet.", fam("reversal")),
    ("Schwankungsbremse", "offen", ["volmarkt", "volcontra"], "Eine Studie fand deutlich mehr Ertrag je Risiko, wenn man in unruhigen Zeiten weniger investiert. Eine spätere fand bei 103 Strategien keinen verlässlichen Vorteil in Echtzeit.",
     "MSCI World mit einem Anteil, der bei Unruhe sinkt, der Rest liegt im Geldmarkt.", fam("volmarkt")),
    ("Lernendes Modell", "offen", ["ml"], "Maschinelles Lernen konnte die Ergebnisse einfacher Prognosemodelle teils verdoppeln, am besten mit Entscheidungsbäumen und neuronalen Netzen.",
     "Hier lernt nur eine einfache Formel mit 11 Merkmalen aus wenigen Jahren. Das ist eine Anlehnung, kein Nachbau.", fam("learner")),
    ("Chartregeln, täglich", "nein", ["rules"], "Über mehr als hundert Jahre Dow Jones ließ sich vorab nie erkennen, welche Regel gut wird, und schon kleine Kosten fraßen den Vorteil auf.",
     "Durchschnitte, Ausbrüche, RSI, Bollinger-Bänder und MACD.", fam("trend", "breakout", "rsi", "bollinger", "macd")),
    ("Chartregeln, stündlich", "nein", ["intraday"], "Von 7.846 Regeln für den Handel innerhalb des Tages war in den USA keine profitabel, sobald man Zufallstreffer herausrechnet.",
     "Trend, Ausbruch und RSI auf Stundenkerzen.", fam("hema", "hbreak", "hrsi")),
    ("Den Besten folgen", "nein", ["carhart"], "Bei Fonds verschwindet der Vorsprung der letzten Gewinner fast ganz, wenn man Momentum und Kosten herausrechnet.",
     "Die Studie handelt von Fonds, nicht von Bots. Unsere Bots kopieren die letzten Gewinner der Rangliste.", fam("follow", "sweet")),
    ("Eigene Mischungen", "eigen", [], "Die Zutaten sind belegt, die Mischung und ihre Gewichte sind unsere Idee.", "Faktor-Mix und Kombinationen.", fam("factors", "blend")),
]


def papers(keys):
    return [{"title": P[k][0], "url": P[k][1]} for k in keys]


def method(v):
    """Eintrag zu einem Bot oder None."""
    return next((x for x in METHODS if x[5](v)), None)
