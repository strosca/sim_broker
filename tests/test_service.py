import json
import tempfile
import threading
import time
import unittest
from datetime import date
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import numpy as np
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fake import FakeYahoo

from simbroker import luck, risk
from simbroker.about import About, picture, relevant
from simbroker.company import ABOUT
from simbroker.engine import EARLY, Book, Exchange
from simbroker.market import Feed, Market, Refused, Unusable, Yahoo, at, closed, day_of, local, next_bar, pack_days, parse_chart
from simbroker.push import Push, b64, derive, encrypt, raw, unb64
from simbroker.service import Service, euro
from simbroker.store import Store, unpack
from simbroker.strategies import Signal, Variant
from simbroker.universe import BUDGETS, GROUPS
from simbroker.web import serve

NOW = at(day_of(1766000000), 20)  # Mittwoch, 17.12.2025 abends


def small(price_o, price_c, W, lev=1, budgets=(1000.0,), fee=1.0, spread=0, rate=0.0, divs=None):
    """Winzige Welt mit einem Wert und einem Stunden-Bot."""
    c, o = np.array(price_c, float)[:, None], np.array(price_o, float)[:, None]
    ts = [at(739000, 9 + i) for i in range(len(c))]
    m = Market(["X"], ["stock"], ts, o, np.fmax(o, c), np.fmin(o, c), c, [738999], c[:1], c[:1], c[:1], divs)
    v = Variant("hema", dict(kurz=5, lang=20, puffer=0, top=1, pool="alle"), lev)
    W = np.array(W, float)[:, None]
    sig = {v.vid: Signal(W, np.ones(len(W), bool), W[-1], [""])}
    b = Book(1, len(budgets), 1, budgets)
    return Exchange(m, [v], sig, b, [spread], fee, rate), b


class YahooTest(unittest.TestCase):
    def test_parse(self):
        doc = {"chart": {"result": [{"meta": {"currency": "EUR", "regularMarketPrice": 11, "regularMarketTime": 5},
               "timestamp": [NOW, NOW + 3600, NOW + 7200],
               "events": {"splits": {"1": {"date": NOW, "numerator": 4, "denominator": 1}}, "dividends": {"1": {"date": NOW, "amount": 0.5}}},
               "indicators": {"quote": [{"open": [10, None, 11], "high": [10, None, 11], "low": [10, None, 11], "close": [10, None, 11]}]}}]}}
        bars, divs, splits, quote, cur, _ = parse_chart(doc)
        self.assertEqual(len(bars), 2)
        self.assertEqual((divs[0][1], splits[0][1], quote, cur), (0.5, 4.0, (11.0, 5), "EUR"))

    def test_refusal_stops_early(self):
        calls = []

        def deny(*a, **k):
            calls.append(1)
            raise urllib.error.HTTPError("", 429, "", {}, None)
        with mock.patch("urllib.request.urlopen", deny), mock.patch("time.sleep"):
            with self.assertRaises(Refused):
                Yahoo().chart("SAP.DE", "1h", 5)
        self.assertEqual(len(calls), 3)


class CalendarTest(unittest.TestCase):
    def test_holidays(self):
        shut = [(2026, 1, 1), (2026, 4, 3), (2026, 4, 6), (2026, 5, 1), (2026, 12, 24), (2026, 12, 25), (2027, 3, 26), (2027, 3, 29), (2026, 12, 27)]
        self.assertTrue(all(closed(date(*d).toordinal()) for d in shut))
        self.assertFalse(any(closed(date(*d).toordinal()) for d in ((2026, 4, 2), (2026, 4, 7), (2026, 12, 23), (2026, 12, 28), (2026, 12, 30))))
        self.assertEqual(next_bar(at(date(2026, 12, 23).toordinal(), 17)), at(date(2026, 12, 28).toordinal(), 9))
        self.assertEqual(next_bar(at(date(2026, 12, 23).toordinal(), 11)), at(date(2026, 12, 23).toordinal(), 12))


