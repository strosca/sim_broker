"""Kein Signal darf Kurse aus der Zukunft kennen."""
import unittest
import zlib
from unittest import mock

import numpy as np

from simbroker import ideas
from simbroker.market import Market, at
from simbroker.strategies import compute, defaults, every
from simbroker.universe import UNIVERSE


def world(ndays=560, hdays=250, cut=0):
    """Zufallskurse; cut entfernt die letzten Tage und muss alles davor unverändert lassen."""
    syms = [u[0] for u in UNIVERSE]
    N = len(syms)
    days = [d for d in range(738500, 738500 + 3000) if (d - 1) % 7 < 5][:ndays]
    rng = np.random.default_rng(zlib.crc32(b"welt"))
    c = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.005, (ndays * 9, N)), 0))
    c[:200 * 9, 3] = np.nan  # ein später Börsengang
    o = np.vstack([c[:1], c[:-1]])
    h, l = np.fmax(o, c) * 1.001, np.fmin(o, c) * 0.999
    ts = np.array([at(d, k) for d in days for k in range(9, 18)])
    n = ndays - cut
    a = (ndays - hdays) * 9
    s = slice(a, n * 9)
    day = lambda x, f: f(x[:n * 9].reshape(n, 9, N), 1)
    return Market(syms, [u[2] for u in UNIVERSE], ts[s], o[s], h[s], l[s], c[s], days[:n],
                  day(h, np.max), day(l, np.min), c[:n * 9].reshape(n, 9, N)[:, -1])


class Causality(unittest.TestCase):
    def test_future_does_not_change_the_past(self):
        vs = defaults()
        full, short = world(), world(cut=37)
        a, b = compute(full, vs), compute(short, vs)
        for v in vs:
            with self.subTest(v.vid):
                n = len(b[v.vid].W)
                np.testing.assert_allclose(a[v.vid].W[:n], b[v.vid].W, atol=1e-9)
                np.testing.assert_array_equal(a[v.vid].dec[:n], b[v.vid].dec)

    def test_weights_are_sane(self):
        m = world()
        for vid, s in compute(m, defaults()).items():
            with self.subTest(vid):
                self.assertTrue(np.isfinite(s.W).all())
                self.assertGreaterEqual(s.W.min(), -1e-12)
                self.assertLessEqual(s.W.sum(1).max(), 1 + 1e-9)
                self.assertEqual(len(s.note), len(m.syms))
                self.assertTrue(((s.power >= 0) & (s.power <= 100)).all())

    def test_ids_are_unique(self):
        ids = [v.vid for v in defaults()]
        self.assertEqual(len(ids), len(set(ids)))


def extended(m, j, px, daily):
    """Dieselbe Welt, eine Kerze weiter: Wert j schließt bei px, alle anderen bleiben stehen."""
    c = m.C[-1:].copy()
    c[0, j] = px
    add = lambda a, x: np.vstack([a, x])
    day, ts = int(m.days[-1]) + 1, int(m.ts[-1])
    while (day - 1) % 7 > 4:
        day += 1
    d = (np.append(m.days, day), add(m.dH, c), add(m.dL, c), add(m.dC, c)) if daily else (m.days, m.dH, m.dL, m.dC)
    return Market(m.syms, m.kinds, np.append(m.ts, at(day, 9) if daily else ts + 3600), add(m.O, m.C[-1:]), add(m.H, c), add(m.L, c), add(m.C, c), *d)


class PoolTest(unittest.TestCase):
    def test_only_broad_bots_buy_the_additional_values(self):
        m = world()
        extra = np.isin(m.kinds, ["more", "raw"])
        self.assertTrue(extra.any())
        bought = set()
        for v in defaults():
            if v.lev > 1 or v.cat == "Meta" or v.family in ("hold", "season"):
                continue
            used, pool = compute(m, [v])[v.vid].W.max(0) > 0, v.p.get("pool")
            if pool in ("breit", "rohstoffe"):
                self.assertFalse(used[m.kinds == "stock"].any(), v.vid)
                bought.add(pool)
            else:
                self.assertFalse(used[extra].any(), v.vid)
            if pool == "rohstoffe":
                self.assertFalse(used[np.isin(m.kinds, ["etf", "more"])].any(), v.vid)
        self.assertEqual(bought, {"breit", "rohstoffe"})


class ExitTest(unittest.TestCase):
    def test_named_price_is_where_the_bot_really_sells(self):
        m, seen = world(), set()
        vs = [v for v in defaults() if v.lev == 1 and v.family in ("breakout", "hbreak", "trend", "hema", "bollinger", "rsi", "hrsi", "high52")]
        sig = compute(m, vs)
        always = lambda m, n: np.ones(len(m.days), bool) if n else every(m, n)
        for v in vs:
            for j in np.flatnonzero(sig[v.vid].W[-1] > 0)[:2]:
                e = ideas.exit_rule(v, ideas.column(m, j))
                if e["px"] is None:
                    continue
                with self.subTest(v.vid, sym=m.syms[j]), mock.patch("simbroker.strategies.every", always):
                    held = [compute(extended(m, j, e["px"] * k, v.tf == "d"), [v])[v.vid].W[-1, j] > 0 for k in (0.999, 1.001)]
                    if v.family == "high52":  # darüber kann er noch wegen besserer Werte aussteigen
                        self.assertFalse(held[0])
                    else:
                        self.assertEqual(held, [False, True] if e["kind"] == "stop" else [True, False])
                    seen.add(v.family)
        self.assertGreaterEqual(len(seen), 6, seen)

    def test_every_strategy_says_when_it_sells(self):
        m = world()
        for v in defaults():
            e = ideas.exit_rule(v, ideas.column(m, 5))
            self.assertTrue(e["text"], v.vid)


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.m = world()
        self.days = self.m.days[-240:]
        rng = np.random.default_rng(3)
        self.E = np.cumsum(rng.normal(0, 1, (14, 240)), 1) + 1000
        self.H = rng.random((14, 240, len(self.m.syms))) < 0.3

    def run_(self, m, E, H):
        return ideas.record(m, self.days, E, H, ["a", "b", "c", "d"] * 3 + ["a", "b"], [False] * 14, m.col["EUNL.DE"])

    def test_last_weeks_without_outcome_do_not_count(self):
        a = self.run_(self.m, self.E, self.H)
        E, H = self.E.copy(), self.H.copy()
        E[:, -ideas.AHEAD:] = 0  # was die Bots zuletzt taten, kann noch kein Ergebnis haben
        H[:, -ideas.AHEAD:] = True
        self.assertEqual(a, self.run_(self.m, E, H))
        self.assertGreaterEqual(a["some"]["weeks"], 8)

    def test_result_is_measured_from_the_next_day(self):
        m = self.m
        H = np.zeros_like(self.H)
        H[:, :, 5] = True
        r = self.run_(m, self.E, H)["broad"]
        row = np.searchsorted(m.days, self.days)
        want = [m.dC[row[t] + 1 + ideas.AHEAD, 5] / m.dC[row[t] + 1, 5] - 1 for t in range(42, 240, 5) if row[t] + 1 + ideas.AHEAD < len(m.dC)]
        self.assertAlmostEqual(r["mean"], np.mean(want))
        self.assertEqual(r["weeks"], len(want))

    def test_holdings_follow_the_trades(self):
        d = self.days
        H = ideas.holdings(self.m, [(d[2], 0, 3.0), (d[5], 0, -1.0), (d[7], 0, -2.0)], d)
        np.testing.assert_array_equal(np.flatnonzero(H[:, 0]), [2, 3, 4, 5, 6])


if __name__ == "__main__":
    unittest.main()
