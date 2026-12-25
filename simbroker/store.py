"""SQLite-Ablage. Kurse, Bot-Zustände, Verläufe und Trades in einer Datei."""
import io
import json
import sqlite3
import threading

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS bars_h(sym TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL,
  PRIMARY KEY(sym, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS bars_d(sym TEXT, day INTEGER, h REAL, l REAL, c REAL, raw INTEGER DEFAULT 0, vol REAL,
  PRIMARY KEY(sym, day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS bars_m(sym TEXT, day INTEGER, blob BLOB, PRIMARY KEY(sym, day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS divs(sym TEXT, day INTEGER, amt REAL, PRIMARY KEY(sym, day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS splits(sym TEXT, day INTEGER, ratio REAL, applied INTEGER,
  PRIMARY KEY(sym, day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS reports(sym TEXT, day INTEGER, pb REAL, bps REAL, roe REAL, gpa REAL, debt REAL, PRIMARY KEY(sym, day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS custom(vid TEXT PRIMARY KEY, family TEXT, params TEXT, lev INTEGER);
CREATE TABLE IF NOT EXISTS state(vid TEXT PRIMARY KEY, blob BLOB);
CREATE TABLE IF NOT EXISTS equity(vid TEXT, ts INTEGER, blob BLOB, PRIMARY KEY(vid, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, vid TEXT, b INTEGER, ts INTEGER, sym TEXT,
  side TEXT, qty REAL, px REAL, fee REAL, pnl REAL, reason TEXT);
CREATE TABLE IF NOT EXISTS logos(sym TEXT PRIMARY KEY, ts INTEGER, kind TEXT, blob BLOB);
CREATE INDEX IF NOT EXISTS trades_bot ON trades(vid, b, ts);
"""


class Store:
    """Eine Verbindung mit Sperre: Engine und Webanfragen teilen sie sich."""

    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        if "raw" not in {r[1] for r in self.q("PRAGMA table_info(bars_d)")}:  # bis 12/2026 standen hier um Dividenden bereinigte Kurse
            self.q("ALTER TABLE bars_d ADD COLUMN raw INTEGER DEFAULT 0")
            self.q("ALTER TABLE bars_d ADD COLUMN vol REAL")
            self.q("DELETE FROM meta WHERE k='dailies'")  # Tageshistorie neu holen

    def q(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def many(self, sql, rows):
        with self.lock:
            self.db.executemany(sql, rows)

    def tx(self):
        return _Tx(self)

    def get(self, key, default=None):
        r = self.q("SELECT v FROM meta WHERE k=?", (key,))
        return json.loads(r[0][0]) if r else default

    def set(self, key, value):
        self.q("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, json.dumps(value)))


class _Tx:
    """Alles oder nichts, auch bei Stromausfall mitten im Schritt."""

    def __init__(self, store):
        self.s = store

    def __enter__(self):
        self.s.lock.acquire()
        try:
            self.s.db.execute("BEGIN IMMEDIATE")
        except BaseException:
            self.s.lock.release()
            raise

    def __exit__(self, typ, *_):
        try:
            self.s.db.execute("ROLLBACK" if typ else "COMMIT")
        finally:
            self.s.lock.release()


def pack(**arrays):
    f = io.BytesIO()
    np.savez(f, **arrays)
    return f.getvalue()


def unpack(blob):
    with np.load(io.BytesIO(blob), allow_pickle=False) as z:
        return {k: z[k] for k in z.files}
