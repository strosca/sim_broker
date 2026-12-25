"""Verbindet Kurse, Bots und Ablage. Hält alles Nötige für die Webansicht im Speicher."""
import json
import logging
import os
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import explain, ideas, labs, luck, risk
from .about import About
from .company import ABOUT
from .fine import SPAN, Grid
from .engine import Book, Exchange, plan, replay
from .members import LISTED, OPEN, windows
from .push import Push
from .market import REPORT_LAG, DELAY, HOUR, Feed, Market, Refused, at, bar_done, day_of, last_done, local, market_open, next_bar
from .store import Store, pack, unpack
from .strategies import Signal, Variant, compute, defaults, figures, marks
from .universe import BENCHMARK, BUDGETS, REGION, UNIVERSE

log = logging.getLogger("service")
SETTINGS = {"months": 12, "fee": 1.0, "spread": 1.0, "rate": 6.0, "extra": [], "off": [], "favs": [],
            "alerts": []}  # Bots mit Mitteilung als [Kennung, Startbudget]
MAX_ALERTS, MAX_LINES = 20, 6
POLL = 900
B = len(BUDGETS)
BENCH = Variant("hold", {"wert": BENCHMARK}).vid
DB = "simbroker.db"
RULES = 2  # Hochzählen, wenn sich die Rechenregeln so ändern, dass alte Verläufe nicht mehr vergleichbar sind


@contextmanager
def soon(lock):
    """Kurz auf eine laufende Rechnung warten, dann klar absagen statt zu hängen."""
    if not lock.acquire(timeout=8):
        raise ValueError("Gerade läuft eine Rechnung. Bitte gleich noch einmal versuchen.")
    try:
        yield
    finally:
        lock.release()


class Unavailable(Exception):
    pass


