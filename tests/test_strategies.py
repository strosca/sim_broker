"""Kein Signal darf Kurse aus der Zukunft kennen."""
import unittest
import zlib
from datetime import date
from unittest import mock

import numpy as np

from simbroker import ideas, labs
from simbroker.market import REPORT_LAG, Market, at, daily_prices, parse_reports
from simbroker.members import LISTED, SPANS, windows
from simbroker.strategies import Variant, compute, defaults, every, figures, marks
from simbroker.universe import UNIVERSE


def yearly(sym, first, last):
    """Zufällige Jahresabschlüsse, jede fünfte Firma ohne Bruttogewinn."""
    rng = np.random.default_rng(zlib.crc32(sym.encode()))
    return [r for d in range(first - 300, last, 365) for r in [(d, rng.uniform(0.5, 9) if d >= first else None, rng.uniform(5, 90), rng.uniform(-0.1, 0.4),
                                                               None if zlib.crc32(sym.encode()) % 5 == 0 else rng.uniform(0.1, 0.6), rng.uniform(0, 0.6))]]


def world(ndays=560, hdays=250, cut=0, member=None):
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
                  day(h, np.max), day(l, np.min), c[:n * 9].reshape(n, 9, N)[:, -1],
                  reports={j: yearly(u[0], days[0], days[n - 1]) for j, u in enumerate(UNIVERSE) if u[2] == "stock"}, member=member)


class Causality(unittest.TestCase):
    def test_future_does_not_change_the_past(self):
        vs = defaults() + [Variant("residual", {"fenster": 252, "top": 10})]  # die Vorgabe braucht drei Jahre Kurse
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
            if v.lev > 1 or v.cat == "Meta" or v.family in ("hold", "season", "faber", "volmarkt"):
                continue
            used, pool = compute(m, [v])[v.vid].W.max(0) > 0, "breit" if v.family == "tsmom" else v.p.get("pool")
            if pool in ("breit", "rohstoffe"):
                self.assertFalse(used[m.kinds == "stock"].any(), v.vid)
                bought.add(pool)
            else:
                self.assertFalse(used[extra].any(), v.vid)
            if pool == "rohstoffe":
                self.assertFalse(used[np.isin(m.kinds, ["etf", "more"])].any(), v.vid)
        self.assertEqual(bought, {"breit", "rohstoffe"})


class MemberTest(unittest.TestCase):
    def test_a_value_is_bought_only_while_it_is_a_member(self):
        syms = [u[0] for u in UNIVERSE if u[2] == "stock"]
        d = world().days
        a, z = int(d[330]), int(d[480])
        member = {s: [(a, z)] if i % 2 else [(z, 10 ** 7)] for i, s in enumerate(syms)}
        m = world(member=member)
        vs = [v for v in defaults() if v.lev == 1 and v.cat not in ("Vergleich", "Saison") and v.family not in ("faber", "volmarkt", "residual", "blend")]
        early, late = (np.array([s in member and i(member[s]) for s in m.syms]) for i in (lambda x: x[0][0] == a, lambda x: x[0][0] == z))
        bought = 0
        for vid, s in compute(m, vs).items():
            t = m.days if len(s.W) == len(m.days) else np.array([m.days[max(0, np.searchsorted(m.days, x) - 1)] for x in m.bar_day])
            with self.subTest(vid):
                # Bis zum nächsten Entscheidungstermin darf ein Bot halten, neu kaufen nicht
                new = np.zeros_like(s.W, bool)
                new[1:] = (s.W[1:] > 0) & (s.W[:-1] == 0)
                self.assertFalse(new[np.ix_((t < a) | (t >= z), early)].any())
                self.assertFalse(new[np.ix_(t < z, late)].any())
                bought += new[:, early | late].any()
        self.assertGreater(bought, 40)

    def test_spans(self):
        kind = {u[0]: u[2] for u in UNIVERSE}
        self.assertEqual({s for s in SPANS if kind.get(s) != "stock"}, {"1COV.DE"})
        for s, spans in SPANS.items():
            self.assertTrue(all(a < z for a, z in spans), s)
            self.assertEqual(spans, sorted(spans), s)
        held = lambda s, day: any(a <= day < z for a, z in windows(s))
        day = lambda *d: date(*d).toordinal()
        self.assertFalse(held("PTX.DE", day(2025, 3, 23)))
        self.assertTrue(held("PTX.DE", day(2025, 3, 24)))
        self.assertFalse(held("FMC1.DE", day(2025, 3, 24)))
        self.assertFalse(held("AIXA.DE", LISTED - 1))  # stand nie in einem Leitindex
        self.assertTrue(held("AIXA.DE", LISTED))

    def test_rarely_traded_values_are_left_alone(self):
        m = world()
        c = m.C.copy()
        j = m.col["SAP.DE"]
        c[np.arange(len(c)) % 9 != 0, j] = np.nan  # eine Kerze am Tag
        m = Market(m.syms, m.kinds, m.ts, m.O, m.H, m.L, c, m.days, m.dH, m.dL, m.dC)
        ok = m.pool("aktien")
        self.assertFalse(ok[m.days >= m.bar_day[0] + 30, j].any())
        self.assertTrue(ok[-1, m.col["SIE.DE"]])


