"""Virtuelle Börse. Rückrechnung und Live-Betrieb laufen durch denselben Code.

Ein Signal entsteht zum Schluss einer Kerze und wird erst zur Eröffnung der nächsten
gehandelt. Jeder Bot (Variante x Startbudget) hat eigenes Geld und eigene Positionen.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np

from .market import GONE, day_of

MIN_ORDER = 25.0  # Euro; kleinere Aufträge frisst die Gebühr
EARLY = 3.0       # Schätzung: So viel weiter ist die Spanne bei US-Aktien, solange in New York nicht gehandelt wird
NY = ZoneInfo("America/New_York")
BAND = 0.2        # Umschichten erst ab 20 % Abweichung vom Ziel


class Book:
    """Zustand mehrerer Varianten: Felder [Variante, Budget] und [Variante, Budget, Wert]."""

    F2 = ("cash", "fees", "paused", "fresh", "wins", "sells", "count", "start")
    F3 = ("qty", "avg", "pend")

    def __init__(self, V, B, N, budgets):
        for k in self.F2:
            setattr(self, k, np.zeros((V, B)))
        self.cash[:] = budgets
        self.fresh[:] = 1
        self.qty, self.avg = np.zeros((V, B, N)), np.zeros((V, B, N))
        self.pend = np.full((V, B, N), np.nan)

    @classmethod
    def join(cls, parts):
        o = cls.__new__(cls)
        for k in cls.F2 + cls.F3:
            setattr(o, k, np.stack([p[k] for p in parts]))
        return o

    def part(self, v):
        return {k: getattr(self, k)[v].copy() for k in self.F2 + self.F3}


def plan(target, qty, px, eq, lev):
    """Differenz zum Ziel in Euro und welche Aufträge daraus wirklich entstehen."""
    goal = target * lev * eq[..., None]
    cur = qty * px
    d = np.nan_to_num(goal - cur)
    band = np.where(qty > 0, np.maximum(MIN_ORDER, BAND * np.nan_to_num(goal)), MIN_ORDER)
    out = (target == 0) & (qty > 0)
    act = np.isfinite(target) & np.isfinite(px)
    return d, act & (out | (d < -band)), act & (target > 0) & (d > band)


def us_closed(ts):
    d = datetime.fromtimestamp(ts, NY)
    return (d.hour, d.minute) < (9, 30)


class Exchange:
    def __init__(self, m, variants, signals, book, spread, fee=1.0, rate=0.06, us=None):
        """us: je Wert, ob er eine US-Aktie ist."""
        self.m, self.vs, self.b = m, variants, book
        self.sp, self.fee, self.rate = np.asarray(spread) / 1e4, fee, rate
        self.wide = np.where(us, EARLY, 1.0) if us is not None else None
        self.lev = np.array([v.lev for v in variants], float)[:, None]
        self.hourly = np.array([v.tf == "h" for v in variants])
        self.sig = [signals[v.vid] for v in variants]
        self.trades = []
        self.levered = bool((self.lev > 1).any())

    def _log(self, mask, ts, side, q, px, pnl, reason):
        for v, b, n in zip(*(x.tolist() for x in np.nonzero(mask))):
            self.trades.append((self.vs[v].vid, b, ts, self.m.syms[n], side, float(q[v, b, n]), float(px[n]), self.fee,
                                None if pnl is None else float(pnl[v, b, n]), reason))

    def half(self, ts):
        """Halbe Spanne je Wert zu dieser Uhrzeit."""
        return self.sp * self.wide if self.wide is not None and us_closed(ts) else self.sp

    def _sell(self, mask, q, fill, ts, reason):
        b = self.b
        q = np.where(mask, np.minimum(q, b.qty), 0)
        pnl = np.where(mask, (fill - b.avg) * q - self.fee, 0)
        n = mask.sum(-1)
        b.cash += np.nansum(q * np.nan_to_num(fill), -1) - self.fee * n
        b.qty -= q
        b.qty[b.qty < 1e-9] = 0
        b.avg[b.qty == 0] = 0
        b.fees += self.fee * n
        b.count += n
        b.sells += n
        b.wins += (mask & (pnl > 0)).sum(-1)
        self._log(mask, ts, "S", q, fill, pnl, reason)

    def _fill(self, i):
        b, m = self.b, self.m
        want = np.isfinite(b.pend) & m.valid[i]
        if not want.any():
            return
        px, ts = m.O[i], int(m.ts[i])
        half = self.half(ts)
        eq = np.maximum(b.cash + np.nansum(b.qty * px, -1), 0)
        d, sell, buy = plan(np.where(want, b.pend, np.nan), b.qty, px, eq, self.lev[..., None])
        if sell.any():
            q = np.where(b.pend == 0, b.qty, -d / px)
            self._sell(sell, np.nan_to_num(q), px * (1 - half), ts, "signal")
        waiting = (np.isfinite(b.pend) & ~want & (b.qty > 0)).any(-1)
        if buy.any():
            cost = np.where(buy, np.minimum(d, m.cap(day_of(ts))), 0)
            free = b.cash + (self.lev - 1) * eq - self.fee * buy.sum(-1)
            total = cost.sum(-1)
            scale = np.clip(np.divide(free, total, out=np.zeros_like(free), where=total > 0), 0, 1)
            cost = cost * scale[..., None]
            ok = buy & (cost >= MIN_ORDER)
            fill = px * (1 + half)
            q = np.where(ok, cost / fill, 0)
            q = np.nan_to_num(q)
            new = b.qty + q
            b.avg = np.where(ok, np.divide(b.avg * b.qty + np.nan_to_num(fill) * q + self.fee, new, out=np.zeros_like(new), where=new > 0), b.avg)
            b.qty = new
            n = ok.sum(-1)
            b.cash -= np.where(ok, cost, 0).sum(-1) + self.fee * n
            b.fees += self.fee * n
            b.count += n
            self._log(ok, ts, "B", q, fill, None, "signal")
            # Käufe ohne Deckung warten, solange noch ein Verkauf aussteht
            want &= ~(buy & ~ok & waiting[..., None])
        b.pend[want] = np.nan

    def new_day(self, day, gap):
        """Dividenden gutschreiben, Kreditzinsen für Hebel abbuchen."""
        for col, amt in self.m.divs.get(int(day), ()):
            self.b.cash += self.b.qty[..., col] * amt
        if self.levered:
            self.b.cash -= np.maximum(-self.b.cash, 0) * self.rate * gap / 365

    def clear_gone(self, i):
        """Von der Börse verschwundene Werte zum letzten Kurs ausbuchen, statt sie für immer mitzuschleppen."""
        b, m = self.b, self.m
        gone = m.bar_day[i] - m.seen[i - 1] > GONE
        held = gone & (b.qty > 0)
        if held.any():
            self._sell(held, b.qty, m.C[i - 1] * (1 - self.sp), int(m.ts[i]), "gone")
        b.pend[..., gone] = np.nan

    def bar(self, i):
        b, m = self.b, self.m
        self._fill(i)
        val = np.nansum(b.qty * m.C[i], -1)
        eq = b.cash + val
        if self.levered:
            dead = (self.lev > 1) & (val > 0) & (eq < 0.1 * val)
            if dead.any():  # Knock-out
                self._sell(dead[..., None] & (b.qty > 0), b.qty, m.C[i] * (1 - self.half(int(m.ts[i]))), int(m.ts[i]), "knockout")
                b.cash = np.where(dead, np.maximum(b.cash, 0), b.cash)
                b.pend[dead] = np.nan
                eq = b.cash + np.nansum(b.qty * m.C[i], -1)
        self._decide(i, True, eq)
        return eq

    def day_close(self, k, i):
        """k: Zeile der Tagesmatrix, i: letzte Kerze des Tages."""
        self._decide(k, False, self.b.cash + np.nansum(self.b.qty * self.m.C[i], -1))

    def wake(self, k, eq):
        """Neu gestartete Tages-Bots steigen sofort mit dem Stand des Vortags ein."""
        if (self.b.fresh[~self.hourly] > 0).any():
            self._decide(k, False, eq, only_fresh=True)

    def _decide(self, t, hourly, eq, only_fresh=False):
        b = self.b
        for v in np.flatnonzero(self.hourly == hourly):
            s = self.sig[v]
            go = ((s.dec[t] and not only_fresh) | (b.fresh[v] > 0)) & (b.paused[v] == 0) & (eq[v] > MIN_ORDER)
            if go.any():
                b.pend[v][go] = s.W[t]
                b.fresh[v][go] = 0


def replay(m, ex, first, last_day, progress=lambda i, n: None):
    """Kerzen ab Index first abarbeiten. last_day: letzter schon abgeschlossener Tag.

    Liefert (Zeitstempel, Kapital je Kerze, neuer letzter Tag).
    """
    end = len(m.ts)
    row = {int(d): k for k, d in enumerate(m.days)}
    ts, eqs = [], []

    def close_until(i, limit):
        nonlocal last_day
        d = int(m.bar_day[i])
        if last_day < d <= limit and d in row:
            ex.day_close(row[d], i)
            last_day = d

    for i in range(first, end):
        d = int(m.bar_day[i])
        if i and int(m.bar_day[i - 1]) != d:
            close_until(i - 1, d - 1)
            ex.new_day(d, d - int(m.bar_day[i - 1]))
            ex.clear_gone(i)
        ts.append(int(m.ts[i]))
        eqs.append(ex.bar(i))
        k = int(np.searchsorted(m.days, d)) - 1
        if k >= 0:
            ex.wake(k, eqs[-1])
        if i % 50 == 0:
            progress(i - first, end - first)
    if end:
        close_until(end - 1, int(m.days[-1]) if len(m.days) else 0)
    return ts, eqs, last_day
