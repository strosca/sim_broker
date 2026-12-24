"""Künstliche Kurse, nur für Tests und zum Ausprobieren der Oberfläche ohne Netz."""
import time
import zlib
from datetime import date

import numpy as np

from simbroker.market import at, bar_done, day_of, local


class FakeYahoo:
    def __init__(self, now=None):
        self.clock = now or time.time
        self.split = {}
        self.cache = {}

    def path(self, sym):
        key = (sym, day_of(self.clock()))
        if key not in self.cache:
            self.cache[key] = self.build(*key)
        return self.cache[key]

    def build(self, sym, today):
        days = [d for d in range(today - 5 * 365, today + 1) if (d - 1) % 7 < 5]
        rng = np.random.default_rng(zlib.crc32(sym.encode()))
        drift, sig = rng.uniform(-0.05, 0.35) / 2270, rng.uniform(0.12, 0.45) / np.sqrt(2270)
        days0 = 737000 - (737000 - 1) % 7  # fester Anker, damit frühere Kurse beim Weiterlaufen gleich bleiben
        n = sum(1 for d in range(days0, today + 1) if (d - 1) % 7 < 5) * 9
        r = np.random.default_rng(zlib.crc32(sym.encode()) + 1).normal(drift, sig, n)
        c = rng.uniform(20, 400) * np.exp(np.cumsum(r))
        c = c[-len(days) * 9:]
        o = np.concatenate([[c[0]], c[:-1]])
        ts = [at(d, h) for d in days for h in range(9, 18)]
        return ts, o, np.maximum(o, c) * 1.002, np.minimum(o, c) * 0.998, c, days

    def chart(self, sym, interval, days):
        now = self.clock()
        ts, o, h, l, c, dd = self.path(sym)
        f = np.ones(len(ts))
        splits = []
        if sym in self.split:
            day, ratio = self.split[sym]
            f = 1 / ratio + 0 * f
            splits = [(day, ratio)]
        if interval == "1h":
            bars = [(ts[i], o[i] * f[i], h[i] * f[i], l[i] * f[i], c[i] * f[i], 1.0) for i in range(len(ts)) if now - days * 86400 <= ts[i] <= now]
        elif interval == "5m":  # gerade Linie durch jede Stunde
            bars = []
            for i in range(np.searchsorted(ts, now - days * 86400), len(ts)):
                parts = 7 if i % 9 == 8 else 12
                for k in range(parts):
                    if ts[i] + 300 * k <= now:
                        p = (o[i] + (c[i] - o[i]) * (k + 1) / parts) * f[i]
                        bars.append((ts[i] + 300 * k, p, p, p, p, 1.0))
        else:
            k = lambda a: a.reshape(-1, 9)
            O, H, L, C = k(o * f)[:, 0], k(h * f).max(1), k(l * f).min(1), k(c * f)[:, -1]
            bars = [(at(d, 9), O[i], H[i], L[i], C[i], 1.0) for i, d in enumerate(dd)]
        return bars, [], splits, (bars[-1][4], int(now)), "EUR", sym

    def reports(self, sym):
        """Vier Jahresabschlüsse mit festen Zufallszahlen, jede fünfte Firma ist eine Bank ohne Bruttogewinn."""
        rng = np.random.default_rng(zlib.crc32(sym.encode()) + 2)
        this = local(self.clock()).year
        return [(date(y, 12, 31).toordinal(), rng.uniform(0.5, 12), None, rng.uniform(-0.1, 0.4), None if zlib.crc32(sym.encode()) % 5 == 0 else rng.uniform(0.1, 0.6), rng.uniform(0, 0.6)) for y in range(this - 4, this)]