class DailyPriceTest(unittest.TestCase):
    def rows(self, n=40):
        px = 100 * np.exp(np.cumsum(np.random.default_rng(5).normal(0, 0.01, n)))
        d = np.arange(1000, 1000 + n)
        return np.stack([d, px * 1.01, px * 0.99, px], 1), np.stack([d, px * 1.01, px * 0.99, px, np.ones(n), np.full(n, 1e4)], 1), px

    def test_wrong_scale_does_not_look_like_a_gain(self):
        h, d, px = self.rows()
        d[:25, 1:4] /= 2  # Yahoo rechnet bis Tag 25 mit dem halben Kurs
        _, _, _, c, raw, turn, extra = daily_prices(h, d, [])
        np.testing.assert_allclose(c[1:] / c[:-1], px[1:] / px[:-1])
        np.testing.assert_allclose(raw, px)
        self.assertEqual(extra, [])

    def test_spin_off_is_paid_out(self):
        h, d, px = self.rows()
        h[:20, 1:] *= 1.25  # vor der Abspaltung war die Aktie 25 % mehr wert, nur der Tageskurs ist angepasst
        _, _, _, c, raw, _, extra = daily_prices(h, d, [])
        np.testing.assert_allclose(c, px)
        np.testing.assert_allclose(raw, h[:, 3])
        (day, amt), = extra
        self.assertEqual(day, 1020)
        self.assertAlmostEqual(amt, 0.25 * px[20])
        self.assertEqual(daily_prices(h[:24], d[:24], [])[-1], [])  # nach vier Tagen noch nicht bestätigt

    def test_single_bad_day_and_missing_days(self):
        h, d, px = self.rows()
        d[10, 1:4] *= 1.3
        _, _, _, c, _, _, extra = daily_prices(h, np.delete(d, [5, 6], 0), [])
        np.testing.assert_allclose(c, px)
        self.assertEqual(extra, [])

    def test_dividends(self):
        h, d, px = self.rows()
        _, _, _, c, raw, _, _ = daily_prices(h, d, [(1030, 2.0)])
        self.assertAlmostEqual(c[30] / c[29], px[30] / (px[29] - 2.0))  # Dividende zählt als Ertrag
        np.testing.assert_allclose(raw, px)
        d[:, 4] = 0  # alter Bestand ist schon bereinigt
        np.testing.assert_allclose(daily_prices(h, d, [(1030, 2.0)])[3], px)

    def test_future_does_not_change_the_past(self):
        h, d, _ = self.rows()
        h[:20, 1:] *= 1.25
        d[30:, 1:4] *= 1.5
        full = daily_prices(h, d, [])
        for n in range(8, 40):
            part = daily_prices(h[:n], d[:n], [])
            for a, b in zip(full[:6], part[:6]):
                np.testing.assert_allclose(a[:n], b)


