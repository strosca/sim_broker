"""Kein Signal darf Kurse aus der Zukunft kennen."""
import unittest
import zlib

import numpy as np

from simbroker.market import Market, at
from simbroker.strategies import compute, defaults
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


if __name__ == "__main__":
    unittest.main()
