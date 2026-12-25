"""Gemeinsames Gerüst: baut aus dem Snapshot eine eigene Datenbank und lässt den unveränderten Repo-Code darauf laufen."""
import gzip, json, sys, urllib.parse
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from simbroker import engine, market, strategies
from simbroker.engine import Book, Exchange, replay
from simbroker.market import Feed, Market, Unusable, at, day_of, parse_chart, parse_reports
from simbroker.store import Store
from simbroker.strategies import Signal, Variant, compute, defaults
from simbroker.universe import REGION, UNIVERSE

DATA = HERE / "data"
RAW, DB = DATA / "raw", DATA / "fixed.db"  # snapshot.db stammt vom Code vor den Fixes
NOW = json.loads((DATA / "SNAPSHOT.json").read_text())["ts"]
INFO = {s: (n, k, sp) for s, n, k, sp in UNIVERSE}
BUD = [2000.0, 10000.0, 50000.0]


def raw(sym, kind):
    f = RAW / f"{urllib.parse.quote(sym)}.{kind}.json.gz"
    return json.loads(gzip.decompress(f.read_bytes())) if f.exists() else {"error": "nicht geladen"}


class Snapshot:
    """Ersetzt market.Yahoo: liest nur Dateien, geht nie ins Netz."""
    def chart(self, sym, interval, days):
        d = raw(sym, interval)
        if "error" in d:
            raise Unusable(f"{sym}: {d['error']}")
        return parse_chart(d)

    def reports(self, sym):
        d = raw(sym, "rep")
        if "error" in d:
            raise Unusable(f"{sym}: {d['error']}")
        return parse_reports(d)


def build(path=DB, syms=None, info=None):
    """Datenbank über den echten Feed-Code füllen."""
    path = Path(path)
    path.unlink(missing_ok=True)
    s = Store(str(path))
    f = Feed(s, Snapshot())
    info = info or INFO
    f.refresh(list(info), daily=True)
    f.refresh_reports([x for x in info if info[x][1] == "stock"], NOW)
    return s, f


def load(info=None, path=DB):
    if not Path(path).exists():
        build(path)
    return Market.load(Store(str(path)), info or INFO, NOW)


def start_ts(m, months):
    """Wie Service.step (service.py:317)."""
    return int(max(NOW - months * 30.4 * 86400, m.ts[0]))


def spread(m, info=None):
    return [(info or INFO)[s][2] for s in m.syms]


def fake(vid, lev=1, tf="d"):
    return SimpleNamespace(vid=vid, lev=lev, tf=tf)


def run(m, vs, sig, months=23, sp=None, fee=1.0, budgets=BUD, start=None, end=None, us=True):
    """Rückrechnung mit unverändertem Exchange/replay. Liefert Verläufe [Zeit, Bot, Budget], Trades, Book."""
    b = Book(len(vs), len(budgets), len(m.syms), budgets)
    ex = Exchange(m, vs, sig, b, spread(m) if sp is None else sp, fee, 0.06, [REGION.get(s) == "USA" for s in m.syms] if us else None)
    i0 = int(np.searchsorted(m.ts, start or start_ts(m, months)))
    ts, eq, _ = replay(m, ex, i0, int(m.bar_day[i0]) - 1)
    return SimpleNamespace(ts=np.array(ts), eq=np.array(eq), trades=ex.trades, book=b, vs=vs, budgets=budgets)


def daily(r):
    d = np.array([day_of(int(t)) for t in r.ts])
    return r.eq[np.flatnonzero(np.append(d[1:] != d[:-1], True))]


def stats(r, i, b=0):
    """Rendite, größter Rückgang (Stundenschlüsse), Sharpe aus Tagesrenditen ohne risikofreien Zins (wie risk.py)."""
    e = np.append(r.budgets[b], r.eq[:, i, b])
    d = np.append(r.budgets[b], daily(r)[:, i, b])
    q = np.diff(d) / d[:-1]
    return e[-1] / e[0] - 1, (e / np.maximum.accumulate(e) - 1).min(), q.mean() / q.std() * np.sqrt(252) if q.std() else 0


def line(name, s):
    return f"{name:44s} {s[0]*100:+8.1f} % {s[1]*100:8.1f} % {s[2]:6.2f}"


ZAHLEN = "zahlen-1-1-0-1-10"
LEARN = [v for v in defaults() if v.family == "learner" and v.lev == 1]
KEY = [v for v in defaults() if v.vid == ZAHLEN] + LEARN