class ReportTest(unittest.TestCase):
    def test_book_value_uses_the_price_of_that_day(self):
        m = world()
        j = next(iter(m.reports))
        m.reports = {j: [(int(m.days[100]), None, 50.0, 0.2, 0.3, 0.1)]}
        m.dU = m.dC * 2
        t = int(np.searchsorted(m.days, m.days[100] + REPORT_LAG))
        self.assertAlmostEqual(figures(m, "d")["buch"][t, j], 50.0 / m.dU[t, j])

    def test_reports_count_only_after_the_waiting_time(self):
        m = world()
        j = next(iter(m.reports))
        m.reports = {j: [(int(m.days[100]), 2.0, None, 0.2, 0.3, 0.1)]}
        f = figures(m, "d")
        t = int(np.searchsorted(m.days, m.days[100] + REPORT_LAG))
        self.assertTrue(np.isnan(f["buch"][t - 1, j]))
        self.assertAlmostEqual(f["buch"][t, j], 0.5 * m.dC[100, j] / m.dC[t, j])   # der Kurs von heute zählt
        self.assertAlmostEqual(f["gewinn"][t, j], f["buch"][t, j] * 0.2)

    def test_banks_are_compared_among_themselves(self):
        m = world()
        k, bank = marks(m, "d"), np.isnan(figures(m, "d")["gpa"][-1]) & (m.kinds == "stock")
        for part in k.values():
            for group in (bank, ~bank & (m.kinds == "stock")):
                x = part[-1, group]
                self.assertGreater(np.nanmax(x), 0.8)
                self.assertLess(np.nanmin(x), 0.2)
        self.assertTrue(np.isnan(k["gut"][:, m.kinds != "stock"]).all())

    def test_parse(self):
        def row(kind, val, cur="USD"):
            return {"meta": {"type": ["annual" + kind]}, "annual" + kind: [None, {"asOfDate": "2025-12-31", "reportedValue": {"raw": val}, "currencyCode": cur}]}
        doc = lambda *r: {"timeseries": {"result": list(r)}}
        (day, pb, bps, roe, gpa, debt), = parse_reports(doc(row("StockholdersEquity", 50), row("NetIncome", 10), row("TotalAssets", 200), row("TotalDebt", 40), row("OrdinarySharesNumber", 5), row("PbRatio", 3, None)))
        self.assertEqual((pb, bps, roe, gpa, debt), (3, None, 0.2, None, 0.2))  # ohne Euro kein Buchwert je Aktie
        self.assertEqual(parse_reports(doc(row("StockholdersEquity", 50, "EUR"), row("OrdinarySharesNumber", 5)))[0][2], 10)
        self.assertEqual(parse_reports(doc(row("StockholdersEquity", -50), row("NetIncome", 10))), [])  # negatives Eigenkapital ist nicht vergleichbar
        self.assertEqual(parse_reports(doc()), [])


class LabsTest(unittest.TestCase):
    def test_every_bot_belongs_to_exactly_one_method(self):
        for v in defaults():
            hits = [x[0] for x in labs.METHODS if x[5](v)]
            self.assertEqual(len(hits), 0 if v.family == "hold" else 1, (v.vid, hits))
        used = {k for x in labs.METHODS for k in x[2]} | {"decay"}
        self.assertEqual(used, set(labs.P))

    def test_new_methods_trade(self):
        m = world()
        vs = [v for v in defaults() if v.family in ("zahlen", "frog", "steady", "nomax", "lowbeta", "reversal", "tsmom", "faber", "volmarkt")] + [Variant("residual", {"fenster": 252, "top": 10})]
        for vid, s in compute(m, vs).items():
            self.assertGreater(s.W[-1].sum(), 0.1, vid)

    def test_slowed_momentum_never_exceeds_its_plain_version(self):
        m = world()
        a, b = (compute(m, [Variant("steady", {"ziel": z, "top": 5})]).popitem()[1].W.sum(1) for z in (5, 40))
        self.assertTrue((a <= b + 1e-9).all())
        self.assertLess(a[-1], b[-1])


class ExitTest(unittest.TestCase):
    def test_named_price_is_where_the_bot_really_sells(self):
        m, seen = world(), set()
        vs = [v for v in defaults() if v.lev == 1 and v.family in ("breakout", "hbreak", "trend", "hema", "bollinger", "rsi", "hrsi", "high52", "faber", "tsmom")]
        sig = compute(m, vs)
        always = lambda m, n: np.ones(len(m.days), bool) if n else every(m, n)
        for v in vs:
            for j in np.flatnonzero(sig[v.vid].W[-1] > 0)[:2]:
                e = ideas.exit_rule(v, ideas.column(m, j))
                if e["px"] is None:
                    continue
                with self.subTest(v.vid, sym=m.syms[j]), mock.patch("simbroker.strategies.every", always):
                    held = [compute(extended(m, j, e["px"] * k, v.tf == "d"), [v])[v.vid].W[-1, j] > 0 for k in (0.999, 1.001)]
                    if v.family in ("high52", "tsmom"):  # darüber kann er noch wegen besserer Werte aussteigen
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
