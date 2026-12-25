"""Echte Kurse von Yahoo Finance laden und als ausgerichtete Matrizen bereitstellen."""
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

log = logging.getLogger("market")
TZ = ZoneInfo("Europe/Berlin")
HOSTS = ["https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com"]
UA = "Mozilla/5.0 (compatible; sim-broker/1.0)"
HOUR = 3600
DELAY = 16 * 60  # Xetra-Kurse kommen rund 15 Minuten verzögert
MIN_BARS = 50  # Mit weniger Stundenkerzen ist ein Wert nicht zu gebrauchen
MAX_FINE_DAYS = 59  # und 5-Minuten-Kurse höchstens 60
MAX_HOURLY_DAYS = 725  # Yahoo liefert Stundenkurse höchstens 730 Tage zurück


FIGURES = ("PbRatio", "GrossProfit", "TotalAssets", "NetIncome", "StockholdersEquity", "TotalDebt", "OrdinarySharesNumber")
REPORT = ("pb", "bps", "roe", "gpa", "debt")  # Kurs-Buchwert, Buchwert je Aktie in Euro, Eigenkapitalrendite, Bruttogewinn und Schulden je Bilanzsumme
GONE = 14  # Kalendertage ohne Kurs, nach denen ein Wert als verschwunden gilt
LIQUID = (30, 60)  # In so vielen Kalendertagen muss es so viele Stundenkerzen geben, sonst ist ein Wert zu selten gehandelt
LIQUID_DAYS = 10  # dasselbe in Tagen mit Umsatz, für die Zeit vor den ersten Stundenkursen
SHARE = 0.05  # Schätzung: Größter Kauf einer Aktie als Anteil am üblichen Tagesumsatz ihrer Börse
JUMP = 0.1  # Ab dieser Abweichung zwischen Tages- und Stundenkurs stimmt eine der beiden Reihen nicht
REPORT_LAG = 120  # Tage vom Stichtag, bis ein Bot die Zahlen kennen darf. In der EU müssen Jahresberichte nach vier Monaten vorliegen
# Bei diesen Werten hat Yahoo die Kennzahlen nur unter dem Kürzel der Heimatbörse
HOME = {"7DZ.DE": "XOM", "ADB.DE": "ADBE", "LAR0.DE": "LRCX", "45C.DE": "CRWD", "MIGA.DE": "MSTR", "6RV.DE": "APP", "O9T.F": "ARM", "MDO.DE": "MCD",
        "NKE.DE": "NKE", "WDP.DE": "DIS", "SRB.DE": "SBUX", "BCO.DE": "BA", "Y5C.DE": "GEV", "ALD0.DE": "HON", "PFE.DE": "PFE", "4I1.DE": "PM",
        "PHM7.DE": "MO", "FP3.DE": "NEE", "E7S.DE": "CEG", "22UA.DE": "BNTX", "BSP.DE": "BA.L",
        "CSA.DE": "ACN", "BRM.DE": "BMY", "CQD.DE": "CHTR", "CPA.DE": "CL", "CVS.DE": "CVS", "DAP.DE": "DHR", "KHNZ.DE": "KHC", "KTF.DE": "MDLZ", "2M6.DE": "MDT",
        "MMM.DE": "MMM", "SWG.DE": "SCHW", "DYH.DE": "TGT", "UNP.DE": "UNP"}


def local(ts):
    return datetime.fromtimestamp(ts, TZ)


def day_of(ts):
    return local(ts).toordinal()


def at(day, hour, minute=0):
    d = date.fromordinal(day)
    return int(datetime(d.year, d.month, d.day, hour, minute, tzinfo=TZ).timestamp())


def bar_done(ts, now):
    """Eine Stundenkerze ist fertig, wenn ihr Ende samt Verzögerung vorbei ist."""
    return now >= min(ts + HOUR, at(day_of(ts), 17, 35)) + DELAY


def day_done(day, now):
    return now >= at(day, 17, 35) + DELAY