class Service:
    def __init__(self, home, client=None):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.client = client
        self.lock = threading.RLock()     # schützt den Zustand für die Webansicht
        self.work = threading.Lock()      # nur eine Rechnung gleichzeitig
        self.wake = threading.Event()
        self.status = {"phase": "start", "text": "Startet", "pct": 0}
        self.jobs = []
        self.store = None
        self.reset_memory()

    def reset_memory(self):
        self.m, self.vs, self.book, self.sig = None, [], None, {}
        self.ts, self.eq, self.last_day = [], None, 0
        self.version = 0
        self.rank_cache = {}

    # ------------------------------------------------------------ Speicherort
    def data_dir(self):
        f = self.home / "location.json"
        return Path(json.loads(f.read_text())["path"]) if f.exists() else self.home

    def open_store(self):
        d = self.data_dir()
        if d != self.home and not (d / DB).exists():
            # Platte nicht eingehängt: niemals still eine leere Datenbank anlegen
            raise Unavailable(f"Speicherort {d} ist nicht erreichbar. Ist die Festplatte eingehängt?")
        self.store = Store(str(d / DB))
        saved = self.store.get("settings", {})
        self.cfg = {k: saved.get(k, v) for k, v in SETTINGS.items()}
        self.feed = Feed(self.store, self.client)
        self.about = About(self.store)
        self.push = Push(self.store)

    def move(self, target):
        """Datenbank umziehen: kopieren, prüfen, umschalten, erst dann das Original löschen."""
        target = Path(target or self.home)
        if not target.is_absolute():
            raise ValueError("Bitte einen vollständigen Pfad angeben, zum Beispiel /mnt/hdd/sim-broker")
        old = self.data_dir()
        if target.resolve() == old.resolve():
            raise ValueError("Die Daten liegen bereits dort")
        try:
            target.mkdir(parents=True, exist_ok=True)
            probe = target / ".sim-broker-test"
            probe.write_text("ok")
            probe.unlink()
        except OSError:
            raise ValueError(f"Kein Schreibzugriff auf {target}. Einmal auf dem Server ausführen: "
                             f"sudo mkdir -p '{target}' && sudo chown sim-broker '{target}'")
        if (target / DB).exists():
            raise ValueError("Dort liegt schon eine Sim-Broker-Datenbank")
        size = (old / DB).stat().st_size
        if shutil.disk_usage(target).free < size * 1.2 + 5e7:
            raise ValueError("Am Ziel ist zu wenig Platz frei")
        tmp = target / (DB + ".tmp")
        with soon(self.work), self.lock, self.store.lock:
            try:
                dst = sqlite3.connect(tmp)
                try:
                    self.store.db.backup(dst)
                    if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise ValueError("Die Kopie ist fehlerhaft, es bleibt alles beim Alten")
                finally:
                    dst.close()
                os.replace(tmp, target / DB)
                fresh = Store(str(target / DB))
            except (OSError, sqlite3.Error) as e:
                for f in (tmp, target / DB):
                    f.unlink(missing_ok=True)
                raise ValueError(f"Umzug fehlgeschlagen, es bleibt alles beim Alten: {e}")
            loc = self.home / "location.json"
            if target.resolve() == self.home.resolve():
                loc.unlink(missing_ok=True)
            else:
                part = self.home / "location.tmp"
                part.write_text(json.dumps({"path": str(target)}))
                os.replace(part, loc)
            self.store.db.close()
            self.store.db = fresh.db  # Feed und offene Verweise nutzen dasselbe Objekt weiter
            for suffix in ("", "-wal", "-shm"):
                (old / (DB + suffix)).unlink(missing_ok=True)

    def storage(self):
        d = self.data_dir()
        size = sum(f.stat().st_size for f in d.glob(DB + "*"))
        du = shutil.disk_usage(d)
        return {"path": str(d), "default": d == self.home, "bytes": size, "free": du.free}

    # ------------------------------------------------------------ Stammdaten
    def info(self):
        off = set(self.cfg["off"])
        base = {s: (n, k, sp) for s, n, k, sp in UNIVERSE if s not in off}
        base.update({e["sym"]: (e["name"], e["kind"], 8) for e in self.cfg["extra"]})
        return base

    def members(self):
        """Je Aktie die Zeiträume, in denen Bots sie kaufen dürfen. Eigene Werte erst ab dem Tag, an dem sie dazukamen."""
        out = {s: windows(s) for s, _, kind, _ in UNIVERSE if kind == "stock"}
        out.update({e["sym"]: [(e.get("since", LISTED), OPEN)] for e in self.cfg["extra"]})
        return out

    def us(self, syms):
        return [REGION.get(s) == "USA" for s in syms]

    def stocks(self):
        return [s for s, x in self.info().items() if x[1] == "stock"]

    def reports_ready(self):
        """Einzelne Ausfälle dürfen den Start nicht verhindern."""
        syms = self.stocks()
        return self.feed.reports_done(syms) >= 0.9 * len(syms)

    def names(self):
        return {**{s: n for s, n, *_ in UNIVERSE}, **{e["sym"]: e["name"] for e in self.cfg["extra"]}}

    def variants(self):
        own = [Variant(f, json.loads(p), lev, True) for _, f, p, lev in self.store.q("SELECT * FROM custom")]
        seen, out = set(), []
        for v in defaults() + own:
            if v.vid not in seen and not (v.family == "hold" and v.p["wert"] in self.cfg["off"]):
                seen.add(v.vid)
                out.append(v)
        return out

    def say(self, phase, text, pct=0):
        self.status = {"phase": phase, "text": text, "pct": round(pct)}

    # ------------------------------------------------------------ Ablauf
    def run(self):
        """Hauptschleife im Hintergrund."""
        first, last_poll, retry = True, 0, False
        while True:
            try:
                if self.store is None:
                    self.open_store()
                    self.warm(time.time())
                now = time.time()
                while self.jobs:
                    self.jobs.pop(0)()
                    first = first or self.m is None
                self.announce(now)
                due_bar, polled = now >= self.next_done(last_poll), False
                # Fehlen noch Jahresberichte, auch bei geschlossener Börse weitermachen statt bis zum nächsten Handelstag zu warten
                late = now - last_poll >= 600 and not self.reports_ready()
                if first or retry or due_bar or late or (market_open(now) and now - last_poll >= POLL):
                    last_poll = now
                    with self.work:
                        self.cycle(now, loud=self.m is None)
                    polled = True
                if self.m is not None and (polled and not due_bar or not market_open(now)):
                    self.refine(now)
                    first, retry = self.m is None, False
                    if first:
                        time.sleep(30)
            except Unavailable as e:
                self.say("error", str(e))
                time.sleep(20)
            except Refused as e:
                log.warning("%s", e)
                if self.m is None:
                    self.say("error", f"{e}. Nächster Versuch in 10 Minuten.")
                else:
                    self.say("ok", "Yahoo Finance nimmt gerade keine Abrufe an. Bis dahin gelten die gespeicherten Kurse.")
                retry = True
                self.wake.wait(600)
            except Exception as e:
                log.exception("Fehler im Ablauf")
                self.say("error", f"Interner Fehler, neuer Versuch läuft: {e}")
                first = True
                time.sleep(30)
            self.wake.wait(20)
            self.wake.clear()

    @staticmethod
    def next_done(after):
        """Nächster Zeitpunkt nach after, zu dem eine Stundenkerze fertig wird."""
        t = int(after)
        base = t - t % 3600
        for k in range(-3, 100):
            start = base + k * 3600
            d = local(start)
            if d.weekday() < 5 and 9 <= d.hour <= 17:
                end = min(start + 3600, at(d.toordinal(), 17, 35)) + 16 * 60
                if end > t:
                    return end + 30
        return t + 3600

    def warm(self, now):
        """Nach einem Neustart sofort mit den gespeicherten Kursen weitermachen, ganz ohne Abruf.

        Gerechnet wird nur bis zur zuletzt gehandelten Kerze. Neuere sind vielleicht erst für
        einen Teil der Werte geladen und kommen beim nächsten Abruf vollständig dazu.
        """
        cur = self.store.get("cursor")
        if cur and self.store.get("rules") == RULES:
            with self.work:
                self.step(min(now, cur["ts"] + HOUR + DELAY), loud=True)
            if self.m is not None:
                self.say("ok", "Aktuell", 100)

    def cycle(self, now, daily=None, loud=False):
        info = self.info()
        if loud:
            self.say("data", "Lädt echte Kurse", 0)
        self.feed.refresh(list(info), daily=daily, progress=lambda i, n, s: loud and self.say(
            "data", f"Lädt echte Kurse: {info[s][0]}", i / n * 50), since=self.since(now))
        self.widen(list(info), now)
        if self.store.get("rules") != RULES:
            if self.store.get("cursor"):
                log.info("Rechenregeln geändert, rechne neu")
                self.wipe()
            self.store.set("rules", RULES)
        waiting = not self.reports_ready()
        reports = self.feed.refresh_reports(self.stocks(), now, lambda i, n, s: loud and self.say(
            "data", f"Lädt Jahresberichte: {info[s][0]}", 50 + i / n * 10))
        if waiting and self.reports_ready():  # Was mit halben Daten gerechnet wurde, zählt nicht
            with self.store.tx():
                for v in self.variants():
                    if v.f.get("reports"):
                        for t in ("state", "equity", "trades"):
                            self.store.q(f"DELETE FROM {t} WHERE vid=?", (v.vid,))
            reports = True
        loud = loud or self.m is None
        newest = self.store.q("SELECT MAX(ts) FROM bars_h")[0][0]
        if newest is None:
            why = next(iter(self.feed.errors.values()), "")
            self.say("error", f"Noch keine Kurse erhalten, neuer Versuch läuft. {why}")
            return
        cursor = self.store.get("cursor")
        if cursor is None and self.feed.errors:  # vor der Rückrechnung Ausfälle noch einmal versuchen
            self.feed.refresh([s for s in info if s in self.feed.errors], daily=True)
        open_split = self.store.q("SELECT 1 FROM splits WHERE applied=0")
        fresh = cursor is None or open_split or reports or self.m is None or any(
            t > cursor["ts"] and bar_done(t, now) for t, in self.store.q("SELECT DISTINCT ts FROM bars_h WHERE ts>?", (cursor["ts"],)))
        if fresh:
            self.step(now, loud)
        self.announce(now, True)
        self.say("ok", "Aktuell", 100)

    def refine(self, now):
        """5-Minuten-Kurse nachladen. Im Handel ersetzt das zwischen zwei Stundenkerzen deren Abruf, kostet also nichts extra."""
        since = now - POLL * 0.9 if market_open(now) else last_done(now)
        self.feed.refresh_fine(list(self.info()), since, lambda: self.jobs or time.time() >= self.next_done(now))

    def since(self, now):
        """Was seit diesem Zeitpunkt geladen wurde, ist noch frisch genug."""
        return last_done(now) if self.store.get("cursor") or not market_open(now) else now - 7200

    def widen(self, syms, now):
        """Nach einer Erweiterung der Werteliste neu rechnen, solange kaum Live-Ergebnisse da sind.

        Später stoßen neue Werte einfach dazu, damit keine Live-Historie verloren geht.
        """
        known, cur = self.store.get("known"), self.store.get("cursor")
        if cur and set(syms) - set(known or []):
            since = self.store.get("live_since") or cur["ts"]
            if now - since < 7 * 86400:
                log.info("Werteliste erweitert, rechne neu")
                self.wipe()
        self.store.set("known", syms)

    def step(self, now, loud=False):
        """Neue Kerzen handeln und neue Varianten nachrechnen."""
        info = self.info()
        if loud:
            self.say("signals", "Berechnet Signale", 60)
        m = Market.load(self.store, info, now, self.members())
        if m is None:
            return
        # Bots nach Firmenzahlen erst nachrechnen, wenn fast alle Zahlen da sind, sonst stimmt ihre Historie nicht
        ready = self.reports_ready()
        vs = [v for v in self.variants() if ready or not v.f.get("reports")]
        sig = compute(m, vs, lambda i, n: loud and self.say("signals", "Berechnet Signale", 60 + i / n * 15))
        spread = [info[s][2] * self.cfg["spread"] for s in m.syms]
        cur = self.store.get("cursor")
        start = self.store.get("start")
        if start is None:
            start = int(max(now - self.cfg["months"] * 30.4 * 86400, m.ts[0]))
            self.store.set("start", start)
        saved = dict(self.store.q("SELECT vid, blob FROM state")) if cur else {}
        old = [v for v in vs if v.vid in saved]
        new = [v for v in vs if v.vid not in saved]
        rows, trades, parts, live = [], [], {}, []
        last_day = cur["day"] if cur else 0
        cfg = (self.cfg["fee"], self.cfg["rate"] / 100, self.us(m.syms))

        if old:
            book = Book.join([self.revive(saved[v.vid], m, v.vid, cur["ts"], trades) for v in old])
            ex = Exchange(m, old, sig, book, spread, *cfg)
            ts, eqs, last_day = replay(m, ex, int(np.searchsorted(m.ts, cur["ts"], "right")), cur["day"])
            rows += [(v.vid, t, e[i].astype(np.float32).tobytes()) for t, e in zip(ts, eqs) for i, v in enumerate(old)]
            live = ex.trades
            trades += live
            parts.update({v.vid: book.part(i) for i, v in enumerate(old)})
        if new:
            book = Book(len(new), B, len(m.syms), BUDGETS)
            ex = Exchange(m, new, sig, book, spread, *cfg)
            i0 = int(np.searchsorted(m.ts, start))
            ts, eqs, day2 = replay(m, ex, i0, int(m.bar_day[min(i0, len(m.ts) - 1)]) - 1,
                                   lambda i, n: loud and self.say("replay", "Rechnet die Bots zurück", 75 + i / max(n, 1) * 23))
            book.start[:] = m.ts[-1]  # ab hier läuft der Bot live
            last_day = max(last_day, day2)
            rows += [(v.vid, t, e[i].astype(np.float32).tobytes()) for t, e in zip(ts, eqs) for i, v in enumerate(new)]
            trades += ex.trades
            parts.update({v.vid: book.part(i) for i, v in enumerate(new)})

        syms = np.array(m.syms)
        with self.store.tx():
            for s, r in self.store.q("SELECT sym, ratio FROM splits WHERE applied=0"):  # alte Trades in neue Stückzahlen umrechnen
                self.store.q("UPDATE trades SET qty=qty*?, px=px/? WHERE sym=? AND ts<=?", (r, r, s, cur["ts"] if cur else 0))
            self.store.many("INSERT OR REPLACE INTO equity VALUES(?,?,?)", rows)
            self.store.many("INSERT INTO trades(vid,b,ts,sym,side,qty,px,fee,pnl,reason) VALUES(?,?,?,?,?,?,?,?,?,?)", trades)
            self.store.many("INSERT OR REPLACE INTO state VALUES(?,?)", [(k, pack(syms=syms, **p)) for k, p in parts.items()])
            self.store.q("UPDATE splits SET applied=1")
            self.store.set("cursor", {"ts": int(m.ts[-1]), "day": last_day})
            if not cur:
                self.store.set("live_since", int(m.ts[-1]))
        # Gewichte und Zwischenergebnisse sind groß und werden nur zum Rechnen gebraucht
        with np.errstate(all="ignore"):
            m.firms = {k: x[-1] for part in (figures(m, "d"), marks(m, "d")) for k, x in part.items()} if m.reports else {}
        m.cache = {}
        sig = {k: Signal(None, None, s.power, s.note) for k, s in sig.items()}
        with self.lock:
            self.m, self.vs, self.sig = m, vs, sig
            self.book = Book.join([parts[v.vid] for v in vs])
            self.load_equity()
        self.notify(live, now)

    def revive(self, blob, m, vid, ts, trades):
        """Gespeicherten Zustand auf die aktuelle Werteliste übertragen und Splits anwenden."""
        z = unpack(blob)
        N = len(m.syms)
        out = {k: z[k] for k in Book.F2}
        for k in Book.F3:
            out[k] = np.full((B, N), np.nan if k == "pend" else 0.0)
        for j, s in enumerate(z["syms"].tolist()):
            if s in m.col:
                for k in Book.F3:
                    out[k][:, m.col[s]] = z[k][:, j]
            elif (z["qty"][:, j] > 0).any():  # nicht mehr in der Werteliste: zum letzten bekannten Kurs verkaufen
                q, avg, fee = z["qty"][:, j], z["avg"][:, j], self.cfg["fee"]
                last = self.store.q("SELECT c FROM bars_h WHERE sym=? AND ts<=? ORDER BY ts DESC LIMIT 1", (s, ts))
                px, held = np.full(B, last[0][0]) if last else avg, q > 0
                pnl = np.where(held, q * (px - avg) - fee, 0)
                out["cash"] = out["cash"] + np.where(held, q * px - fee, 0)
                for k, x in (("fees", fee * held), ("count", held), ("sells", held), ("wins", pnl > 0)):
                    out[k] = out[k] + x
                trades += [(vid, int(b), ts, s, "S", float(q[b]), float(px[b]), fee, float(pnl[b]), "gone") for b in np.flatnonzero(held)]
        for s, r in self.store.q("SELECT sym, ratio FROM splits WHERE applied=0"):
            if s in m.col:
                out["qty"][:, m.col[s]] *= r
                out["avg"][:, m.col[s]] /= r
        return out

    def load_equity(self):
        """Kapitalverläufe als Matrix [Variante, Budget, Zeit]."""
        ts = [t for t, in self.store.q("SELECT ts FROM equity WHERE vid=? ORDER BY ts", (self.vs[0].vid,))]
        E = np.full((len(self.vs), len(ts), B), np.nan, np.float32)
        pos = {t: i for i, t in enumerate(ts)}
        for i, v in enumerate(self.vs):
            r = self.store.q("SELECT ts, blob FROM equity WHERE vid=? ORDER BY ts", (v.vid,))
            E[i, [pos[t] for t, _ in r if t in pos]] = np.frombuffer(b"".join(b for t, b in r if t in pos), np.float32).reshape(-1, B)
        self.ts = np.array(ts, np.int64)
        self.eq = E.transpose(0, 2, 1)
        days = np.array([day_of(t) for t in ts])
        self.day_idx = np.flatnonzero(np.append(days[1:] != days[:-1], True)) if ts else np.array([], int)
        self.version += 1
        self.rank_cache = {}

    # ------------------------------------------------------------ Bewertung
    def prices(self):
        """Letzte Kerze, überschrieben durch neuere Einzelkurse."""
        px = self.m.C[-1].copy()
        for s, (p, t) in list(self.feed.quotes.items()):
            j = self.m.col.get(s)
            if j is not None and t > self.m.ts[-1] and np.isfinite(px[j]) and 0.6 < p / px[j] < 1.6:
                px[j] = p
        return px

    def today(self):
        """Tag des neuesten Kurses; vormittags schon vor der ersten fertigen Kerze der neue Tag."""
        return max([int(self.m.bar_day[-1])] + [day_of(t) for _, t in list(self.feed.quotes.values())])

    def traded(self):
        """Je Wert der Tag seines letzten Kurses. An Feiertagen handeln manche Börsen und andere nicht."""
        m = self.m
        day = m.bar_day[len(m.ts) - 1 - np.argmax(m.valid[::-1], axis=0)].copy()
        for s, (_, t) in list(self.feed.quotes.items()):
            if s in m.col:
                day[m.col[s]] = max(day[m.col[s]], day_of(t))
        return day

    def prev_close(self):
        """Je Wert der Schlusskurs vor seinem letzten Handelstag."""
        m = self.m
        return m.dC[np.maximum(np.searchsorted(m.days, self.traded()) - 1, 0), np.arange(len(m.syms))]

    def grid(self, b):
        """Tagesendwerte [Variante, Tag] samt ihrer Kerzenindizes; der letzte Tag ist heute."""
        idx = self.day_idx
        if self.today() > self.m.bar_day[-1]:
            idx = np.append(idx, idx[-1])
        return self.eq[:, b, :][:, idx], idx

    def current(self):
        return self.book.cash + np.nansum(self.book.qty * self.prices(), -1)

    def _base(self, period, last):
        """Index der Tageswerte, gegen den gerechnet wird; -1 steht für das Startbudget."""
        n = {"1d": 1, "1w": 5, "1m": 21, "3m": 63, "6m": 126}.get(period)
        return -1 if n is None or n > last else last - n

    def scores(self, b, period, metric, back=0, now=None):
        """Kennzahl aller Varianten für ein Budget, wahlweise vor back Handelstagen."""
        D, idx = self.grid(b)
        last = D.shape[1] - 1 - back
        if last < 0:
            return None
        end = D[:, last] if back or now is None else now[:, b]
        if period == "live":
            start = self.book.start[:, b]
            i = np.clip(np.searchsorted(self.ts, start, "right") - 1, 0, len(self.ts) - 1)
            base = self.eq[np.arange(len(D)), b, i]
            k = min(int(np.searchsorted(idx, i.min())), last)
            if back and idx[last] < i.min():
                return None
        else:
            k = self._base(period, last)
            base = np.full(len(D), float(BUDGETS[b])) if k < 0 else D[:, k]
        if metric != "ret":
            seg = np.concatenate([base[:, None], D[:, k + 1:last], end[:, None]], 1)
            r = np.diff(seg, axis=1) / np.maximum(seg[:, :-1], 1)
            if metric == "adjusted":
                return risk.adjusted(np.nan_to_num(r))
            if metric == "sweet":  # Gewinn je Prozent größtem Rückgang
                return (end / np.maximum(base, 1) - 1) / np.maximum(self.setback(seg), 0.01)
            sd = r.std(1)
            return np.divide(r.mean(1) * np.sqrt(252), sd, out=np.zeros(len(sd)), where=sd > 1e-9)
        return end / np.maximum(base, 1) - 1

    @staticmethod
    def setback(path):
        """Größter Rückgang je Zeile, als positive Zahl."""
        path = np.nan_to_num(path)
        return (1 - path / np.maximum(np.maximum.accumulate(path, axis=1), 1)).max(1)

    def allowed(self, lev, cat=None):
        # Kaufen und Halten ist der Maßstab, kein Teilnehmer der Rangliste
        return np.array([(lev or v.lev == 1) and (v.cat == cat if cat else v.cat != "Vergleich") for v in self.vs])

    @staticmethod
    def places(score, mask):
        s = np.where(mask & np.isfinite(score), score, -np.inf)
        order = np.argsort(-s, kind="stable")
        rank = np.empty(len(s), int)
        rank[order] = np.arange(1, len(s) + 1)
        return rank

    def luck(self, b, period):
        """Je Bot die Spanne, in der 90 von 100 Zufallsdepots im selben Zeitraum liegen, sonst None."""
        key = ("luck", b, period)
        if key not in self.rank_cache:
            idx, out = self.day_idx, []
            first = int(np.searchsorted(self.m.days, day_of(int(self.ts[0]))))
            start = np.searchsorted(idx, np.searchsorted(self.ts, self.book.start[:, b], "right") - 1)
            for i, v in enumerate(self.vs):
                c = luck.choice(v)
                if c is None:
                    out.append(None)
                    continue
                if ("path", *c) not in self.rank_cache:
                    self.rank_cache["path", *c] = luck.paths(self.m, first, *c)
                path = self.rank_cache["path", *c]
                k = int(start[i]) if period == "live" else self._base(period, len(idx) - 1)
                at_ = ("band", c, k, v.lev)
                if at_ not in self.rank_cache:
                    self.rank_cache[at_] = [num(x) for x in luck.band(path, min(k + 1, path.shape[1] - 1), v.lev, self.cfg["rate"] / 100)]
                out.append(self.rank_cache[at_])
            self.rank_cache[key] = out
        return self.rank_cache[key]

    def ranking(self, budget, period="all", metric="ret", lev=True, cat=None, back=1, max_risk=7, beat=False):
        b = BUDGETS.index(budget)
        now = self.current()
        mask = self.allowed(lev, cat)
        s = self.scores(b, period, metric, 0, now)
        r = s if metric == "ret" else self.scores(b, period, "ret", 0, now)
        klass, stars, _ = self.risks(b)
        if max_risk < 7:
            mask = mask & (klass <= max_risk) & (klass > 0)
        bench = next((k for k, x in enumerate(self.vs) if x.vid == BENCH), None)
        if beat and bench is not None:
            mask = mask & (r > r[bench])
        rank = self.places(s, mask)
        ps = self.scores(b, period, metric, back)
        prev = self.places(ps, mask) if ps is not None else None
        best, days10 = self.history(b, lev, cat)
        D, _ = self.grid(b)
        k = self._base(period, D.shape[1] - 1)
        first = np.full((len(D), 1), float(BUDGETS[b])) if k < 0 else D[:, k:k + 1]
        dd = self.setback(np.concatenate([first, D[:, k + 1:-1], now[:, b:b + 1]], 1))
        names, out, chance = self.names(), [], self.luck(b, period)
        for i in np.argsort(rank):
            if not mask[i]:
                continue
            v = self.vs[i]
            line = np.append(D[i, -60:-1], now[i, b])
            out.append({"vid": v.vid, "name": v.title(names), "family": v.f["name"], "cat": v.cat, "lev": v.lev, "custom": v.custom,
                        "rank": int(rank[i]), "prev": int(prev[i]) if prev is not None else None,
                        "ret": num(r[i]), "score": num(s[i]), "equity": num(now[i, b]), "best": int(min(best[i], rank[i] if period == "all" and metric == "ret" else best[i])),
                        "days10": int(days10[i]), "trades": int(self.book.count[i, b]), "paused": bool(self.book.paused[i, b]),
                        "bench": num(r[bench]) if bench is not None else None, "luck": chance[i], "since": int(self.book.start[i, b]),
                        "risk": int(klass[i]), "stars": int(stars[i]), "setback": num(dd[i]),
                        "spark": [round(float(x), 1) for x in line[:: max(1, len(line) // 30)]] + [round(float(line[-1]), 1)]})
        return out

    def history(self, b, lev, cat):
        """Beste je erreichte Platzierung und Tage in den Top 10 nach Gesamtrendite."""
        key = (b, lev, cat)
        if key not in self.rank_cache:
            D = np.where(self.allowed(lev, cat)[:, None], np.nan_to_num(self.eq[:, b, :][:, self.day_idx]), -1)
            place = np.argsort(np.argsort(-D, axis=0, kind="stable"), axis=0) + 1
            settled = place[:, 20:] if place.shape[1] > 25 else place  # die ersten Tage sind Zufall
            self.rank_cache[key] = (settled.min(1), (settled <= 10).sum(1))
        return self.rank_cache[key]

    def risks(self, b):
        """Risikoklasse, Sterne und Tagesrenditen aller Bots, einmal je neuer Kerze gerechnet."""
        key = ("risk", b)
        if key not in self.rank_cache:
            r = risk.returns(self.eq[:, b, :][:, self.day_idx], BUDGETS[b])
            self.rank_cache[key] = (*risk.ratings(r, self.allowed(True)), r)
        return self.rank_cache[key]

    def profile(self, i, b, held):
        """Alle Risikokennzahlen eines Bots neben denen des MSCI World."""
        klass, stars, R = self.risks(b)
        bench = next((k for k, x in enumerate(self.vs) if x.vid == BENCH), None)
        dates = [local(int(t)) for t in self.ts[self.day_idx]]
        months = np.array([d.year * 12 + d.month for d in dates])
        clean = lambda f: {k: num(v) for k, v in f.items()}
        pnl = [p for p, in self.store.q("SELECT pnl FROM trades WHERE vid=? AND b=? AND pnl IS NOT NULL", (self.vs[i].vid, b))]
        loss, bk = -sum(p for p in pnl if p < 0), self.book
        return {"risk": int(klass[i]), "stars": int(stars[i]), "days": len(months), "enough": risk.MIN_DAYS,
                "bot": clean(risk.figures(R[i], months, R[bench] if bench is not None and bench != i else None)),
                "bench": clean(risk.figures(R[bench], months)) if bench is not None and bench != i else None,
                "bench_risk": int(klass[bench]) if bench is not None else None,
                "copy": {"per_month": num(bk.count[i, b] / max(len(months) / 21, 1)), "cost": num(bk.fees[i, b] / BUDGETS[b]),
                         "profit_factor": num(sum(p for p in pnl if p > 0) / loss) if loss > 0 else None,
                         "positions": len(held), "top": max((x["weight"] for x in held), default=0)}}

    # ------------------------------------------------------------ Einblick in einen Bot
    def index(self, vid):
        for i, v in enumerate(self.vs):
            if v.vid == vid:
                return i
        raise KeyError(vid)

    def insight(self, i, b):
        """Was der Bot hält, als Nächstes handelt und worauf er lauert."""
        v, bk, m, px = self.vs[i], self.book, self.m, self.prices()
        names = self.names()
        qty, avg = bk.qty[i, b], bk.avg[i, b]
        eq = float(bk.cash[i, b] + np.nansum(qty * px))
        d, sell, buy = plan(bk.pend[i, b], qty, px, np.array(eq), v.lev)
        s = self.sig[v.vid]
        prev = self.prev_close()
        item = lambda j: {"sym": m.syms[j], "name": names.get(m.syms[j], m.syms[j]), "px": num(px[j]), "day": num(px[j] / prev[j] - 1),
                          "power": num(s.power[j]), "note": s.note[j]}
        held = [{**item(j), "qty": num(qty[j], 6), "avg": num(avg[j]), "value": num(qty[j] * px[j]), "weight": num(qty[j] * px[j] / max(eq, 1)),
                 "pnl": num((px[j] - avg[j]) * qty[j]), "pnl_pct": num(px[j] / avg[j] - 1) if avg[j] else 0}
                for j in np.argsort(-np.nan_to_num(qty * px)) if qty[j] > 0]
        orders = [{**item(j), "side": "B" if buy[j] else "S", "value": num(abs(d[j]))} for j in np.flatnonzero(buy | sell)]
        busy = {x["sym"] for x in held} | {x["sym"] for x in orders}
        watch = [] if v.cat == "Vergleich" else [item(j) for j in np.argsort(-s.power, kind="stable") if s.power[j] >= 40 and m.syms[j] not in busy][:6]
        return {"held": held, "orders": orders, "watch": watch, "cash": num(bk.cash[i, b]), "equity": num(eq)}

    def detail(self, vid, budget, lev=True):
        i, b = self.index(vid), BUDGETS.index(budget)
        v, bk = self.vs[i], self.book
        now = self.current()
        E = self.eq[i, b]
        D = np.append(E[self.day_idx][:-1], now[i, b])
        r = np.diff(np.append(BUDGETS[b], D)) / np.maximum(np.append(BUDGETS[b], D[:-1]), 1)
        full = np.append(BUDGETS[b], np.append(E, now[i, b]))
        dd = float((full / np.maximum.accumulate(full) - 1).min())
        bench = next((k for k, x in enumerate(self.vs) if x.vid == BENCH), None)
        t = np.append(self.ts, max(int(time.time()) if market_open(time.time()) else 0, int(self.ts[-1]) + 3600))
        field = self.ranking(budget, lev=lev or v.lev > 1, cat="Vergleich" if v.cat == "Vergleich" else None)
        rank = next(x for x in field if x["vid"] == vid)
        sells, look = bk.sells[i, b], self.insight(i, b)
        return {"vid": vid, "name": v.title(self.names()), "family": v.f["name"], "fkey": v.family, "cat": v.cat, "desc": v.f["desc"], "lev": v.lev,
                "fav": vid in self.cfg["favs"], "alert": [vid, budget] in self.cfg["alerts"], "custom": v.custom, "tf": v.tf, "params": v.p, "labels": {k: x[0] for k, x in v.f["params"].items()},
                "budget": budget, "paused": bool(bk.paused[i, b]), "live_from": int(bk.start[i, b]), "rank": rank, "field": len(field),
                "ts": t.tolist(), "eq": [round(float(x), 2) for x in np.append(E, now[i, b])],
                "bench": [round(float(x), 2) for x in np.append(self.eq[bench, b], now[bench, b])] if bench is not None and v.vid != BENCH else None,
                "stats": {"ret": num(now[i, b] / BUDGETS[b] - 1),
                          "live": num(self.scores(b, "live", "ret", 0, now)[i]),
                          "sharpe": num(self.scores(b, "all", "sharpe", 0, now)[i]), "drawdown": num(dd),
                          "vol": num(r.std() * np.sqrt(252)), "win": num(bk.wins[i, b] / sells) if sells else None,
                          "trades": int(bk.count[i, b]), "fees": num(bk.fees[i, b]), "best_day": num(r.max()), "worst_day": num(r.min())},
                "budgets": [{"budget": x, "ret": num(now[i, k] / x - 1)} for k, x in enumerate(BUDGETS)],
                "profile": self.profile(i, b, look["held"]), **look}

    def fine(self, vids, b, a, z, now=None):
        """Verläufe mehrerer Bots zwischen den Kerzen a und z in 5-Minuten-Schritten.

        Liefert (Zeiten, Lage auf der Stundenachse, Verläufe). now: aktuelles Kapital, wenn der Verlauf bis jetzt reicht.
        """
        m = self.m
        first, last = (int(np.searchsorted(m.ts, self.ts[k], "right")) - 1 for k in (a, z))
        g = Grid(self.store, m, first, last)
        pos = np.searchsorted(self.ts, m.ts, "right") - 1  # Kerze in den Kursen -> Kerze im Kapitalverlauf
        ts, x = np.append(self.ts[a], g.ts), np.append(0, pos[g.row] + g.tail - a - 1 + g.share)
        x = np.maximum.accumulate(np.maximum(x, 0))
        out = []
        for vid in vids:
            i = self.index(vid)
            rows = self.store.q("SELECT ts, sym, side, qty FROM trades WHERE vid=? AND b=? AND ts>?", (vid, b, int(self.ts[a])))
            eq = self.eq[i, b].astype(float)
            v = g.equity(m, eq[np.maximum(pos, 0)], self.book.qty[i, b], [(t, m.col[s], q if side == "B" else -q) for t, s, side, q in rows if s in m.col])
            out.append(np.append(eq[a], v))
        if now is not None:
            t = max([int(ts[-1])] + [q[1] for q in list(self.feed.quotes.values())])
            if x[-1] <= z - a:  # noch nichts nach der letzten fertigen Stunde
                ts, x, out = np.append(ts, t), np.append(x, z - a + 1.0), [np.append(v, 0) for v in out]
            ts[-1] = t
            for v, vid in zip(out, vids):
                v[-1] = now[self.index(vid), b]
        return ts, x, out

    def curves(self, vids, budget, start=0, end=None, limit=1200):
        """Verläufe so fein wie sinnvoll: bis rund einen Monat in 5-Minuten-Schritten, darüber stündlich."""
        b, now = BUDGETS.index(budget), self.current() if end is None else None
        a = max(0, int(np.searchsorted(self.ts, start, "right")) - 1)
        z = len(self.ts) - 1 if end is None else int(np.searchsorted(self.ts, end, "right")) - 1
        if z < a:
            raise ValueError("Der Zeitraum ist leer")
        if self.ts[z] - self.ts[a] <= SPAN:
            ts, x, out = self.fine(vids, b, a, z, now)
        else:
            ts, x = self.ts[a:z + 1], np.arange(z - a + 1.0)
            out = [self.eq[self.index(v), b, a:z + 1].astype(float) for v in vids]
            if now is not None:
                ts, x = np.append(ts, max(int(ts[-1]) + HOUR, *(q[1] for q in list(self.feed.quotes.values())), 0)), np.append(x, z - a + 1.0)
                out = [np.append(v, now[self.index(k), b]) for v, k in zip(out, vids)]
        keep = np.arange(len(ts))[::-1][::max(1, -(-len(ts) // limit))][::-1]  # vom Ende her, damit der letzte Stand dabei ist
        if keep[0]:
            keep = np.append(0, keep)
        return {"ts": ts[keep].tolist(), "x": [round(float(v), 3) for v in x[keep]], "vals": [[num(v) for v in y[keep]] for y in out]}

    def curve(self, vid, budget, start=0, end=None):
        """Verlauf eines Bots neben dem MSCI World für den Graphen auf seiner Seite."""
        vids = [vid] + ([BENCH] if vid != BENCH and any(v.vid == BENCH for v in self.vs) else [])
        c = self.curves(vids, budget, start, end)
        return {"ts": c["ts"], "x": c["x"], "eq": c["vals"][0], "bench": c["vals"][1] if len(vids) > 1 else None}

    def price(self, sym, days):
        """Kursverlauf eines Werts, je nach Zeitraum in 5 Minuten, Stunden oder Tagen."""
        m, px = self.m, self.prices()
        j = m.col[sym]
        seen = np.flatnonzero(m.valid[:, j])
        stamp = max(int(m.ts[-1]), self.feed.quotes.get(sym, (0, 0))[1])
        if days <= 32:
            first = max(0, int(np.searchsorted(m.ts, m.ts[-1] - days * 86400, "right")) - 1)
            g = Grid(self.store, m, first, len(m.ts) - 1)
            ts, v = np.append(m.ts[first], g.ts), np.append(m.C[first, j], m.C[g.row, j] * (1 + g.gap[:, j]))
        elif days <= 200:
            seen = seen[m.ts[seen] >= m.ts[-1] - days * 86400]
            ts, v = m.ts[seen], m.C[seen, j]
        else:
            ok = np.isfinite(m.dC[:, j]) & (m.days >= m.days[-1] - days)
            ts, v = np.array([at(int(d), 17, 35) for d in m.days[ok]]), m.dC[ok, j]
        ts, v = np.array(ts), np.array(v, float)
        if stamp > ts[-1]:
            ts, v = np.append(ts, stamp), np.append(v, px[j])
        v[-1] = px[j]
        step = max(1, -(-len(ts) // 1200))
        keep = np.arange(len(ts))[::-1][::step][::-1]
        return {"ts": ts[keep].tolist(), "vals": [num(x) for x in v[keep]]}

    def period(self, vid, budget, start=0, end=None):
        """Was in einem Zeitraum Gewinn oder Verlust gebracht hat, aufgeteilt nach Werten.

        start: Schlusskurs dieser Kerze ist der Ausgangspunkt, 0 heißt ab Startbudget.
        end: letzte Kerze des Zeitraums, None heißt bis jetzt.
        """
        i, b = self.index(vid), BUDGETS.index(budget)
        a = int(np.searchsorted(self.ts, start, "right")) - 1 if start else -1
        z = len(self.ts) - 1 if end is None else int(np.searchsorted(self.ts, end, "right")) - 1
        if z < a or z < 0:
            raise ValueError("Der Zeitraum ist leer")
        rows = self.store.q("SELECT ts,sym,side,qty,px,fee FROM trades WHERE vid=? AND b=? AND ts<=? ORDER BY ts, id", (vid, b, int(self.ts[z])))
        parts, eq0, eq1 = self.contributions(i, b, rows, a, z, end is None)
        names, base = self.names(), max(eq0, 1)
        E = np.append(eq0, self.eq[i, b, a + 1:z + 1])
        if end is None:
            E[-1] = eq1
        # Tagesveränderungen im Zeitraum, dazu der Wert, der den Tag geprägt hat
        idx = self.day_idx[(self.day_idx > a) & (self.day_idx < z)]
        cut = np.concatenate([[a], idx, [z]]).astype(int) if z > a else np.array([a], int)
        D = E[cut - a]
        r = np.diff(D) / np.maximum(D[:-1], 1)

        def day(k):
            p, _, _ = self.contributions(i, b, rows, int(cut[k]), int(cut[k + 1]), end is None and cut[k + 1] == z)
            lead = (max if r[k] > 0 else min)(p, key=lambda s: p[s][0]) if p else None
            return {"ts": int(self.ts[cut[k + 1]]), "ret": num(r[k]), "name": names.get(lead, lead)}
        days = [day(int(k)) for k in (r.argmax(), r.argmin())] if len(r) > 1 else [None, None]
        bench = next((k for k, x in enumerate(self.vs) if x.vid == BENCH), None)
        lo = self.ts[a] if a >= 0 else 0
        inside = [t for t in rows if t[0] > lo]
        out = {"from": int(lo) or None, "to": int(self.ts[z]), "start": num(eq0), "end": num(eq1), "gain": num(eq1 - eq0), "ret": num(eq1 / base - 1),
               "trades": len(inside), "fees": num(sum(t[5] for t in inside)),
               "best_day": days[0] if days[0] and days[0]["ret"] > 0 else None, "worst_day": days[1] if days[1] and days[1]["ret"] < 0 else None,
               "parts": [{"sym": s, "name": names.get(s, s), "gain": num(g), "points": num(g / base), "trades": n, "held": h}
                         for s, (g, n, h) in sorted(parts.items(), key=lambda kv: -kv[1][0])],
               "interest": num(eq1 - eq0 - sum(p[0] for p in parts.values())) if self.vs[i].lev > 1 else None, "bench": None}
        if bench is not None and self.vs[i].vid != BENCH:
            b0 = budget if a < 0 else self.eq[bench, b, a]
            b1 = self.current()[bench, b] if end is None else self.eq[bench, b, z]
            out["bench"] = num(b1 / b0 - 1)
        return out

    def contributions(self, i, b, rows, a, z, now):
        """Gewinn je Wert zwischen Kerze a und z: Wertänderung, Käufe, Verkäufe, Gebühren, Dividenden."""
        m, last = self.m, {}
        lo = int(self.ts[a]) if a >= 0 else 0
        hi = int(self.ts[z])
        row = lambda k: int(np.searchsorted(m.ts, self.ts[k], "right")) - 1
        px0, px1 = (m.C[row(a)] if a >= 0 else None), (self.prices() if now else m.C[row(z)])
        d0, d1 = day_of(lo) if lo else day_of(int(self.ts[0])) - 1, day_of(hi)
        divs = {}
        for d, items in m.divs.items():
            if d0 < d <= d1:
                for col, amt in items:
                    divs.setdefault(m.syms[col], []).append((at(int(d), 0), amt))
        flow, held0, held1, count, paid = {}, {}, {}, {}, {}
        by = {}
        for t in rows:
            if t[0] <= hi:
                by.setdefault(t[1], []).append(t)
        for sym, ts in by.items():
            for t, _, side, q, px, fee in ts:
                k = 1 if side == "B" else -1
                held1[sym] = held1.get(sym, 0) + k * q
                last[sym] = px
                if t <= lo:
                    held0[sym] = held0.get(sym, 0) + k * q
                else:
                    flow[sym] = flow.get(sym, 0) - k * q * px - fee
                    count[sym] = count.get(sym, 0) + 1
            for t, amt in divs.get(sym, ()):
                paid[sym] = paid.get(sym, 0) + amt * sum(q if sd == "B" else -q for u, _, sd, q, _, _ in ts if u < t)
        out = {}
        for sym in by:
            j = m.col.get(sym)
            val = lambda q, px: 0 if abs(q) < 1e-9 else q * float(px[j] if j is not None else last[sym])
            q0, q1 = held0.get(sym, 0), held1.get(sym, 0)
            if abs(q0) > 1e-9 or sym in count:
                g = val(q1, px1) - (val(q0, px0) if a >= 0 else 0) + flow.get(sym, 0) + paid.get(sym, 0)
                out[sym] = (g, count.get(sym, 0), bool(q1 > 1e-9))
        eq0 = float(self.eq[i, b, a]) if a >= 0 else float(BUDGETS[b])
        eq1 = float(self.current()[i, b]) if now else float(self.eq[i, b, z])
        return out, eq0, eq1

    def trades(self, vid, budget, offset=0, limit=50, start=0, end=None):
        i, b, names = self.index(vid), BUDGETS.index(budget), self.names()
        live, span = self.book.start[i, b], (vid, b, start, end or 1 << 60)
        rows = self.store.q("SELECT ts,sym,side,qty,px,fee,pnl,reason FROM trades WHERE vid=? AND b=? AND ts>? AND ts<=? ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?",
                            (*span, limit, offset))
        total = self.store.q("SELECT COUNT(*) FROM trades WHERE vid=? AND b=? AND ts>? AND ts<=?", span)[0][0]
        return {"total": total, "rows": [dict(ts=t, sym=s, name=names.get(s, s), side=sd, qty=num(q, 6), px=num(p), fee=f, pnl=num(pl), reason=r, live=bool(t > live))
                                         for t, s, sd, q, p, f, pl, r in rows]}

    def overview(self, budget, lev=True, days=None):
        b = BUDGETS.index(budget)
        rk = self.ranking(budget, lev=lev)
        bots, held = rk, self.ranking(budget, cat="Vergleich")
        top10 = bots[:10]
        now = self.current()
        # Konsens: worin steckt das Geld der zehn Besten?
        px, m, names = self.prices(), self.m, self.names()
        weight, who = np.zeros(len(m.syms)), np.zeros(len(m.syms), int)
        prev = self.prev_close()
        for x in top10:
            k = self.index(x["vid"])
            val = np.nan_to_num(self.book.qty[k, b] * px)
            weight += val / max(now[k, b], 1) / self.vs[k].lev / len(top10)
            who += val > 0
        cons = [{"sym": m.syms[j], "name": names.get(m.syms[j], m.syms[j]), "bots": int(who[j]), "weight": num(weight[j]), "px": num(px[j]), "day": num(px[j] / prev[j] - 1)}
                for j in np.lexsort((-weight, -who)) if who[j]][:8]
        bench = next((x for x in held if x["vid"] == BENCH), None)
        foll = next((x for x in rk if x["vid"] == "follow-63-3"), None)
        movers = sorted((x for x in bots if x["prev"]), key=lambda x: x["rank"] - x["prev"])
        ids = [x["vid"] for x in top10]
        recent = self.store.q(f"SELECT vid,ts,sym,side,qty*px,pnl FROM trades WHERE b=? AND vid IN ({','.join('?' * len(ids))}) ORDER BY ts DESC, id DESC LIMIT 12", (b, *ids))
        titles = {x["vid"]: (x["name"], x["rank"]) for x in top10}
        line = lambda i: [round(float(x), 2) for x in np.append(self.eq[i, b][self.day_idx][:-1], now[i, b])]

        def tile(row, fav):
            i = self.index(row["vid"])
            return {**row, **self.insight(i, b), "fav": fav, "desc": self.vs[i].f["desc"], "tf": self.vs[i].tf, "curve": line(i), "live_from": int(self.book.start[i, b])}
        places = {x["vid"]: x for x in (rk if lev or not self.cfg["favs"] else self.ranking(budget)) + held}
        shown = {x["vid"]: x for x in rk}
        favs = [tile(shown.get(v) or {**places[v], "rank": None, "prev": None}, True) for v in self.cfg["favs"] if v in places]
        best = [tile(top10[0], False)] if top10[0]["vid"] not in self.cfg["favs"] else []
        tiles, bench_curve = favs + best, line(self.index(BENCH)) if bench else None
        if days:  # Kacheln zeigen nur den gewählten Zeitraum, dafür so fein wie möglich
            c = self.curves([x["vid"] for x in tiles] + [BENCH] * bool(bench), budget, int(self.ts[-1]) - days * 86400, limit=700)["vals"]
            tiles, bench_curve = [{**x, "curve": v} for x, v in zip(tiles, c)], c[-1] if bench else None
        return {"tiles": tiles, "curve_ts": self.ts[self.day_idx].tolist(), "bench_curve": bench_curve,
                "best_lev": next((x for x in bots if x["lev"] > 1), None), "top": top10, "consensus": cons, "bench": bench, "follow": foll,
                "risers": [x for x in movers[:5] if x["rank"] < x["prev"]],
                "recent": [dict(vid=v, bot=titles[v][0], rank=titles[v][1], ts=t, sym=s, name=names.get(s, s), side=sd, value=num(a), pnl=num(p)) for v, t, s, sd, a, p in recent],
                "beat": sum(x["ret"] > bench["ret"] for x in bots) if bench else None, "count": len(bots), "total": len(self.vs) * B}

    def ideas(self, budget, lev=True):
        """Worauf die zehn besten Bots setzen, mit Gründen, Ausstieg und bisheriger Trefferquote."""
        b, m, names = BUDGETS.index(budget), self.m, self.names()
        top = self.ranking(budget, lev=lev)[:10]
        idx = [self.index(x["vid"]) for x in top]
        px, prev, day, bk = self.prices(), self.prev_close(), self.traded(), self.book
        now = self.current()
        vol = lambda j: num(np.nanstd(np.diff(np.log(m.dC[-253:, j]))) * np.sqrt(252))
        bench = m.col.get(BENCHMARK)
        out = []
        todo = {i: plan(bk.pend[i, b], bk.qty[i, b], px, np.array(now[i, b]), self.vs[i].lev) for i in idx}
        for j in np.flatnonzero((bk.qty[idx, b] > 0).any(0) | np.any([todo[i][2] for i in idx], axis=0)):
            sym, one = m.syms[j], ideas.column(m, j)
            hold = [(x, i) for x, i in zip(top, idx) if bk.qty[i, b, j] > 0]
            fresh = [(x, i) for x, i in zip(top, idx) if todo[i][2][j] and not bk.qty[i, b, j] > 0]
            who = hold + fresh
            own = [self.vs[i] for _, i in who if self.vs[i].family not in ideas.META]
            kinds = {v.cat for v in own}
            entry = float(np.mean([bk.avg[i, b, j] for _, i in hold])) if hold else None
            since = [t for t in (self.last_entry(self.vs[i].vid, b, sym) for _, i in hold) if t]
            c = m.dC[:, j]
            mean = float(np.nanmean(c[-200:])) if np.isfinite(c[-200:]).all() and len(c) >= 200 else None
            x = {"sym": sym, "name": names.get(sym, sym), "px": num(px[j]), "day": num(px[j] / prev[j] - 1), "day_ts": at(int(day[j]), 12),
                 "bots": len(hold), "own": len(own), "kinds": len(kinds), "weight": num(np.mean([bk.qty[i, b, j] * px[j] / max(now[i, b], 1) / self.vs[i].lev for _, i in hold])) if hold else 0,
                 "entry": num(entry), "late": num(px[j] / entry - 1) if entry else None, "since": int(np.median(since)) if since else None,
                 "trend": num(px[j] / mean - 1) if mean else None, "vol": vol(j), "bench_vol": vol(bench) if bench is not None else 0,
                 "selling": sum(bool(todo[i][1][j]) for _, i in hold), "buying": len(fresh)}
            x["back"] = "breit" if len(who) >= 4 and len(kinds) >= 3 else "mittel" if len(who) >= 2 and len(kinds) >= 2 else "schmal"
            rules, reasons, x["leaving"] = {}, {}, 0
            for row, i in who:
                v = self.vs[i]
                s, e = self.sig[v.vid], ideas.exit_rule(v, one, str(m.kinds[j]))
                rivals = m.kinds == m.kinds[j] if v.family == "dual" else True  # Dual Momentum vergleicht nur Aktien-ETFs untereinander
                place = int(((s.power > s.power[j]) & rivals).sum()) + 1 if e["top"] and s.power[j] > 0 else None
                out_soon = bool(e["top"] and (place is None or place > e["top"]))
                x["leaving"] += out_soon
                bot = {"vid": v.vid, "name": row["name"], "rank": row["rank"], "place": place, "leaving": out_soon}
                rules.setdefault((e["kind"], e["text"]), {**e, "px": num(e["px"]), "dist": num(e["px"] / px[j] - 1) if e["px"] else None, "bots": []})["bots"].append(bot)
                if v.family not in ideas.META:
                    q = reasons.setdefault(v.f["name"], {"kind": v.f["name"], "why": [], "bots": 0})
                    q["bots"] += 1
                    text = ideas.reason(v, s.note[j], place)
                    if text not in q["why"]:
                        q["why"].append(text)
            order = {"stop": 0, "target": 1, "rule": 2}
            x["exits"] = sorted(rules.values(), key=lambda e: (order[e["kind"]], abs(e["dist"] or 0)))
            x["reasons"] = sorted(reasons.values(), key=lambda q: -q["bots"])
            g = ideas.guard(one)
            x["guard"] = {"px": num(g), "dist": num(g / px[j] - 1)} if g and g < px[j] else None
            x["pro"], x["con"] = ideas.pros_cons(x)
            out.append(x)
        level = {"breit": 0, "mittel": 1, "schmal": 2}
        out.sort(key=lambda x: (level[x["back"]], -x["bots"], -x["weight"]))
        return {"ideas": out, "sold": self.sold(top, b, px), "record": self.idea_record(b, lev), "ahead": ideas.AHEAD,
                "kinds": len({self.vs[i].cat for i in idx if self.vs[i].family not in ideas.META}), "copies": sum(self.vs[i].family in ideas.META for i in idx)}

    def last_entry(self, vid, b, sym):
        """Wann die jetzige Position eröffnet wurde: der erste Kauf nach dem letzten vollständigen Verkauf."""
        q, start = 0.0, None
        for t, side, n in self.store.q("SELECT ts, side, qty FROM trades WHERE vid=? AND b=? AND sym=? ORDER BY ts, id", (vid, b, sym)):
            if side == "B" and q <= 1e-6:
                start = t
            q += n if side == "B" else -n
        return start

    def sold(self, top, b, px):
        """Was die besten Bots in den letzten fünf Handelstagen ganz verkauft haben."""
        m, names = self.m, self.names()
        lo, found = at(int(m.days[-5:][0]), 0), {}
        for x in top:
            i = self.index(x["vid"])
            for t, sym, p, pnl, q in self.store.q("SELECT ts, sym, px, pnl, qty FROM trades WHERE vid=? AND b=? AND side='S' AND ts>=? ORDER BY ts", (x["vid"], b, lo)):
                if sym in m.col and not self.book.qty[i, b, m.col[sym]] > 0:
                    e = found.setdefault(sym, {"sym": sym, "name": names.get(sym, sym), "vids": set(), "ts": 0, "px": 0, "pnl": 0.0, "now": num(px[m.col[sym]])})
                    e["vids"].add(x["vid"])
                    if t >= e["ts"]:
                        e["ts"], e["px"] = t, num(p)
                    e["ret"] = num(pnl / max(p * q - pnl, 1))
        return [{**{k: v for k, v in e.items() if k not in ("vids", "pnl")}, "bots": len(e["vids"])} for e in sorted(found.values(), key=lambda e: (-len(e["vids"]), -e["ts"]))][:8]

    def idea_record(self, b, lev):
        """Rückschau über alle Wochen, einmal je neuer Kerze gerechnet."""
        key = ("ideas", b, lev)
        if key not in self.rank_cache:
            m, days = self.m, np.array([day_of(int(t)) for t in self.ts[self.day_idx]])
            use = np.flatnonzero(self.allowed(lev))
            H = []
            for i in use:
                rows = self.store.q("SELECT ts, sym, side, qty FROM trades WHERE vid=? AND b=?", (self.vs[i].vid, b))
                H.append(ideas.holdings(m, [(day_of(t), m.col[s], q if side == "B" else -q) for t, s, side, q in rows if s in m.col], days))
            res = ideas.record(m, days, self.eq[use][:, b][:, self.day_idx], np.stack(H), [self.vs[i].cat for i in use],
                               [self.vs[i].family in ideas.META for i in use], m.col[BENCHMARK]) if BENCHMARK in m.col else {}
            self.rank_cache[key] = {k: {q: num(x) for q, x in v.items()} for k, v in res.items()}
        return self.rank_cache[key]

    def favorite(self, vid, on):
        """Favoriten liegen auf dem Server, damit sie auf jedem Gerät gleich sind."""
        self.index(vid)
        rest = [v for v in self.cfg["favs"] if v != vid]
        if on and len(rest) >= 12:
            raise ValueError("Mehr als 12 Favoriten passen nicht auf die Übersicht")
        self.cfg = {**self.cfg, "favs": rest + [vid] if on else rest}
        self.store.set("settings", self.cfg)

    def article(self, vid, budget):
        """Erklärung der Strategie samt dem besten und dem schlechtesten echten Trade dieses Bots."""
        i, b, m, names = self.index(vid), BUDGETS.index(budget), self.m, self.names()
        v = self.vs[i]
        wert = "einen Korb aus 20 großen Aktien" if v.p.get("wert") == "KORB" else names.get(v.p.get("wert"), "")
        out = explain.article(v, wert)
        lab = labs.method(v)
        out["lab"] = {"level": lab[1], "finding": lab[3], "papers": labs.papers(lab[2])} if lab else None
        rows = self.store.q("SELECT ts,sym,side,qty,px,pnl FROM trades WHERE vid=? AND b=? ORDER BY ts, id", (vid, b))
        done = sorted((t for t in explain.trips(rows) if t["sym"] in m.col), key=lambda t: t["ret"])
        pick = ([("Ein guter Trade", done[-1])] if done and done[-1]["ret"] > 0 else []) + ([("Ein schlechter Trade", done[0])] if done and done[0]["ret"] < 0 else [])
        hourly = v.tf == "h"
        clock = m.ts if hourly else np.array([at(int(d), 17, 35) for d in m.days])
        price = m.C if hourly else m.dC
        out["examples"] = []
        for title, t in pick:
            j = m.col[t["sym"]]
            a, z = (int(np.searchsorted(clock, x)) for x in (t["start"], t["end"]))
            pad = max(30, (z - a) // 3)
            lo, hi = max(0, a - pad), min(len(clock), z + max(10, pad // 3) + 1)
            sel = np.arange(lo, hi)
            show = lambda x: [num(y) if np.isfinite(y) else None for y in x[sel]]
            out["examples"].append({"title": title, "sym": t["sym"], "name": names.get(t["sym"], t["sym"]), "ts": clock[sel].tolist(), "px": show(price[:, j]),
                                    "lines": [{"name": n, "vals": show(x)} for n, x in explain.lines(v, m, j)],
                                    "start": a - lo, "end": min(z, hi - 1) - lo, "buy": num(t["buy"]), "sell": num(t["sell"]), "from": t["start"], "to": t["end"], "ret": num(t["ret"]), "pnl": num(t["pnl"])})
        n = len(done)
        out["done"], out["won"] = n, sum(t["pnl"] > 0 for t in done)
        return out

    def firm(self, j):
        """Bewertung einer Aktie nach dem letzten Jahresbericht, den die Bots kennen dürfen."""
        f, day = self.m.firms, day_of(time.time())
        rows = [r[0] for r in self.m.reports.get(j, []) if r[0] + REPORT_LAG <= day]
        if not f or not rows:
            return None
        g = lambda k: num(f[k][j]) if np.isfinite(f[k][j]) else None
        turn = lambda x: num(1 / x) if x and x > 0 else None
        parts = [g(k) for k in ("guenstig", "gut", "stabil")]
        return {"day": at(int(rows[-1]), 12), "kgv": turn(g("gewinn")), "loss": (g("roe") or 0) < 0, "kbv": turn(g("buch")), "roe": g("roe"), "gpa": g("gpa"), "debt": g("schulden"),
                "marks": parts, "points": num(sum(parts) / 3) if None not in parts else None}

    def labs(self, budget, lev=True):
        """Methoden aus der Forschung mit ihren Bots, dazu die Aktien mit den besten Firmenzahlen."""
        m, names, b = self.m, self.names(), BUDGETS.index(budget)
        now = self.current()[:, b]
        ret = now / budget - 1
        bench = next((float(ret[i]) for i, v in enumerate(self.vs) if v.vid == BENCH), None)
        out = []
        for title, level, src, finding, how, mine in labs.METHODS:
            bots = sorted(({"vid": v.vid, "name": v.title(names), "ret": num(ret[i]), "lev": 1} for i, v in enumerate(self.vs) if v.lev == 1 and mine(v)), key=lambda x: -x["ret"])
            out.append({"title": title, "level": level, "papers": labs.papers(src), "finding": finding, "how": how, "bots": bots,
                        "mean": num(np.mean([x["ret"] for x in bots])) if bots else None})
        firms = sorted(({"sym": s, "name": names.get(s, s), **f} for j, s in enumerate(m.syms) if m.kinds[j] == "stock" for f in [self.firm(j)] if f and f["points"] is not None), key=lambda x: -x["points"])
        return {"methods": out, "bench": num(bench) if bench is not None else None, "start": int(self.ts[0]), "firms": firms[:10], "rated": len(firms), "loaded": self.feed.reports_done(self.stocks()), "stocks": len(self.stocks()), "decay": labs.papers(["decay"])[0]}

    def company(self, sym, budget, lev=True):
        """Alles zu einem Wert: Beschreibung, Kursverlauf und welche Bots ihn gerade halten."""
        m, b = self.m, BUDGETS.index(budget)
        j, px = m.col[sym], self.prices()
        c, prev = m.dC[:, j], self.prev_close()[j]
        ok = np.isfinite(c)
        back = lambda n: num(px[j] / c[-1 - n] - 1) if len(c) > n and np.isfinite(c[-1 - n]) else None
        r = np.diff(np.log(c[ok][-253:]))
        now = self.current()
        rows = [{**{k: x[k] for k in ("vid", "name", "lev", "rank", "ret")}, "weight": num(self.book.qty[i, b, j] * px[j] / max(now[i, b], 1))}
                for x in self.ranking(budget, lev=lev) for i in [self.index(x["vid"])] if self.book.qty[i, b, j] > 0]
        kinds = {"stock": "Aktie", "etf": "Aktien-ETF", "safe": "Sicherer Hafen", "raw": "Rohstoff", "more": "ETF"}
        return {"sym": sym, "name": self.names().get(sym, sym), "kind": kinds[str(m.kinds[j])], "text": ABOUT.get(sym, ("", ""))[1], "site": ABOUT.get(sym, ("", ""))[0] if m.kinds[j] == "stock" else "",
                "px": num(px[j]), "day": num(px[j] / prev - 1), "day_ts": at(int(self.traded()[j]), 12), "today": day_of(time.time()) == int(self.traded()[j]), "month": back(21), "year": back(252), "vol": num(r.std() * np.sqrt(252)) if len(r) > 20 else None,
                "high": num(np.nanmax(c[-252:])), "low": num(np.nanmin(c[-252:])), "holders": rows, "firm": self.firm(j),
                "idea": next((x for x in self.ideas(budget, lev)["ideas"] if x["sym"] == sym), None)}

    def matrix(self, lev=True, period="all", metric="ret"):
        """Beste Strategien je Startbudget im direkten Vergleich."""
        now, mask, names = self.current(), self.allowed(lev), self.names()
        S = np.stack([self.scores(b, period, metric, 0, now) for b in range(B)], 1)
        ranks = np.stack([self.places(S[:, b], mask) for b in range(B)], 1)
        pick = [i for i in np.argsort(ranks.mean(1)) if mask[i]][:25]
        return {"budgets": BUDGETS, "rows": [{"vid": self.vs[i].vid, "name": self.vs[i].title(names), "lev": self.vs[i].lev,
                                              "vals": [num(x) for x in S[i]], "ranks": ranks[i].tolist()} for i in pick],
                "winners": [{"budget": BUDGETS[b], "vid": self.vs[w].vid, "name": self.vs[w].title(names), "lev": self.vs[w].lev, "val": num(S[w, b])}
                            for b in range(B) for w in [int(np.argmin(ranks[:, b]))]]}

    def markets(self):
        m, px, names = self.m, self.prices(), self.names()
        prev = self.prev_close()
        holders = (self.book.qty > 0).any(1).sum(0)
        kinds = {"stock": "Aktie", "etf": "ETF", "safe": "Sicherer Hafen", "raw": "Rohstoff", "more": "ETF"}
        back = lambda n: m.dC[-1 - n] if len(m.dC) > n else m.dC[0]
        return [{"sym": s, "name": names.get(s, s), "kind": kinds[str(m.kinds[j])], "px": num(px[j]), "day": num(px[j] / prev[j] - 1),
                 "month": num(px[j] / back(21)[j] - 1), "year": num(px[j] / back(252)[j] - 1), "holders": int(holders[j]), "bots": len(self.vs),
                 "spark": [num(x) for x in m.dC[-60::2, j]]} for j, s in enumerate(m.syms)]

    # ------------------------------------------------------------ Steuerung
    def later(self, fn):
        self.jobs.append(fn)
        self.wake.set()

    def wipe(self):
        with self.store.tx():
            for t in ("state", "equity", "trades"):
                self.store.q(f"DELETE FROM {t}")
            self.store.q("DELETE FROM meta WHERE k IN ('cursor','start','live_since')")
            self.store.q("UPDATE splits SET applied=1")
        with self.lock:
            self.reset_memory()

    def rebuild(self):
        with self.work:
            self.wipe()
            self.say("signals", "Rechnet neu", 0)

    def pause(self, vid, budget, on):
        with soon(self.work), self.lock:
            i, b = self.index(vid), BUDGETS.index(budget)
            self.book.paused[i, b] = float(on)
            if on:
                self.book.pend[i, b] = np.nan
            else:
                self.book.fresh[i, b] = 1
            self.save(i)

    def reset(self, vid, budget):
        """Diesen einen Bot mit frischem Startgeld ab jetzt neu laufen lassen."""
        with soon(self.work), self.lock:
            i, b, bk = self.index(vid), BUDGETS.index(budget), self.book
            for k in ("fees", "paused", "wins", "sells", "count"):
                getattr(bk, k)[i, b] = 0
            bk.cash[i, b], bk.fresh[i, b], bk.start[i, b] = budget, 1, self.ts[-1]
            bk.qty[i, b], bk.avg[i, b], bk.pend[i, b] = 0, 0, np.nan
            E = self.eq[i].copy()
            E[b] = budget
            with self.store.tx():
                self.store.q("DELETE FROM trades WHERE vid=? AND b=?", (vid, b))
                self.store.many("INSERT OR REPLACE INTO equity VALUES(?,?,?)",
                                [(vid, int(t), E[:, k].astype(np.float32).tobytes()) for k, t in enumerate(self.ts)])
                self.save(i)
            self.load_equity()

    def save(self, i):
        self.store.q("INSERT OR REPLACE INTO state VALUES(?,?)", (self.vs[i].vid, pack(syms=np.array(self.m.syms), **self.book.part(i))))

    def add_variant(self, family, params, lev):
        if lev not in (1, 2, 3):
            raise ValueError("Hebel muss 1, 2 oder 3 sein")
        v = Variant(family, params, lev, True)
        if v.p.get("wert") and v.p["wert"] != "KORB" and v.p["wert"] not in self.info():
            raise ValueError("Diesen Wert gibt es nicht in der Werteliste")
        if any(x.vid == v.vid for x in self.variants()):
            raise ValueError("Diese Variante gibt es schon")
        self.store.q("INSERT INTO custom VALUES(?,?,?,?)", (v.vid, family, json.dumps(v.p), v.lev))
        self.say("replay", "Rechnet neue Variante zurück", 50)
        self.later(self.catch_up)
        return v.vid

    def catch_up(self):
        with self.work:
            if self.m is not None:
                self.step(time.time(), True)
                self.say("ok", "Aktuell", 100)

    def drop_variant(self, vid):
        if not self.store.q("SELECT 1 FROM custom WHERE vid=?", (vid,)):
            raise ValueError("Nur eigene Varianten lassen sich löschen")
        with soon(self.work), self.lock:
            with self.store.tx():
                for t in ("custom", "state", "equity", "trades"):
                    self.store.q(f"DELETE FROM {t} WHERE vid=?", (vid,))
            self.cfg = {**self.cfg, "alerts": [x for x in self.cfg["alerts"] if x[0] != vid]}
            self.store.set("settings", self.cfg)
            keep = [i for i, v in enumerate(self.vs) if v.vid != vid]
            self.book = Book.join([self.book.part(i) for i in keep])
            self.vs = [self.vs[i] for i in keep]
            self.load_equity()

    def configure(self, new):
        """Einstellungen prüfen und speichern; meldet, ob neu gerechnet werden muss."""
        c = dict(self.cfg)
        num_rules = {"months": (1, 23), "fee": (0, 50), "spread": (0, 20), "rate": (0, 30)}
        for k, v in new.items():
            if k in num_rules:
                lo, hi = num_rules[k]
                v = float(v)
                if not lo <= v <= hi:
                    raise ValueError(f"Wert außerhalb von {lo} bis {hi}")
                c[k] = int(v) if k == "months" else v
            elif k == "off":
                known = {s for s, *_ in UNIVERSE}
                c[k] = [s for s in v if s in known and s != BENCHMARK]
            elif k == "extra":
                ex = []
                for e in v:
                    sym = str(e["sym"]).strip().upper()
                    if not sym or len(sym) > 15 or not all(ch.isalnum() or ch in ".-" for ch in sym):
                        raise ValueError("Ungültiges Kürzel")
                    if sym in {s for s, *_ in UNIVERSE}:
                        raise ValueError(f"{sym} ist schon in der Liste")
                    since = next((x.get("since", LISTED) for x in self.cfg["extra"] if x["sym"] == sym), day_of(time.time()))
                    ex.append({"sym": sym, "since": since, "name": str(e.get("name") or sym)[:40], "kind": e["kind"] if e.get("kind") in ("stock", "etf", "safe", "raw", "more") else "stock"})
                c[k] = ex
        dirty = any(c[k] != self.cfg[k] for k in ("months", "fee", "spread", "rate", "off", "extra"))
        self.cfg = c
        self.store.set("settings", c)
        return dirty

    # ------------------------------------------------------------ Mitteilungen
    def alert(self, vid, budget, on):
        """Bot mit diesem Startbudget auswählen: seine Trades kommen dann aufs Handy."""
        i = self.index(vid)
        if budget not in BUDGETS:
            raise ValueError("Unbekanntes Budget")
        if on and self.vs[i].cat == "Vergleich":
            raise ValueError("Vergleichswerte handeln nicht")
        rest = [x for x in self.cfg["alerts"] if x != [vid, budget]]
        if on and len(rest) >= MAX_ALERTS:
            raise ValueError(f"Mehr als {MAX_ALERTS} Bots gehen nicht, sonst kommen zu viele Mitteilungen")
        self.cfg = {**self.cfg, "alerts": rest + [[vid, budget]] if on else rest}
        self.store.set("settings", self.cfg)

    def messages(self, trades, now, early=False):
        """Je ausgewähltem Bot eine Mitteilung über seine neuen Trades, mit Preis und Rendite."""
        names, equity, out = self.names(), self.current(), []
        for vid, budget in self.cfg["alerts"]:
            b = BUDGETS.index(budget)
            # War der Server lange aus, interessieren die nachgeholten Trades von vorgestern nicht mehr
            mine = sorted((t for t in trades if t[:2] == (vid, b) and t[2] > now - 86400), key=lambda t: t[2])
            if not mine:
                continue
            i, lines = self.index(vid), []
            for _, _, _, sym, side, qty, px, fee, pnl, reason in mine[:MAX_LINES]:
                price = f"{names.get(sym, sym)} {'zur Eröffnung, zuletzt' if early else 'zu'} {euro(px)}"
                if side == "B":
                    lines.append(f"Kauf {price}, für {'rund ' * early}{euro(qty * px)}")
                else:
                    cost = qty * px - fee - pnl  # Einstand samt Kaufgebühr
                    what = {"knockout": "Zwangsverkauf", "gone": "Ausgebucht"}.get(reason, "Verkauf")
                    lines.append(f"{what} {price}: {'rund ' * early}{percent(pnl / cost if cost > 0 else 0)} ({euro(pnl, True)})")
            if len(mine) > MAX_LINES:
                lines.append(f"und {len(mine) - MAX_LINES} weitere Trades")
            lines.append(f"Bot gesamt {percent(equity[i, b] / budget - 1)}")
            v = self.vs[i]
            out.append({"title": v.title(names) + (f" {v.lev}×" if v.lev > 1 else "") + f" · {budget:,} €".replace(",", "."),
                        "body": "\n".join(lines), "tag": f"{vid}-{budget}-{mine[-1][2]}", "vid": vid, "budget": budget})
        return out

    def announce(self, now, polled=False):
        """Trades der ausgewählten Bots melden, sobald sie passieren, statt erst nach dem Ende der Stundenkerze.

        Die Entscheidung steht schon fest, wenn die Kerze beginnt. Zur Eröffnung um 9 Uhr geht die Mitteilung
        sofort raus, mit dem letzten Kurs. Im Lauf des Tages, sobald Yahoo den Eröffnungskurs der Kerze liefert.
        """
        try:
            if self.m is None or not self.cfg["alerts"]:
                return
            with self.lock:
                start = next_bar(int(self.m.ts[-1]))
                if 0 <= now - start < 600 and local(start).hour == 9:
                    trades, early = self.upcoming(start), True
                elif polled:
                    trades, early = self.upcoming(None), False
                else:
                    return
                told = {tuple(x) for x in self.store.get("announced", [])}
                fresh = [t for t in trades if now - t[2] < 7200 and (t[0], t[1], t[3], t[4]) not in told]
                if not fresh:
                    return
                messages = self.messages(fresh, now, early)
                self.store.set("announced", sorted(told | {(t[0], t[1], t[3], t[4]) for t in fresh}))
            self.push.later(messages)
        except Exception:  # Eine Mitteilung darf den Handel nie aufhalten
            log.exception("Mitteilung fehlgeschlagen")

    def upcoming(self, start):
        """Was die wartenden Aufträge der ausgewählten Bots ergeben, gerechnet mit der Börse selbst auf einer Kopie.

        start: Beginn der Kerze, gerechnet mit den letzten Kursen. None nimmt die Eröffnungskurse der laufenden Kerze.
        """
        m, info, out = self.m, self.info(), []
        for vid in dict.fromkeys(v for v, _ in self.cfg["alerts"]):
            i = next((k for k, v in enumerate(self.vs) if v.vid == vid), None)
            if i is None:
                continue
            px, valid, ts = self.prices(), np.isfinite(self.book.pend[i]).any(0), start
            if start is None:
                bars = {j: r[0] for j in np.flatnonzero(valid | (self.book.qty[i] > 0).any(0)) if (
                    r := self.store.q("SELECT ts,o FROM bars_h WHERE sym=? AND ts>? ORDER BY ts LIMIT 1", (m.syms[j], int(m.ts[-1]))))}
                if not bars:
                    continue
                ts, now_open = min(t for t, _ in bars.values()), np.zeros(len(px), bool)
                for j, (t, o) in bars.items():
                    if t == ts:
                        px[j], now_open[j] = o, True
                valid &= now_open
            bar = SimpleNamespace(syms=m.syms, ts=[ts], O=px[None], valid=(valid & np.isfinite(px))[None], cap=m.cap)
            spread = [info[s][2] * self.cfg["spread"] if start is None else 0 for s in m.syms]
            ex = Exchange(bar, [self.vs[i]], self.sig, Book.join([self.book.part(i)]), spread, self.cfg["fee"], self.cfg["rate"] / 100, self.us(m.syms))
            ex._fill(0)
            out += ex.trades
        return out

    def notify(self, trades, now):
        """Nach dem Buchen nur noch melden, was nicht schon angekündigt war, zum Beispiel Zwangsverkäufe."""
        try:
            told = {tuple(x) for x in self.store.get("announced", [])}
            done = {(t[0], t[1], t[3], t[4]) for t in trades}
            row = {v.vid: i for i, v in enumerate(self.vs)}
            # Angekündigtes, das noch auf einen Kurs wartet, nicht ein zweites Mal melden
            wait = {x for x in told - done if x[0] in row and x[2] in self.m.col and np.isfinite(self.book.pend[row[x[0]], x[1], self.m.col[x[2]]])}
            if told != wait:
                self.store.set("announced", sorted(wait))
            self.push.later(self.messages([t for t in trades if (t[0], t[1], t[3], t[4]) not in told], now))
        except Exception:
            log.exception("Mitteilung fehlgeschlagen")


def german(text):
    return text.translate(str.maketrans(",.-", ".,−"))


def euro(x, sign=False):
    return german(f"{x:{'+' if sign else ''},.2f} €")


def percent(x):
    return german(f"{x * 100:+,.1f} %")


def num(x, digits=4):
    """JSON kennt kein NaN."""
    if x is None:
        return None
    x = float(x)
    return round(x, digits) if np.isfinite(x) else None
