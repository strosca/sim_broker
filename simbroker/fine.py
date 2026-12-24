"""Verläufe in 5-Minuten-Schritten. Sie sind nur für die Graphen da, gehandelt wird weiter auf Stundenkerzen.

Zwischen zwei Stundenschlüssen ändert sich am Bestand eines Bots nichts. Sein Kapital folgt dort also
allein den Kursen der gehaltenen Werte: Kapital zum Stundenschluss + Bestand x Abstand zum Stundenschluss.
"""
import numpy as np

from .market import HOUR, SLOTS, STEP, at

SPAN = 32 * 86400  # so lange Zeiträume werden fein gezeigt, für längere reichen Stunden


class Grid:
    """Feines Zeitraster ab dem Schluss der Kerze first, dazu je Wert der Abstand zum jeweiligen Stundenschluss."""

    def __init__(self, store, m, first, last):
        self.rows = rows = np.arange(first + 1, last + 1)
        lo, live = int(m.bar_day[first]), last == len(m.ts) - 1
        blobs = store.q("SELECT sym, day, blob FROM bars_m WHERE day>=?" + ("" if live else " AND day<=?"), (lo,) if live else (lo, int(m.bar_day[last])))
        data = {}
        for sym, day, b in blobs:
            if sym in m.col:
                data.setdefault(day, []).append((m.col[sym], np.frombuffer(b, np.float32)))
        days = np.unique(np.concatenate([m.bar_day[rows], [d for d in data if live and d >= m.bar_day[last]]])).astype(int)
        open_at = {d: at(d, 9) for d in days}
        P = np.full((len(days), SLOTS, len(m.syms)), np.nan)
        for n, d in enumerate(days):
            for j, a in data.get(d, ()):
                P[n, :, j] = a
        ts = np.concatenate([open_at[d] + STEP * np.arange(SLOTS) for d in days]) if len(days) else np.zeros(0, np.int64)
        P = P.reshape(-1, len(m.syms))
        # Zu jeder Rasterzeit die Stundenkerze, in der sie liegt; -1 heißt: Kerze noch nicht fertig
        k = np.searchsorted(m.ts, ts, "right") - 1
        inside = (k > first) & (k <= last) & (ts < m.ts[np.maximum(k, 0)] + HOUR)
        tail = live & (ts >= m.ts[last] + HOUR) & np.isfinite(P).any(1)
        use = inside | tail
        self.ts, P, k = ts[use].astype(np.int64), P[use], np.where(tail, last, k)[use]
        tail = tail[use]
        self.row, self.tail = k, tail
        n = len(k)
        if not n:
            self.gap, self.share = np.zeros((0, len(m.syms))), np.zeros(0)
            return
        group = np.where(tail, last + 1, k)
        start = np.flatnonzero(np.append(True, group[1:] != group[:-1]))
        size = np.diff(np.append(start, n))
        pos = np.arange(n) - np.repeat(start, size)
        share = (pos + 1) / np.repeat(size, size)
        with np.errstate(all="ignore"):
            gap = P / m.C[k] - 1
            base = np.where(tail[start][:, None], 0, m.O[k[start]] / m.C[k[start]] - 1)
        gap[~(np.abs(gap) < 0.25)] = np.nan  # Ausreißer der Quelle
        base = np.nan_to_num(base)
        empty = np.repeat(~np.logical_or.reduceat(np.isfinite(gap), start, axis=0), size, axis=0)
        first_row = gap[start]
        gap[start] = np.where(np.isfinite(first_row), first_row, base)
        idx = np.where(np.isnan(gap), 0, np.arange(n)[:, None])
        np.maximum.accumulate(idx, axis=0, out=idx)
        gap = np.take_along_axis(gap, idx, axis=0)
        # Ohne feine Kurse gerade von der Eröffnung zum Schluss der Stunde
        gap = np.where(empty, np.repeat(base, size, axis=0) * (1 - share)[:, None], gap)
        end = start + size - 1
        gap[end[~tail[end]]] = 0
        self.gap = np.nan_to_num(gap)
        self.share = share  # wie viel der Kerze schon vorbei ist, 1 ist ihr Schluss

    def equity(self, m, eq, qty, trades):
        """Feiner Verlauf eines Bots. eq: Kapital je Kerze von m, qty: heutiger Bestand, trades: [(ts, Spalte, Stück mit Vorzeichen)]."""
        held = np.repeat(qty[None], len(m.ts) - self.rows[0], 0) if len(self.rows) else qty[None].copy()
        r0 = int(self.rows[0]) if len(self.rows) else len(m.ts) - 1
        for t, j, q in trades:  # vor dem Trade war der Bestand ein anderer
            held[:max(0, int(np.searchsorted(m.ts, t)) - r0), j] -= q
        cols = np.flatnonzero((np.abs(held) > 1e-9).any(0))
        k = self.row
        return eq[k] + (held[k - r0][:, cols] * m.C[k][:, cols] * self.gap[:, cols]).sum(1)