class RiskTest(unittest.TestCase):
    def test_class_follows_volatility(self):
        rng = np.random.default_rng(1)
        for yearly, klass in ((0.002, 1), (0.03, 2), (0.09, 3), (0.16, 4), (0.25, 5), (0.5, 6), (0.95, 7)):
            x = rng.normal(0, 1, 5000)
            r = ((x - x.mean()) / x.std() * yearly / 252 ** 0.5)[None]
            self.assertAlmostEqual(float(risk.equivalent_vol(r)[0]), yearly, delta=yearly * 0.03 + 0.0002)
            self.assertEqual(risk.ratings(r, np.array([True]))[0][0], klass)

    def test_stars_punish_swings(self):
        calm = np.tile([0.004, -0.002], 60)
        wild = np.tile([0.041, -0.0375], 60)
        a = risk.adjusted(np.stack([calm, wild]))
        self.assertGreater(a[0], a[1])
        r = np.arange(100)[:, None] * 1e-5 + np.tile([0.001, -0.001], 60)[None]
        stars = risk.ratings(r, np.ones(100, bool))[1]
        self.assertEqual([int((stars == k).sum()) for k in (5, 4, 3, 2, 1)], [10, 23, 35, 22, 10])
        self.assertEqual(risk.ratings(r[:, :30], np.ones(100, bool))[1].max(), 0)

    def test_figures(self):
        market = np.random.default_rng(2).normal(0.0004, 0.01, 250)
        f = risk.figures(2 * market, np.arange(250) // 21, market)
        self.assertAlmostEqual(f["beta"], 2)
        self.assertAlmostEqual(f["alpha"], 0)
        self.assertAlmostEqual(f["corr"], 1)
        self.assertLess(f["es"], f["var"])
        f = risk.figures(np.array([0.1, -0.5, 0.2, 0.1]), np.array([1, 1, 1, 2]))
        self.assertAlmostEqual(f["drawdown"], -0.5)
        self.assertEqual((f["water"], f["months"]), (3, 0.5))


class AboutTest(unittest.TestCase):
    def test_every_value_is_described(self):
        self.assertEqual({x[0] for g in GROUPS.values() for x in g}, set(ABOUT))

    def test_news_are_filtered(self):
        def item(title, source="dpa-AFX", age=1, link="https://example.org/a"):
            return {"title": title, "publisher": source, "providerPublishTime": NOW - age * 86400, "link": link}
        good = item("Siemens hebt die Prognose")
        items = [good, item("Siemens jetzt kaufen", "Werbung"), item("Dax schließt fester"), item("Siemens baut um", age=90),
                 item("Siemens lädt ein", link="javascript:alert(1)"), item("WDH/Siemens hebt die Prognose", age=2)]
        self.assertEqual([x["title"] for x in relevant(items, "Siemens", NOW)], [good["title"]])
        self.assertEqual(relevant([item("Deutsche Telekom wächst")], "Deutsche Bank", NOW), [])

    def test_only_pictures_count_as_logo(self):
        png = lambda width: b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + width.to_bytes(4, "big") * 2
        self.assertEqual(picture(png(128)), "image/png")
        self.assertIsNone(picture(png(16)), "zu unscharf")
        self.assertIsNone(picture(b"<html>"))


    def test_new_logo_sources_retry_failures(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(d + "/x.db")
            About(store)
            store.q("INSERT INTO logos VALUES(?,?,?,?)", ("5AP.DE", b"", "", NOW))
            About(store)
            self.assertEqual(len(store.q("SELECT sym FROM logos")), 1)
            with mock.patch.dict("simbroker.about.ICONS", {"5AP.DE": "example.org"}):
                About(store)
            self.assertEqual(len(store.q("SELECT sym FROM logos")), 0)


class ExchangeTest(unittest.TestCase):
    def test_signal_trades_at_next_open(self):
        ex, b = small([100, 110, 120], [105, 115, 125], [1, 1, 0])
        self.assertEqual(ex.bar(0)[0, 0], 1000)
        self.assertEqual(b.qty[0, 0, 0], 0)
        eq = ex.bar(1)[0, 0]
        self.assertAlmostEqual(b.qty[0, 0, 0], 999 / 110)
        self.assertAlmostEqual(eq, 999 / 110 * 115)
        self.assertAlmostEqual(b.cash[0, 0], 0)

    def test_round_trip_pnl_matches_cash(self):
        ex, b = small([100, 100, 100, 130], [100, 100, 120, 130], [1, 1, 0, 0], spread=10)
        for i in range(4):
            ex.bar(i)
        self.assertEqual(b.qty[0, 0, 0], 0)
        sell = ex.trades[-1]
        self.assertEqual(sell[4], "S")
        self.assertAlmostEqual(b.cash[0, 0] - 1000, sell[8], places=6)
        self.assertEqual(b.count[0, 0], 2)
        self.assertEqual(b.fees[0, 0], 2)

    def test_missing_bar_keeps_order_waiting(self):
        ex, b = small([100, np.nan, 90], [100, np.nan, 90], [1, 1, 1])
        ex.bar(0)
        ex.bar(1)
        self.assertEqual(b.qty[0, 0, 0], 0)
        ex.bar(2)
        self.assertAlmostEqual(b.qty[0, 0, 0], 999 / 90)

    def test_leverage_and_knockout(self):
        ex, b = small([100, 100, 100], [100, 110, 60], [1, 1, 1], lev=3, fee=0)
        ex.bar(0)
        self.assertAlmostEqual(ex.bar(1)[0, 0], 1300)
        self.assertGreaterEqual(ex.bar(2)[0, 0], 0)
        self.assertEqual(b.qty[0, 0, 0], 0)
        self.assertEqual(ex.trades[-1][9], "knockout")

    def test_dividend(self):
        ex, b = small([100, 100], [100, 100], [1, 1], fee=0, divs={739000: [(0, 2.0)]})
        ex.bar(0)
        ex.bar(1)
        ex.new_day(739000, 1)
        self.assertAlmostEqual(b.cash[0, 0], 20)


    def test_us_shares_cost_more_while_new_york_sleeps(self):
        prices = [100.0] * 9
        ex, b = small(prices, prices, [1] * 9, fee=0, spread=10)
        ex.wide = np.array([EARLY])
        for i in range(2):
            ex.bar(i)
        self.assertAlmostEqual(ex.trades[0][6], 100 * (1 + EARLY * 0.001))  # 10 Uhr
        ex, b = small(prices, prices, [0] * 6 + [1] * 3, fee=0, spread=10)
        ex.wide = np.array([EARLY])
        for i in range(8):
            ex.bar(i)
        self.assertAlmostEqual(ex.trades[0][6], 100.1)  # 16 Uhr, New York hat offen

    def test_large_orders_are_capped(self):
        ex, b = small([100, 100], [100, 100], [1, 1], fee=0, budgets=(1000.0, 50000.0))
        ex.m.cap = lambda day: np.array([5000.0])
        ex.bar(0)
        ex.bar(1)
        self.assertEqual([round(float(q), 6) for q in b.qty[0, :, 0]], [10, 50])

    def test_vanished_value_is_sold_at_its_last_price(self):
        ex, b = small([100, 100, 80, np.nan], [100, 100, 80, np.nan], [1, 1, 1, 1], fee=0)
        for i in range(3):
            ex.bar(i)
        ex.m.bar_day[3] += 14
        ex.clear_gone(3)
        self.assertEqual(b.qty[0, 0, 0], 10)  # zwei Wochen Pause sind noch kein Abschied
        ex.m.bar_day[3] += 1
        ex.clear_gone(3)
        self.assertEqual((b.qty[0, 0, 0], ex.trades[-1][9]), (0, "gone"))
        self.assertAlmostEqual(b.cash[0, 0], 800)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.now = NOW
        cls.y = FakeYahoo(lambda: cls.now)
        cls.real_time = time.time
        time.time = lambda: cls.now
        cls.s = Service(Path(cls.tmp.name) / "home", cls.y)
        cls.s.open_store()
        cls.small = {"months": 3, "off": [x[0] for g in GROUPS.values() for x in g[9:]]}  # kleine Werteliste, schneller
        cls.s.configure(cls.small)
        cls.s.cycle(cls.now, True)

    @classmethod
    def tearDownClass(cls):
        time.time = cls.real_time
        cls.tmp.cleanup()


class Phone:
    """Gegenstelle: meldet sich an wie ein Browser und entschlüsselt nach RFC 8291."""

    def __init__(self, name="a", private=None, auth=b"0123456789abcdef"):
        self.private, self.auth = private or ec.generate_private_key(ec.SECP256R1()), auth
        self.public = raw(self.private.public_key())
        self.sub = {"endpoint": f"https://web.push.apple.com/{name}", "keys": {"p256dh": b64(self.public), "auth": b64(auth)}}

    def read(self, body):
        salt, n = body[:16], body[20]
        sender, secret = body[21:21 + n], body[21 + n:]
        shared = self.private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender))
        ikm = derive(shared, self.auth, b"WebPush: info\0" + self.public + sender, 32)
        text = AESGCM(derive(ikm, salt, b"Content-Encoding: aes128gcm\0", 16)).decrypt(derive(ikm, salt, b"Content-Encoding: nonce\0", 12), secret, None)
        return text.rstrip(b"\0")[:-1]


class PushTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.push = Push(Store(self.tmp.name + "/x.db"))

    def test_encryption(self):
        known = Phone(private=ec.derive_private_key(int.from_bytes(unb64("q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94"), "big"), ec.SECP256R1()), auth=unb64("BTBZMqHH6r4Tts7J_aSIgg"))
        self.assertEqual(known.read(unb64("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")),
                         b"When I grow up, I want to be a watermelon")  # Beispiel aus RFC 8291, Abschnitt 5
        keys = known.sub["keys"]
        self.assertEqual(known.read(encrypt("Kauf für 5 €".encode(), keys["p256dh"], keys["auth"])).decode(), "Kauf für 5 €")

    def test_token(self):
        t = self.push.token("https://web.push.apple.com/abc")
        self.assertEqual(t, self.push.token("https://web.push.apple.com/xyz"))
        head, body, sig = t.split(".")
        sig, claims = unb64(sig), json.loads(unb64(body))
        self.assertEqual(claims["aud"], "https://web.push.apple.com")
        self.assertTrue(0 < claims["exp"] - time.time() < 86400)
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(self.push.key))
        key.verify(encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")), f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
        self.assertEqual(Push(self.push.store).key, self.push.key)

    def test_devices(self):
        a, b = Phone("a"), Phone("b")
        for p in (a, b, a):
            self.push.add(p.sub)
        self.assertEqual(len(self.push.devices()), 2)
        for url in ("http://web.push.apple.com/a", "https://192.168.0.1/a", "https://push.apple.com.boese.example/a", "https://web.push.apple.com:8443/a"):
            with self.assertRaises(ValueError):
                self.push.add({**a.sub, "endpoint": url})
        with self.assertRaises(ValueError):
            self.push.add({"endpoint": a.sub["endpoint"], "keys": {"p256dh": "AAAA", "auth": "AAAA"}})
        got = []

        def answer(req, timeout):
            got.append(req)
            if req.full_url.endswith("/a"):
                raise urllib.error.HTTPError(req.full_url, 410, "", {}, None)
            if len(got) == 1:
                raise urllib.error.URLError("kein Netz")
            return mock.MagicMock()
        with mock.patch("urllib.request.urlopen", answer), mock.patch("time.sleep"):
            result = self.push.send([{"title": "x"}], (1,))
        self.assertEqual([bool(x) for x in result].count(True), 1)
        self.assertEqual([d["endpoint"] for d in self.push.devices()], [b.sub["endpoint"]])
        self.assertEqual(json.loads(b.read(got[1].data)), {"title": "x"})


class LogoTest(unittest.TestCase):
    def test_logo_is_kept_and_retried(self):
        answers, asked, now = [OSError("kein Netz"), b"\xff\xd8\xffBild"], [], [NOW]

        def fetch(url):
            asked.append(url)
            x = answers.pop(0)
            if isinstance(x, Exception):
                raise x
            return x
        with tempfile.TemporaryDirectory() as d, mock.patch("time.time", lambda: now[0]):
            a = About(Store(d + "/x.db"), fetch)
            self.assertIsNone(a.logo("SAP.DE"))
            self.assertIsNone(a.logo("SAP.DE"))
            self.assertEqual(len(asked), 1)
            now[0] += 3700
            self.assertEqual(a.logo("SAP.DE")[1], "image/jpeg")
            self.assertEqual(a.logo("SAP.DE")[1], "image/jpeg")
            self.assertEqual(len(asked), 2)


class MigrationTest(unittest.TestCase):
    def test_old_daily_prices_are_loaded_again(self):
        with tempfile.TemporaryDirectory() as d:
            a = Store(d + "/x.db")
            a.q("DROP TABLE bars_d")
            a.q("CREATE TABLE bars_d(sym TEXT, day INTEGER, h REAL, l REAL, c REAL, PRIMARY KEY(sym, day)) WITHOUT ROWID")
            a.q("INSERT INTO bars_d VALUES('X',1,1,1,1)")
            a.set("dailies", {"X": 5})
            a.db.close()
            b = Store(d + "/x.db")
            self.assertEqual(b.q("SELECT * FROM bars_d"), [("X", 1, 1.0, 1.0, 1.0, 0, None)])
            self.assertIsNone(b.get("dailies"))


class FineTest(unittest.TestCase):
    def test_days_are_filled_up_and_split(self):
        day = day_of(NOW) - 90
        with tempfile.TemporaryDirectory() as d, mock.patch("time.time", lambda: NOW):
            store = Store(d + "/x.db")
            feed = Feed(store, None)
            blob = pack_days([(at(day, 9), 10), (at(day, 17, 30), 12), (at(day, 18), 99)])[day]
            blob = pack_days([(at(day, 9, 5), 11)], {day: blob}.get)[day]
            self.assertEqual(np.frombuffer(blob, np.float32)[[0, 1, -1]].tolist(), [10, 11, 12])
            store.many("INSERT INTO bars_m VALUES(?,?,?)", [("X", day, blob), ("X", day_of(NOW), blob)])
            feed._split_fine("X", [("X", day_of(NOW), 2.0, 0)])
            left = store.q("SELECT day, blob FROM bars_m")
            self.assertEqual([x[0] for x in left], [day])
            self.assertEqual(np.frombuffer(left[0][1], np.float32)[[0, 1, -1]].tolist(), [5, 5.5, 6])


class LiveTest(Base):
    def test_2_live_equals_replay(self):
        """Stündliche Schritte müssen dieselben Trades ergeben wie eine Rechnung am Stück."""
        cls = type(self)
        n0 = self.s.store.q("SELECT COUNT(*) FROM trades")[0][0]
        day = day_of(self.now)
        busy = [v for v, in self.s.store.q("SELECT vid FROM trades GROUP BY vid ORDER BY COUNT(*) DESC LIMIT 20")]
        for vid in busy:
            self.s.alert(vid, 5000, True)
        sent, last = [], self.s.store.get("cursor")["ts"]
        self.s.push.later = lambda ms: sent.extend({**m, "at": self.now} for m in ms)
        for d in (day + 1, day + 2):
            cls.now = at(d, 9) + 5
            self.s.announce(cls.now)
            self.s.announce(cls.now + 20)
            for h in range(10, 19):
                cls.now = at(d, h, 17)
                self.s.cycle(cls.now, h == 10)
        live = self.s.store.q("SELECT vid,b,ts,sym,side,round(qty,5) FROM trades ORDER BY vid,b,ts,sym,side")
        self.assertGreater(len(live), n0)
        # Jeder Live-Trade der gewählten Bots steht in genau einer Mitteilung, Rückgerechnetes in keiner
        rows = self.s.store.q(f"SELECT side, px, pnl FROM trades WHERE b=? AND ts>? AND vid IN ({','.join('?' * len(busy))})", (BUDGETS.index(5000), last, *busy))
        lines = [x for m in sent for x in m["body"].split("\n")]
        self.assertGreater(len(rows), 0)
        more = sum(int(x.split()[1]) for x in lines if x.startswith("und "))
        self.assertEqual(sum(x.startswith(("Kauf ", "Verkauf ")) for x in lines) + more, len(rows))
        self.assertEqual({m["budget"] for m in sent}, {5000})
        early = [m for m in sent if local(m["at"]).hour == 9]
        self.assertTrue(early and all("zur Eröffnung" in m["body"] for m in early))
        # Im Lauf des Tages 17 Minuten nach der Ausführung und mit genau dem Kurs, der später gebucht wird
        for m in sent:
            if m not in early:
                self.assertLessEqual(m["at"] - int(m["tag"].rsplit("-", 1)[1]), 17 * 60, m)
        booked = {f"zu {euro(p)}" for _, p, _ in rows}
        for x in lines:
            if x.startswith(("Kauf", "Verkauf")) and "zuletzt" not in x:
                self.assertTrue(any(p in x for p in booked), x)
        self.assertTrue(all("Bot gesamt" in m["body"] for m in sent))
        other = Service(Path(self.tmp.name) / "other", self.y)
        other.open_store()
        other.configure(self.small)
        other.store.set("start", self.s.store.get("start"))
        other.cycle(self.now, True)
        once = other.store.q("SELECT vid,b,ts,sym,side,round(qty,5) FROM trades ORDER BY vid,b,ts,sym,side")
        same = len(set(live) & set(once)) / len(once)
        self.assertGreater(same, 0.995)


class WidenTest(Base):
    def test_new_symbols_restart_only_while_young(self):
        s, cls = self.s, type(self)
        s.pause("dual-252-1-21", 1000, True)
        s.configure({"off": self.small["off"][1:]})
        s.cycle(self.now, False)
        self.assertFalse(s.detail("dual-252-1-21", 1000)["paused"])  # neu gerechnet
        self.assertIn(self.small["off"][0], s.m.syms)
        s.pause("dual-252-1-21", 1000, True)
        cls.now += 8 * 86400
        s.configure({"off": self.small["off"][2:]})
        s.cycle(self.now, True)
        self.assertTrue(s.detail("dual-252-1-21", 1000)["paused"])   # Live-Historie bleibt
        self.assertIn(self.small["off"][1], s.m.syms)

    def test_removed_value_pays_its_last_price_not_the_entry(self):
        s, m = self.s, self.s.m
        b, held = 5, None
        for i, v in enumerate(s.vs):
            j = np.flatnonzero(s.book.qty[i, b] > 0)
            if v.lev == 1 and len(j):
                held = (v, i, int(j[0]))
        v, i, j = held
        sym, q, cash, trades = m.syms[j], s.book.qty[i, b, j], s.book.cash[i, b], []
        blob = s.store.q("SELECT blob FROM state WHERE vid=?", (v.vid,))[0][0]
        rest = {x: y for x, y in s.info().items() if x != sym}
        out = s.revive(blob, Market.load(s.store, rest, self.now), v.vid, int(m.ts[-1]), trades)
        self.assertAlmostEqual(out["cash"][b], cash + q * m.C[-1, j] - 1, places=6)
        self.assertEqual({t[3] for t in trades}, {sym})
        self.assertEqual(out["count"][b], unpack(blob)["count"][b] + 1)

    def test_new_rules_start_over(self):
        s = self.s
        s.pause("dual-252-1-21", 2000, True)
        s.store.set("rules", 1)
        other = Service(s.home, self.y)
        other.open_store()
        other.warm(self.now)
        self.assertIsNone(other.m)  # nichts mit alten Regeln weiterrechnen
        other.cycle(self.now)
        self.assertFalse(other.detail("dual-252-1-21", 2000)["paused"])
        other.store.db.close()

    def test_number_bots_wait_for_the_reports(self):
        s = self.s
        with mock.patch.object(self.y, "reports", side_effect=OSError("weg")):
            s.store.q("DELETE FROM reports")
            s.store.set("reports", {})
            s.wipe()
            s.cycle(self.now, False)
        has = lambda: any(v.family == "zahlen" for v in s.vs)
        self.assertFalse(has())
        real, seen = self.y.reports, []

        def half(sym):
            seen.append(sym)
            if len(seen) > 3:
                raise Refused("zu viele Abrufe")
            return real(sym)
        with mock.patch.object(self.y, "reports", half):  # abgebrochen: Bots warten, statt mit halben Zahlen zu rechnen
            s.cycle(self.now, False)
        self.assertFalse(has())
        self.assertEqual(s.labs(10000)["loaded"], 3)
        s.cycle(self.now, False)
        self.assertTrue(has())
        vid = next(v.vid for v in s.vs if v.family == "zahlen")
        self.assertGreater(s.detail(vid, 10000)["stats"]["trades"], 0)  # mit Historie statt nur Bargeld

    def test_dead_symbol_is_skipped_for_the_day(self):
        y, calls = self.y, []
        real = y.chart

        def chart(sym, *a):
            calls.append(sym)
            if sym == "KAPUTT":
                raise Unusable("KAPUTT: Yahoo kennt dieses Kürzel nicht")
            return real(sym, *a)
        with mock.patch.object(y, "chart", chart):
            self.s.feed.refresh(["KAPUTT", "SAP.DE"])
            self.s.feed.refresh(["KAPUTT", "SAP.DE"])
        self.assertEqual(calls.count("KAPUTT"), 1)
        self.assertEqual(calls.count("SAP.DE"), 2)
        self.assertEqual(self.s.feed.errors.pop("KAPUTT"), "Yahoo kennt dieses Kürzel nicht")


class ServiceTest(Base):
    def test_0_ideas_match_the_books(self):
        s, b = self.s, BUDGETS.index(2000)
        d = s.ideas(2000)
        top = [s.index(x["vid"]) for x in s.ranking(2000)[:10]]
        self.assertTrue(d["ideas"])
        for x in d["ideas"]:
            self.assertEqual(x["bots"], int((s.book.qty[top, b, s.m.col[x["sym"]]] > 0).sum()))
            self.assertEqual(sum(len(e["bots"]) for e in x["exits"]), x["bots"] + x["buying"])
            self.assertTrue(x["pro"] or x["con"])
        self.assertEqual(s.company(d["ideas"][0]["sym"], 2000)["idea"]["bots"], d["ideas"][0]["bots"])

    def test_0_closed_exchange_keeps_its_last_change(self):
        """Handelt nur ein Teil der Börsen, vergleicht jeder Wert mit dem Schluss vor seinem eigenen letzten Handelstag."""
        s, m = self.s, self.s.m
        j, last = m.col["SAP.DE"], m.bar_day == m.bar_day[-1]
        with mock.patch.object(m, "valid", m.valid.copy()), mock.patch.object(s.feed, "quotes", {}):
            m.valid[last, j] = False
            prev, days = s.prev_close(), s.traded()
            self.assertEqual(days[j], m.days[-2])
            self.assertEqual(prev[j], m.dC[-3, j])
            other = m.col["EUNL.DE"]
            self.assertEqual((days[other], prev[other]), (m.days[-1], m.dC[-2, other]))

    def ledger(self, vid, b):
        """Bargeld und Bestand allein aus den Trades nachrechnen."""
        cash, qty = BUDGETS[b], {}
        for side, sym, q, px, fee in self.s.store.q("SELECT side,sym,qty,px,fee FROM trades WHERE vid=? AND b=? ORDER BY id", (vid, b)):
            k = 1 if side == "B" else -1
            cash -= k * q * px + fee
            qty[sym] = qty.get(sym, 0) + k * q
        return cash, qty

    def test_1_books_balance(self):
        s = self.s
        for i, v in enumerate(s.vs):
            if v.lev > 1:
                continue
            for b in (0, 5, 9):
                cash, qty = self.ledger(v.vid, b)
                self.assertAlmostEqual(cash, s.book.cash[i, b], places=4, msg=v.vid)
                self.assertGreaterEqual(cash, -0.01)
                for sym, q in qty.items():
                    self.assertAlmostEqual(q, s.book.qty[i, b, s.m.col[sym]], places=6)
        json.dumps([s.overview(5000), s.ranking(1000, "1w", "sharpe", False, None, 5), s.matrix(), s.markets(), s.ranking(2000, "live"), s.ranking(2000, "1m", "adjusted"), s.matrix(metric="adjusted"), s.ideas(2000), s.ideas(50000, False)], allow_nan=False)
        for v in s.vs:
            json.dumps([s.detail(v.vid, 1000), s.trades(v.vid, 1000)], allow_nan=False)

    def test_2_period_explains_the_gain(self):
        """Die Beiträge der Werte ergeben zusammen genau die Veränderung des Kapitals."""
        s = self.s
        n = len(s.ts)
        for v in s.vs:
            for a, z in ((None, None), (None, n // 3), (n // 4, n // 2), (n // 2, None), (n - 2, None)):
                p = s.period(v.vid, 5000, int(s.ts[a]) if a else 0, int(s.ts[z]) if z else None)
                total = sum(x["gain"] for x in p["parts"])
                if v.lev == 1:
                    self.assertAlmostEqual(total, p["gain"], delta=0.05, msg=(v.vid, a, z))
                else:
                    self.assertLessEqual(p["interest"], 0.05)
                self.assertEqual(p["trades"], s.trades(v.vid, 5000, start=int(s.ts[a]) if a else 0, end=int(s.ts[z]) if z else None)["total"])
                json.dumps(p, allow_nan=False)
        whole = s.period(s.vs[20].vid, 5000)
        i = 20
        self.assertAlmostEqual(whole["end"], s.current()[i, 3], places=2)
        with self.assertRaises(ValueError):
            s.period(s.vs[20].vid, 5000, int(s.ts[50]), int(s.ts[10]))

    def test_3_restart_keeps_state(self):
        a = self.s.current()
        other = Service(self.s.home, self.y)
        other.open_store()
        other.cycle(self.now, False)
        np.testing.assert_allclose(other.current(), a, rtol=1e-6)
        other.store.db.close()

    def test_3b_restart_needs_no_download(self):
        """Nach einem Update laufen die Bots mit gespeicherten Kursen weiter, auch wenn Yahoo sperrt."""
        a, calls = self.s.current(), []

        class Closed:
            def chart(self, *args):
                calls.append(args)
                raise Refused("gesperrt")
        other = Service(self.s.home, Closed())
        other.open_store()
        other.warm(self.now)
        np.testing.assert_allclose(other.current(), a, rtol=1e-6)
        other.cycle(self.now)
        other.cycle(self.now + 3600)
        self.assertEqual(calls, [])  # Börse zu und alles schon geladen
        with self.assertRaises(Refused):
            other.cycle(self.now + 15 * 3600)  # am nächsten Vormittag gibt es Neues
        self.assertEqual(len(calls), 1)
        np.testing.assert_allclose(other.current(), a, rtol=1e-6)
        other.store.db.close()

    def test_4_custom_variant_pause_reset(self):
        s = self.s
        vid = s.add_variant("trend", dict(kurz=15, lang=80, top=4, pool="aktien"), 2)
        with self.assertRaises(ValueError):
            s.add_variant("trend", dict(kurz=15, lang=80, top=4, pool="aktien"), 2)
        with self.assertRaises(ValueError):
            s.add_variant("trend", dict(kurz=90, lang=80, top=4, pool="aktien"), 1)
        s.catch_up()
        self.assertGreater(s.detail(vid, 5000)["stats"]["trades"], 0)
        s.pause(vid, 5000, True)
        self.assertTrue(s.detail(vid, 5000)["paused"])
        s.reset(vid, 5000)
        d = s.detail(vid, 5000)
        self.assertEqual((d["equity"], d["stats"]["trades"], d["paused"]), (5000, 0, False))
        self.assertNotEqual(s.detail(vid, 10000)["stats"]["trades"], 0)
        s.drop_variant(vid)
        with self.assertRaises(KeyError):
            s.index(vid)

    def test_5_split(self):
        s, cls = self.s, type(self)
        s.reset("hold-EUNL.DE", 10000)
        for h in (10, 11):
            cls.now = at(day_of(self.now) + (5 if h == 10 else 0), h, 17)
            s.cycle(cls.now, h == 10)
        i, j = s.index("hold-EUNL.DE"), s.m.col["EUNL.DE"]
        q, eq = s.book.qty[i, 5, j], s.current()[i, 5]
        self.assertGreater(q, 0)
        self.y.split["EUNL.DE"] = (day_of(self.now), 4.0)
        cls.now = at(day_of(self.now), 12, 17)
        s.cycle(cls.now, False)
        self.assertAlmostEqual(s.book.qty[i, 5, j] / q, 4, places=6)
        self.assertLess(abs(s.current()[i, 5] / eq - 1), 0.1)
        p = s.period("hold-EUNL.DE", 10000)
        self.assertAlmostEqual(sum(x["gain"] for x in p["parts"]), p["gain"], delta=0.05)

    def test_6_move_storage(self):
        s = self.s
        target = Path(self.tmp.name) / "hdd"
        n = s.store.q("SELECT COUNT(*) FROM trades")
        with self.assertRaises(ValueError):
            s.move("relativ/pfad")
        s.move(str(target))
        self.assertTrue((target / "simbroker.db").exists())
        self.assertFalse((s.home / "simbroker.db").exists())
        self.assertEqual(s.store.q("SELECT COUNT(*) FROM trades"), n)
        s.store.set("probe", 1)
        # Platte weg: kein stiller Neuanfang
        target.rename(target.with_name("weg"))
        with self.assertRaises(Exception):
            Service(s.home, self.y).open_store()
        self.assertFalse(target.exists())
        target.with_name("weg").rename(target)
        s.move("")
        self.assertTrue(s.storage()["default"])
        self.assertEqual(s.store.get("probe"), 1)

    def test_5b_favourites_come_first(self):
        s = self.s
        rows = s.ranking(3000)
        best, last = rows[0]["vid"], rows[-1]["vid"]
        self.assertEqual([t["vid"] for t in s.overview(3000)["tiles"]], [best])
        s.favorite(last, True)
        tiles = s.overview(3000)["tiles"]
        self.assertEqual([t["vid"] for t in tiles], [last, best])
        self.assertEqual([t["fav"] for t in tiles], [True, False])
        s.favorite(best, True)
        self.assertEqual([t["vid"] for t in s.overview(3000)["tiles"]], [last, best])
        s.favorite(last, False)
        s.favorite(best, False)
        self.assertEqual(s.cfg["favs"], [])
        with self.assertRaises(KeyError):
            s.favorite("gibtsnicht", True)

    def test_5b_messages_show_price_and_return(self):
        s, vid = self.s, self.s.ranking(3000)[0]["vid"]
        s.alert(vid, 3000, True)
        s.alert(vid, 3000, True)
        self.assertEqual(s.cfg["alerts"], [[vid, 3000]])
        self.assertTrue(s.detail(vid, 3000)["alert"])
        self.assertFalse(s.detail(vid, 5000)["alert"])
        b, now = BUDGETS.index(3000), self.now
        buy = (vid, b, now - 3600, "SAP.DE", "B", 10.0, 150.0, 1.0, None, "signal")
        sell = (vid, b, now - 3600, "EUNL.DE", "S", 10.0, 110.0, 1.0, 98.0, "signal")  # Einstand 1.001 Euro
        old = (vid, b, now - 2 * 86400, "SAP.DE", "B", 10.0, 150.0, 1.0, None, "signal")
        other = (vid, b + 1, now, "SAP.DE", "B", 10.0, 150.0, 1.0, None, "signal")
        m, = s.messages([old, sell, buy, other], now)
        self.assertIn("3.000 €", m["title"])
        a, c, total = m["body"].split("\n")
        self.assertRegex(a, r"^Verkauf .* zu 110,00 €: \+9,8 % \(\+98,00 €\)$")
        self.assertRegex(c, r"^Kauf SAP zu 150,00 €, für 1\.500,00 €$")
        self.assertRegex(total, r"^Bot gesamt [+−]\d+,\d %$")
        s.alert(vid, 3000, False)
        self.assertEqual(s.messages([buy], now), [])
        with self.assertRaises(ValueError):
            s.alert("hold-EUNL.DE", 3000, True)

    def test_5c_sweetspot(self):
        s = self.s
        rows = s.ranking(3000, metric="sweet")
        for r in rows:
            self.assertAlmostEqual(r["score"], r["ret"] / max(r["setback"], 0.01), delta=0.02 * abs(r["score"]) + 0.01)
        self.assertEqual([r["score"] for r in rows], sorted((r["score"] for r in rows), reverse=True))
        ref = next(r for r in s.ranking(3000, cat="Vergleich") if r["vid"] == "hold-EUNL.DE")
        for r in s.ranking(3000, metric="sweet", max_risk=5, beat=True):
            self.assertLessEqual(r["risk"], 5)
            self.assertGreater(r["ret"], ref["ret"])

    def test_5c_ranking_shows_the_yardsticks(self):
        s = self.s
        for period in ("live", "all", "1m"):
            for r in s.ranking(3000, period):
                v = s.vs[s.index(r["vid"])]
                self.assertIsNotNone(r["bench"])
                self.assertEqual(r["luck"] is None, luck.choice(v) is None)
                if r["luck"]:
                    self.assertLessEqual(*r["luck"])
        a, z = next(r for r in s.ranking(3000, "all") if r["vid"].startswith("zahlen"))["luck"]
        self.assertLess(a, z)

    def test_5c_own_values_count_from_the_day_they_were_added(self):
        s, old = self.s, self.s.cfg
        try:
            s.configure({"extra": [{"sym": "ABC.DE", "kind": "stock"}]})
            self.assertEqual(s.members()["ABC.DE"][0][0], day_of(self.now))
            since = s.cfg["extra"]
            self.assertFalse(s.configure({"extra": [{"sym": "ABC.DE", "kind": "stock"}]}))
            self.assertEqual(s.cfg["extra"], since)
        finally:
            s.cfg = old
            s.store.set("settings", old)

    def test_5d_articles_and_companies(self):
        s = self.s
        for v in s.variants():
            a = s.article(v.vid, 3000)
            self.assertTrue(a["idea"] and a["steps"] and a["good"] and a["bad"], v.vid)
            self.assertNotIn("None", json.dumps(a["steps"]), v.vid)
            json.dumps(a, allow_nan=False)
        json.dumps(s.company("SAP.DE", 3000, False), allow_nan=False)

    def test_5d_labs(self):
        d = self.s.labs(3000)
        self.assertGreater(len(d["firms"]), 3)
        self.assertEqual(sorted((x["points"] for x in d["firms"]), reverse=True), [x["points"] for x in d["firms"]])
        self.assertTrue(all(x["bots"] for x in d["methods"]))
        self.assertTrue(self.s.company("SAP.DE", 3000)["firm"])
        self.assertIsNone(self.s.company("EUNL.DE", 3000)["firm"])

    def test_5e_fine_curves_meet_the_hourly_ones(self):
        s, b = self.s, BUDGETS.index(3000)
        for end in (None, int(s.ts[-20])):
            z = len(s.ts) - 1 if end is None else len(s.ts) - 20
            start = int(s.ts[z - 60])
            rough = s.curves(["trend-50-200-5-alle"], 3000, start, end)
            s.feed.refresh_fine(list(s.info()), self.now)
            now = s.current()  # dabei kommen auch neue Einzelkurse
            for v in s.vs:
                c = s.curves([v.vid], 3000, start, end)
                x, y = np.array(c["x"]), np.array(c["vals"][0])
                self.assertEqual([k for k in rough["x"] if k <= 60], x[x <= 60].tolist(), "ohne 5-Minuten-Kurse muss das Raster gleich sein")
                self.assertGreater(len(x), 600)
                self.assertTrue((np.diff(x) >= 0).all() and (np.diff(c["ts"]) >= 0).all())
                full = np.isin(x, np.arange(61))
                self.assertEqual(full.sum(), 61)
                want = s.eq[s.index(v.vid), b, z - 60:z + 1]
                np.testing.assert_allclose(y[full], want, rtol=1e-5, err_msg=v.vid)
                # Zwischen den Schlüssen bleibt der Verlauf in einer sinnvollen Spanne
                self.assertLess(np.abs(np.diff(y) / y[:-1]).max(), 0.2, v.vid)
                if end is None:
                    self.assertAlmostEqual(y[-1], now[s.index(v.vid), b], places=2)

    def test_5f_fine_equity_follows_the_holdings(self):
        """Mitten in der Stunde zählt der echte Bestand zu diesem Zeitpunkt, nachgerechnet aus allen Trades."""
        s, b = self.s, BUDGETS.index(3000)
        s.feed.refresh_fine(list(s.info()), self.now)
        checked = 0
        for v in [x for x in s.vs if x.lev == 1 and x.tf == "h"][:4]:
            start = int(s.ts[-100])
            c = s.curves([v.vid], 3000, start)
            for ts, y in list(zip(c["ts"], c["vals"][0]))[1:-1:97]:
                cash, qty = 3000.0, {}
                for t, side, sym, q, px, fee in s.store.q("SELECT ts,side,sym,qty,px,fee FROM trades WHERE vid=? AND b=? AND ts<=? ORDER BY id", (v.vid, b, ts)):
                    k = 1 if side == "B" else -1
                    cash -= k * q * px + fee
                    qty[sym] = qty.get(sym, 0) + k * q
                bar = ts - ts % 3600
                price = lambda sym: (lambda p: p[0][0] + (p[0][1] - p[0][0]) * ((ts - bar) // 300 + 1) / (7 if local(bar).hour == 17 else 12))(
                    s.store.q("SELECT o, c FROM bars_h WHERE sym=? AND ts=?", (sym, bar)))
                self.assertAlmostEqual(y, cash + sum(q * price(k) for k, q in qty.items() if q > 1e-9), delta=0.05, msg=v.vid)
                checked += 1
        self.assertGreater(checked, 20)

    def test_7_web(self):
        srv = serve(self.s, "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"

        def call(path, data=None, **h):
            req = urllib.request.Request(base + path, data=None if data is None else json.dumps(data).encode(), headers=h)
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()
        js = {"Content-Type": "application/json"}
        for p in ("/", "/api/status", "/api/settings", "/api/overview?budget=2000", "/api/ranking", "/api/matrix", "/api/markets", "/api/ideas?budget=2000&lev=0", "/api/labs?budget=2000", "/api/ranking?metric=sweet&beat=1&risk=4", "/api/company?sym=SAP.DE",
                  "/api/overview?days=7", "/api/curve?vid=hold-EUNL.DE", "/api/price?sym=SAP.DE&days=7", "/api/price?sym=SAP.DE&days=92", "/api/price?sym=SAP.DE&days=100000"):
            self.assertEqual(call(p)[0], 200, p)
        self.assertEqual(call("/../store.py")[0], 404)
        self.assertEqual(call("/api/ranking?budget=7")[0], 400)
        self.assertEqual(call("/api/bot?vid=gibtsnicht")[0], 404)
        self.assertEqual(call("/api/settings", {"fee": 2})[0], 403)
        self.assertEqual(call("/api/settings", {"fee": 2}, Origin="http://boese.example", **js)[0], 403)
        self.assertEqual(call("/api/settings", {"fee": -2}, **js)[0], 400)
        self.assertEqual(json.loads(call("/api/settings", {"fee": 1}, **js)[1]), {"ok": True, "rebuild": False})
        https = {"Origin": "https://server.netz.ts.net:8443", "X-Forwarded-Host": "server.netz.ts.net:8443", **js}
        phone = Phone()
        self.assertEqual(call("/api/push-test", {}, **js)[0], 400)
        self.assertEqual(call("/api/push-device", {"on": True, "sub": phone.sub}, **https)[0], 200)
        self.assertEqual(call("/api/push-device", {"on": True, "sub": {"endpoint": "https://boese.example"}}, **js)[0], 400)
        text = call("/api/settings")[1].decode()
        self.assertEqual(json.loads(text)["push_devices"], 1)
        self.assertNotIn("PRIVATE KEY", text)
        self.assertEqual(call("/api/push-device", {"on": False, "endpoint": phone.sub["endpoint"]}, **js)[0], 200)
        self.assertEqual(self.s.push.devices(), [])
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    unittest.main()