def market_open(now):
    d = local(now)
    return d.weekday() < 5 and at(d.toordinal(), 9) <= now < at(d.toordinal(), 17, 35)


def closed(day):
    """Feiertage der Xetra. Andere Börsen in Europa haben an manchen davon offen."""
    d = date.fromordinal(day)
    a, b, c = d.year % 19, d.year // 100, d.year % 100  # Ostersonntag nach Gauß, Meeus und Jones
    x = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    y = (32 + 2 * (b % 4) + 2 * (c // 4) - x - c % 4) % 7
    z = x + y - 7 * ((a + 11 * x + 22 * y) // 451) + 114
    easter = date(d.year, z // 31, z % 31 + 1).toordinal()
    return d.weekday() > 4 or day - easter in (-2, 1) or (d.month, d.day) in ((1, 1), (5, 1), (12, 24), (12, 25), (12, 26), (12, 31))


def next_bar(ts):
    """Beginn der nächsten Stundenkerze nach der Kerze ts."""
    while True:
        ts += HOUR
        if 9 <= local(ts).hour <= 17 and not closed(day_of(ts)):
            return ts


def last_done(now):
    """Zeitpunkt, zu dem zuletzt eine Stundenkerze fertig wurde."""
    base = int(now) - int(now) % HOUR
    for k in range(1, -100, -1):
        d = local(base + k * HOUR)
        if d.weekday() < 5 and 9 <= d.hour <= 17:
            done = min(base + (k + 1) * HOUR, at(d.toordinal(), 17, 35)) + DELAY
            if done <= now:
                return done
    return 0


STEP = 300
SLOTS = 103  # 5-Minuten-Kerzen von 9:00 bis 17:30 Uhr, die letzte enthält die Schlussauktion


def pack_days(bars, old=lambda day: None):
    """5-Minuten-Schlusskurse [(ts, c)] nach Tagen ordnen und in Vorhandenes einsetzen."""
    out = {}
    for ts, c in bars:
        d = day_of(ts)
        k = (ts - at(d, 9)) // STEP
        if 0 <= k < SLOTS:
            if d not in out:
                b = old(d)
                out[d] = np.full(SLOTS, np.nan, np.float32) if b is None else np.frombuffer(b, np.float32).copy()
            out[d][k] = c
    return {d: a.tobytes() for d, a in out.items()}


class Refused(Exception):
    """Der Kursdienst weist diesen Anschluss gerade komplett ab; weitere Abrufe wären zwecklos."""


class Unusable(RuntimeError):
    """Dieser Wert liefert dauerhaft nichts Brauchbares; heute nicht noch einmal versuchen."""


class Yahoo:
    def __init__(self, pause=0.6):
        self.pause = pause
        self.last = 0.0

    def chart(self, sym, interval, days):
        """Liefert (Kerzen, Dividenden, Splits, letzter Kurs, Währung, Name). Kerzen: (Zeit, Eröffnung, Hoch, Tief, Schluss, Stück)."""
        now = int(time.time())
        return self.get("/v8/finance/chart/", sym, parse_chart, {"interval": interval, "period1": now - days * 86400, "period2": now + 86400, "events": "div,splits"})

    def reports(self, sym):
        """Kennzahlen aus den Jahresabschlüssen als [(Stichtag, *REPORT)]."""
        return self.get("/ws/fundamentals-timeseries/v1/finance/timeseries/", HOME.get(sym, sym), parse_reports,
                        {"type": ",".join("annual" + x for x in FIGURES), "period1": 1262304000, "period2": int(time.time())})

    def get(self, path, sym, parse, query):
        err, limited = None, 0
        for attempt in range(4):
            time.sleep(max(0, self.last + self.pause - time.time()))
            self.last = time.time()
            url = f"{HOSTS[attempt % 2]}{path}{urllib.parse.quote(sym)}?{urllib.parse.urlencode(query)}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=20) as r:
                    return parse(json.load(r))
            except urllib.error.HTTPError as e:
                err = e
                if e.code in (400, 404, 422):
                    raise Unusable(f"{sym}: Yahoo kennt dieses Kürzel nicht")
                if e.code == 429:
                    limited += 1
                    if limited == 3:
                        raise Refused("Yahoo Finance nimmt gerade keine Abrufe von diesem Anschluss an (429)")
                    time.sleep(5 * limited)
                else:
                    time.sleep(1)
            except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
                err = e
                time.sleep(1)
        raise RuntimeError(f"{sym}: {err}")


def parse_chart(doc):
    res = doc["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    vol = q.get("volume") or [None] * len(q.get("close") or [])
    bars = []  # Yahoos bereinigter Schlusskurs bleibt außen vor, er ist bei einzelnen Werten falsch
    for i, ts in enumerate(res.get("timestamp") or []):
        o, h, l, c = (q[k][i] for k in ("open", "high", "low", "close"))
        if None in (o, h, l, c) or min(o, h, l, c) <= 0:
            continue
        bars.append((ts, o, h, l, c, vol[i]))
    ev = res.get("events") or {}
    divs = [(day_of(int(d["date"])), float(d["amount"])) for d in (ev.get("dividends") or {}).values()]
    splits = [(day_of(int(s["date"])), s["numerator"] / s["denominator"])
              for s in (ev.get("splits") or {}).values() if s.get("denominator")]
    meta = res.get("meta") or {}
    px = meta.get("regularMarketPrice")
    quote = (float(px), int(meta.get("regularMarketTime") or 0)) if px else None
    return bars, divs, splits, quote, meta.get("currency"), meta.get("longName") or meta.get("shortName") or ""


def parse_reports(doc):
    """Nur Verhältnisse ohne Währung, denn viele Firmen berichten nicht in Euro."""
    raw = {}
    for r in doc["timeseries"]["result"] or []:
        kind = r["meta"]["type"][0]
        for x in r.get(kind) or []:
            if x:
                raw.setdefault(x["asOfDate"], {})[kind[6:]] = (float(x["reportedValue"]["raw"]), x.get("currencyCode"))
    out = []
    for day, f in sorted(raw.items()):
        v = lambda k: f[k][0] if k in f else None
        part = lambda a, b: a / b if a is not None and b and b > 0 else None
        equity = v("StockholdersEquity")
        pb = v("PbRatio")
        euro = f.get("StockholdersEquity", (0, ""))[1] == "EUR" and equity > 0
        row = (pb if pb and pb > 0 else None, part(equity, v("OrdinarySharesNumber")) if euro else None, part(v("NetIncome"), equity),
               part(v("GrossProfit"), v("TotalAssets")), part(v("TotalDebt"), v("TotalAssets")))
        if any(x is not None for x in row):
            out.append((date.fromisoformat(day).toordinal(), *row))
    return out


class Feed:
    """Hält die Kursdatenbank aktuell."""

    def __init__(self, store, client=None):
        self.s = store
        self.y = client or Yahoo()
        self.quotes = {k: tuple(v) for k, v in store.get("quotes", {}).items()}
        self.errors = {}
        self.titles = store.get("titles", {})  # wie Yahoo den Wert nennt
        self.skip = {}   # Kürzel: Tag, an dem es ausgefallen ist
        # Beides übersteht einen Neustart, damit ein Update nicht alles neu abruft
        self.fetched = store.get("fetched", {})  # Kürzel: Zeitpunkt des letzten Abrufs
        self.dailies = store.get("dailies", {})  # Kürzel: Tag der letzten Tageshistorie
        self.fines = store.get("fines", {})  # Kürzel: Zeitpunkt des letzten Abrufs der 5-Minuten-Kurse

    def _events(self, sym, divs, splits):
        first = not self.s.q("SELECT 1 FROM bars_h WHERE sym=? LIMIT 1", (sym,))
        self.s.many("INSERT OR REPLACE INTO divs VALUES(?,?,?)", [(sym, d, a) for d, a in divs])
        fresh = [(sym, d, r, 0) for d, r in splits
                 if not first and not self.s.q("SELECT 1 FROM splits WHERE sym=? AND day=?", (sym, d))]
        if first:
            self.s.many("INSERT OR IGNORE INTO splits VALUES(?,?,?,1)", [(sym, d, r) for d, r in splits])
        return fresh

    def _hourly(self, sym, days):
        bars, divs, splits, quote, cur, title = self.y.chart(sym, "1h", days)
        if cur and cur != "EUR":
            raise Unusable(f"{sym}: notiert in {cur}, nicht in Euro")
        if days > 60:
            if len(bars) < MIN_BARS:
                raise Unusable(f"{sym}: wird zu selten gehandelt")
        self.titles[sym] = title
        fresh = self._events(sym, divs, splits)
        merged = {}
        for ts, o, h, l, c, _ in bars:
            t = ts - ts % HOUR
            if t in merged:
                p = merged[t]
                merged[t] = (p[0], max(p[1], h), min(p[2], l), c)
            else:
                merged[t] = (o, h, l, c)
        self.s.many("INSERT OR REPLACE INTO bars_h VALUES(?,?,?,?,?,?)",
                    [(sym, t, *v) for t, v in merged.items() if 9 <= local(t).hour < 18])
        if quote:
            self.quotes[sym] = quote
        return fresh

    def _daily(self, sym):
        bars, divs, splits, *_ = self.y.chart(sym, "1d", 5 * 365)
        with self.s.tx():
            self.s.q("DELETE FROM bars_d WHERE sym=?", (sym,))
            self.s.many("INSERT OR REPLACE INTO bars_d VALUES(?,?,?,?,?,1,?)",
                        [(sym, day_of(ts), h, l, c, v) for ts, o, h, l, c, v in bars])
            self.s.many("INSERT OR REPLACE INTO divs VALUES(?,?,?)", [(sym, d, a) for d, a in divs])

    def _split_fine(self, sym, fresh):
        """Was Yahoo noch liefert, neu laden. Ältere 5-Minuten-Kurse selbst umrechnen."""
        self.s.q("DELETE FROM bars_m WHERE sym=? AND day>=?", (sym, day_of(time.time()) - MAX_FINE_DAYS))
        ratio = np.float32(np.prod([x[2] for x in fresh]))
        self.s.many("UPDATE bars_m SET blob=? WHERE sym=? AND day=?",
                    [((np.frombuffer(b, np.float32) / ratio).tobytes(), sym, d) for d, b in self.s.q("SELECT day, blob FROM bars_m WHERE sym=?", (sym,))])
        self.fines.pop(sym, None)

    def refresh_fine(self, syms, since, stop=lambda: False):
        """5-Minuten-Kurse für die Graphen und nebenbei der neueste Einzelkurs. Gehandelt wird damit nicht."""
        today = day_of(time.time())
        due = [s for s in syms if self.skip.get(s) != today and self.fines.get(s, 0) < since]
        if not due:
            return
        try:
            for sym in due:
                if stop():
                    break
                last = self.s.q("SELECT MAX(day) FROM bars_m WHERE sym=?", (sym,))[0][0]
                try:
                    bars, _, _, quote, cur, _ = self.y.chart(sym, "5m", min(MAX_FINE_DAYS, today - last + 1) if last else MAX_FINE_DAYS)
                except Refused:
                    raise
                except Exception as e:  # nur der Graph wird gröber, also kein Fehler für die Einstellungen
                    log.info("5-Minuten-Kurse: %s", e)
                    self.fines[sym] = time.time()
                    continue
                if cur in (None, "EUR"):
                    old = dict(self.s.q("SELECT day, blob FROM bars_m WHERE sym=? AND day>=?", (sym, day_of(bars[0][0]) if bars else today)))
                    self.s.many("INSERT OR REPLACE INTO bars_m VALUES(?,?,?)", [(sym, d, b) for d, b in pack_days([(x[0], x[4]) for x in bars], old.get).items()])
                    if quote:
                        self.quotes[sym] = quote
                self.fines[sym] = time.time()
        finally:
            self.save()

    def refresh_reports(self, syms, now, progress=lambda i, n, s: None):
        """Jahreszahlen einmal je Woche nachsehen. Ein Ausfall hält den Handel nicht auf. Liefert, ob etwas Neues kam."""
        got, checked = False, self.s.get("reports", {})
        try:
            for i, sym in enumerate(syms):
                if now - checked.get(sym, 0) < 7 * 86400:
                    continue
                progress(i, len(syms), sym)
                try:
                    rows = [(sym, *r) for r in self.y.reports(sym)]
                    got = got or bool(set(rows) - set(self.s.q("SELECT * FROM reports WHERE sym=?", (sym,))))
                    self.s.many("INSERT OR REPLACE INTO reports VALUES(?,?,?,?,?,?,?)", rows)
                except Refused:
                    break
                except Exception as e:
                    log.info("Firmenzahlen: %s", e)
                    if not isinstance(e, Unusable):
                        continue  # beim nächsten Abruf noch einmal
                checked[sym] = now
                if len(checked) % 20 == 0:
                    self.s.set("reports", checked)
        finally:
            self.s.set("reports", checked)
        return got

    def reports_done(self, syms):
        """Bei wie vielen dieser Werte schon einmal nachgesehen wurde."""
        checked = self.s.get("reports", {})
        return sum(x in checked for x in syms)

    def save(self):
        for k in ("quotes", "titles", "fetched", "dailies", "fines"):
            self.s.set(k, getattr(self, k))

    def refresh(self, syms, daily=False, progress=lambda i, n, s: None, since=None):
        """Stundenkurse nachladen, auf Wunsch samt Tageshistorie.

        daily: True holt sie immer, None nur einmal je Handelstag.
        since: Werte überspringen, die seit diesem Zeitpunkt schon geladen wurden.
        """
        try:
            self._refresh(syms, daily, progress, since)
        finally:
            self.save()

    def _refresh(self, syms, daily, progress, since):
        now, today = time.time(), day_of(time.time())
        trading_day = today - max(0, local(now).weekday() - 4)  # am Wochenende gilt der Freitag
        loaded = 0
        for i, sym in enumerate(syms):
            stale = daily or daily is None and self.dailies.get(sym, 0) < trading_day
            if self.skip.get(sym) == today or since is not None and not stale and self.fetched.get(sym, 0) >= since:
                continue
            loaded += 1
            if loaded % 20 == 0:
                self.save()
            progress(i, len(syms), sym)
            try:
                last = self.s.q("SELECT MAX(ts) FROM bars_h WHERE sym=?", (sym,))[0][0]
                days = MAX_HOURLY_DAYS if last is None else min(MAX_HOURLY_DAYS, int((now - last) / 86400) + 4)
                fresh = self._hourly(sym, days)
                if fresh:  # Yahoo hat die Historie rückwirkend angepasst: komplett neu laden
                    self._hourly(sym, MAX_HOURLY_DAYS)
                    self.s.many("INSERT OR REPLACE INTO splits VALUES(?,?,?,?)", fresh)
                    self._split_fine(sym, fresh)
                if stale or last is None or fresh:
                    self._daily(sym)
                    self.dailies[sym] = today
                self.errors.pop(sym, None)
                self.fetched[sym] = time.time()
            except Refused:
                raise
            except Unusable as e:
                log.warning("Kursabruf: %s", e)
                self.errors[sym], self.skip[sym] = str(e).split(": ", 1)[-1], today
            except Exception as e:  # ein defekter Ticker darf die anderen nicht aufhalten
                log.warning("Kursabruf: %s", e)
                self.errors[sym] = str(e)


def _ffill(a):
    idx = np.where(np.isnan(a), 0, np.arange(len(a))[:, None])
    np.maximum.accumulate(idx, axis=0, out=idx)
    return np.take_along_axis(a, idx, axis=0)


class Market:
    """Fertige Kerzen als Matrizen [Zeit, Wert]. Enthält nie eine laufende Kerze."""

    def __init__(self, syms, kinds, ts, O, H, L, C, days, dH, dL, dC, divs=None, reports=None, dU=None, turn=None, member=None):
        self.syms, self.kinds = list(syms), np.array(kinds)
        self.ts, self.days = np.asarray(ts, np.int64), np.asarray(days, np.int64)
        self.valid = ~np.isnan(C)
        self.C = _ffill(C)
        self.O = np.where(self.valid, O, self.C)
        self.H, self.L = np.where(self.valid, H, self.C), np.where(self.valid, L, self.C)
        self.dC, self.dH, self.dL = _ffill(dC), _ffill(dH), _ffill(dL)
        self.dU = self.dC if dU is None else _ffill(dU)  # Tagesschluss, wie er an der Börse stand, ohne Abzug späterer Dividenden
        self.turn = turn  # Umsatz je Tag in Euro
        self.bar_day = np.array([day_of(int(t)) for t in self.ts], np.int64)
        self.seen = np.maximum.accumulate(np.where(self.valid, self.bar_day[:, None], 0), 0)  # Tag des letzten echten Kurses
        self.divs = divs or {}
        self.reports = reports or {}  # Spalte: [(Stichtag, *REPORT)] nach Zeit
        self.col = {s: i for i, s in enumerate(self.syms)}
        self.cache = {}
        self.usable = self._liquid()
        for sym, spans in (member or {}).items():
            if sym in self.col:
                self.usable[:, self.col[sym]] &= np.any([(self.days >= a) & (self.days < z) for a, z in spans], axis=0)

    def _liquid(self):
        """Je Tag und Wert: Wurde er in den letzten Wochen oft genug gehandelt? Nur mit dem Wissen dieses Tages."""
        out = np.ones(self.dC.shape, bool)
        if self.turn is not None:  # solange es noch keine Stundenkurse gibt, zählen Tage mit Umsatz
            count = lambda x: np.vstack([np.zeros((1, len(self.syms))), np.cumsum(x, 0)])
            lo, hi = np.searchsorted(self.days, self.days - LIQUID[0], "right"), np.arange(len(self.days)) + 1
            told, sold = count(np.isfinite(self.turn)), count(np.nan_to_num(self.turn) > 0)  # ganz ohne Angaben zum Umsatz gilt ein Wert als handelbar
            out = (told[hi] == 0) | (sold[hi] - sold[lo] >= LIQUID_DAYS)
        if len(self.ts):
            first = np.flatnonzero(np.append(True, self.bar_day[1:] != self.bar_day[:-1]))
            n = np.vstack([np.zeros((1, len(self.syms))), np.cumsum(np.add.reduceat(self.valid.astype(int), first, axis=0), 0)])
            upto = lambda d: n[np.searchsorted(self.bar_day[first], d, "right")]
            known = self.days >= self.bar_day[0] + LIQUID[0]
            out[known] = (upto(self.days) - upto(self.days - LIQUID[0]))[known] >= LIQUID[1]
        return out

    @classmethod
    def load(cls, store, info, now, member=None):
        """member: je Wert die Zeiträume, in denen Bots ihn kaufen dürfen. Ohne Eintrag gilt er immer als erlaubt."""
        rows, drows = {}, {}
        for sym in info:
            r = [x for x in store.q("SELECT ts,o,h,l,c FROM bars_h WHERE sym=? ORDER BY ts", (sym,))]
            while r and not bar_done(r[-1][0], now):
                r.pop()
            if len(r) < MIN_BARS:
                continue
            a = np.array(r, float)
            rows[sym] = a[_plausible(a[:, 4])]
            drows[sym] = np.array([x for x in store.q(
                "SELECT day,h,l,c,raw,vol FROM bars_d WHERE sym=? ORDER BY day", (sym,)) if day_done(x[0], now)], float).reshape(-1, 6)
        if not rows:
            return None
        syms = list(rows)
        ts = np.unique(np.concatenate([a[:, 0] for a in rows.values()])).astype(np.int64)
        bar_day = np.array([day_of(int(t)) for t in ts])
        days = np.unique(np.concatenate([a[:, 0] for a in drows.values()] +
                                        [[d for d in np.unique(bar_day) if day_done(int(d), now)]])).astype(np.int64)
        O, H, L, C = (np.full((len(ts), len(syms)), np.nan) for _ in range(4))
        dH, dL, dC, dU, turn = (np.full((len(days), len(syms)), np.nan) for _ in range(5))
        paid, divs = {}, {}
        for sym, d, amt in store.q("SELECT sym,day,amt FROM divs"):
            if sym in rows:
                paid.setdefault(sym, []).append((d, amt))
        for j, s in enumerate(syms):
            a = rows[s]
            i = np.searchsorted(ts, a[:, 0])
            O[i, j], H[i, j], L[i, j], C[i, j] = a[:, 1], a[:, 2], a[:, 3], a[:, 4]
            hd = bar_day[i]
            k = np.flatnonzero(np.append(True, hd[1:] != hd[:-1]))
            hourly = np.stack([hd[k], np.maximum.reduceat(a[:, 2], k), np.minimum.reduceat(a[:, 3], k), a[np.append(k[1:], len(a)) - 1, 4]], 1)
            day, *cols, extra = daily_prices(hourly[np.isin(hourly[:, 0], days)], drows[s], paid.get(s, []))
            if extra:
                log.info("%s: Abspaltung gutgeschrieben %s", s, extra)
            for x, y in zip((dH, dL, dC, dU, turn), cols):
                x[np.searchsorted(days, day), j] = y
            for d, amt in paid.get(s, []) + extra:
                divs.setdefault(d, []).append((j, amt))
        col = {s: j for j, s in enumerate(syms)}
        reports = {}
        for sym, *r in store.q("SELECT * FROM reports ORDER BY sym, day"):
            if sym in col:
                reports.setdefault(col[sym], []).append(r)
        return cls(syms, [info[s][1] for s in syms], ts, O, H, L, C, days, dH, dL, dC, divs, reports, dU, turn, member)

    def pool(self, name, tf="d"):
        """Je Zeitpunkt und Wert: Darf ein Bot mit dieser Auswahl ihn gerade kaufen?"""
        ok = self.usable
        if tf == "h":  # im Lauf eines Tages zählt der Stand vom Vortag
            ok = ok[np.maximum(np.searchsorted(self.days, self.bar_day) - 1, 0)]
        return ok & self.group(name)

    def cap(self, day):
        """Größter sinnvoller Kauf je Wert in Euro an diesem Tag, gemessen am Umsatz der 20 Handelstage davor.

        ETFs sind ausgenommen, bei ihnen stellen Händler unabhängig vom Umsatz Kurse.
        """
        out = np.full(len(self.syms), np.inf)
        if self.turn is not None:
            k = int(np.searchsorted(self.days, day))
            x = self.turn[max(0, k - 20):k]
            n = np.isfinite(x).sum(0)
            stock = (self.kinds == "stock") & (n >= 5)
            out[stock] = SHARE * np.nansum(x, 0)[stock] / n[stock]
        return out

    def group(self, name):
        if name == "aktien":
            return self.kinds == "stock"
        if name == "etf":
            return self.kinds == "etf"
        if name == "rohstoffe":
            return (self.kinds == "raw") | np.isin(self.syms, ["4GLD.DE"])
        if name == "breit":
            return np.isin(self.kinds, ["etf", "more", "raw"]) | np.isin(self.syms, ["4GLD.DE"])
        return np.isin(self.kinds, ["stock", "etf"])


def daily_prices(hourly, daily, divs):
    """Tageskurse eines Werts prüfen und um Dividenden bereinigen. Zeile t nutzt nur Kurse bis einschließlich t.

    hourly: [(Tag, Hoch, Tief, Schluss)] aus Stundenkerzen, daily: [(Tag, Hoch, Tief, Schluss, unbereinigt, Stück)] von Yahoo.
    Gehandelt wird zu Stundenkursen, darum gelten sie als Maß. Weichen die Tageskurse plötzlich ab, gibt es zwei Fälle:
    Sind sie selbst gesprungen, waren sie falsch, dann ersetzen die Stundenkurse sie. Ist der Stundenkurs gesprungen und der
    Tageskurs nicht, hat Yahoo eine Abspaltung nur dort herausgerechnet. Bleibt das fünf Tage so, bekommt sie der Halter
    zum Tag der Abspaltung gutgeschrieben.
    Liefert (Tage, Hoch, Tief, Schluss, Schluss wie an der Börse, Umsatz in Euro, Gutschriften).
    """
    A = {int(x[0]): x for x in hourly}
    D = {int(x[0]): x for x in daily if not (x[4] and x[5] == 0 and int(x[0]) in A)}  # ohne Umsatz ist es nur der Kurs von früher
    both = [d for d in sorted(A) if d in D and D[d][4]][:5]
    k = float(np.median([A[d][3] / D[d][3] for d in both])) if both else 1.0  # Maßstab der Tageskurse zu Beginn
    out, extra, bad, run, last = [], [], False, [], None
    for d in sorted(set(A) | set(D)):
        a, x = A.get(d), D.get(d)
        if x is not None and not x[4]:  # alter Bestand, schon bereinigt
            out.append((d, *x[1:4], x[3], np.nan))
            continue
        scale = k
        if a is None:
            if bad:
                continue  # Tageskurs in unbekanntem Maßstab
            row = x[1:4]
        elif x is None:
            row = a[1:] / k / (run[-1][1] if run else 1)
        else:
            gap = a[3] / x[3] / k
            if abs(np.log(gap)) < JUMP:
                bad, run, row = False, [], x[1:4]
            else:
                if not bad and not run and (last is None or abs(np.log(x[3] / last[1])) > abs(np.log(a[3] / last[0]))):
                    bad = True
                if bad:
                    row = a[1:] / k
                else:
                    run.append((d, gap, a[3] * (1 / gap - 1)))
                    row, scale = x[1:4], k * gap
                    recent = [r[1] for r in run[-5:]]
                    if len(recent) == 5 and max(recent) / min(recent) < 1 + JUMP:
                        extra.append((run[0][0], float(run[0][2])))
                        k, run = k * float(np.median(recent)), []
            last = (a[3], x[3])
        out.append((d, *row, row[2] * scale, np.nan if x is None or not np.isfinite(x[5]) else x[5] * x[3] * scale))
    T = np.array(out, float).reshape(-1, 6)
    if not len(D) or all(x[4] for x in D.values()):
        for d, amt in divs:
            i = int(np.searchsorted(T[:, 0], d))
            if 0 < i < len(T) and 0 < amt < T[i - 1, 4]:
                T[:i, 1:4] *= 1 - amt / T[i - 1, 4]
    return T[:, 0].astype(np.int64), *T[:, 1:].T, extra


def _plausible(c):
    """Einzelne Fehlkurse verwerfen, die sofort wieder zurückspringen."""
    ok = np.ones(len(c), bool)
    r = np.abs(np.log(c[1:] / c[:-1]))
    ok[1:-1] = ~((r[:-1] > 0.22) & (r[1:] > 0.22) & (np.abs(np.log(c[2:] / c[:-2])) < 0.12))
    ok[-1] = r[-1] < 0.45
    return ok
