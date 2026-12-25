"""Webserver fürs Heimnetz: statische Dateien und JSON-Schnittstelle."""
import gzip
import ipaddress
import json
import logging
import mimetypes
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .market import market_open
from .strategies import FAMILIES
from .universe import BUDGETS, REGION, UNIVERSE

log = logging.getLogger("web")
STATIC = Path(__file__).parent / "static"
TAILNET = ipaddress.ip_network("100.64.0.0/10")
PERIODS = ("all", "live", "1d", "1w", "1m", "3m", "6m")


def at_home(ip):
    a = ipaddress.ip_address(ip)
    return a.is_private or a.is_loopback or a in TAILNET


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "SimBroker"
    timeout = 30
    svc = None

    def log_message(self, *_):
        pass

    def reply(self, code, body, ctype="application/json", cache="no-store"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(code)
        if len(body) > 1000 and "gzip" in self.headers.get("Accept-Encoding", "") and not ctype.startswith("image/png"):
            body = gzip.compress(body, 5)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")
        self.end_headers()
        self.wfile.write(body)

    def handle_safely(self, fn):
        try:
            if not at_home(self.client_address[0]):
                return self.reply(403, {"error": "Nur im Heimnetz erreichbar"})
            fn()
        except (KeyError, IndexError):
            self.reply(404, {"error": "Nicht gefunden"})
        except ValueError as e:
            self.reply(400, {"error": str(e)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception:
            log.exception("Anfrage %s", self.path)
            self.reply(500, {"error": "Interner Fehler, Details stehen im Protokoll"})

    def do_GET(self):
        self.handle_safely(self.get)

    def do_POST(self):
        self.handle_safely(self.post)

    def get(self):
        u = urlsplit(self.path)
        if not u.path.startswith("/api/"):
            return self.static(u.path)
        a, s = {k: v[0] for k, v in parse_qs(u.query).items()}, self.svc
        what = u.path[5:]
        if what == "status":
            return self.reply(200, {**s.status, "ready": s.m is not None, "open": market_open(time.time()), "version": s.version,
                                    "asof": max([int(s.ts[-1]) + 3600 if len(s.ts) else 0] + [t for _, t in s.feed.quotes.values()]) if s.store else 0})
        if s.store is None:
            return self.reply(503, {"error": s.status["text"]})
        if what == "settings":
            return self.reply(200, self.settings())
        if what == "logo":  # ohne Sperre, denn beides wartet auf das Internet
            found = s.about.logo(a["sym"])
            return self.reply(200, *found, "max-age=604800") if found else self.reply(404, {"error": "Kein Logo"})
        if what == "news":
            name = s.names()[a["sym"]]
            return self.reply(200, s.about.news(a["sym"], name))
        with s.lock:
            if s.m is None:
                return self.reply(503, {"error": s.status["text"]})
            budget = int(a.get("budget", 10000))
            lev = a.get("lev", "1") == "1"
            period = a.get("period", "live")
            metric = a.get("metric", "ret")
            if budget not in BUDGETS or period not in PERIODS or metric not in ("ret", "sharpe", "adjusted", "sweet"):
                raise ValueError("Ungültiger Filter")
            if what == "overview":
                out = s.overview(budget, lev, int(a["days"]) if a.get("days") else None)
            elif what == "ideas":
                out = s.ideas(budget, lev)
            elif what == "labs":
                out = s.labs(budget, lev)
            elif what == "ranking":
                out = s.ranking(budget, period, metric, lev, a.get("cat") or None, 5 if a.get("cmp") == "5" else 1,
                                int(a.get("risk", 7)), a.get("beat") == "1")
            elif what == "matrix":
                out = s.matrix(lev, period, metric)
            elif what == "bot":
                out = s.detail(a["vid"], budget, lev)
            elif what == "trades":
                out = s.trades(a["vid"], budget, max(0, int(a.get("offset", 0))), start=int(a.get("from", 0)), end=int(a["to"]) if a.get("to") else None)
            elif what == "period":
                out = s.period(a["vid"], budget, int(a.get("from", 0)), int(a["to"]) if a.get("to") else None)
            elif what == "curve":
                out = s.curve(a["vid"], budget, int(a.get("from", 0)), int(a["to"]) if a.get("to") else None)
            elif what == "price":
                out = s.price(a["sym"], int(a.get("days", 183)))
            elif what == "article":
                out = s.article(a["vid"], budget)
            elif what == "company":
                out = s.company(a["sym"], budget, lev)
            elif what == "markets":
                out = s.markets()
            else:
                raise KeyError(what)
        self.reply(200, out)

    def settings(self):
        s = self.svc
        bots = {v.vid: v for v in s.variants()}
        chosen = s.cfg["alerts"] + [[f, None] for f in s.cfg["favs"] if all(f != a for a, _ in s.cfg["alerts"])]
        return {**s.cfg, "push_key": s.push.key, "push_devices": len(s.push.devices()),
                "alerts": [{"vid": f, "budget": b, "name": bots[f].title(s.names()), "lev": bots[f].lev} for f, b in chosen if f in bots and bots[f].cat != "Vergleich"], "budgets": BUDGETS, "storage": s.storage(), "errors": s.feed.errors,
                "universe": [{"sym": x, "name": n, "kind": k, "region": REGION[x], "title": s.feed.titles.get(x, "")} for x, n, k, _ in UNIVERSE],
                "families": {k: {"name": f["name"], "desc": f["desc"], "params": {p: {"label": l, "rule": r} for p, (l, r) in f["params"].items()}}
                             for k, f in FAMILIES.items()},
                "custom": [{"vid": v.vid, "name": v.title(s.names()), "lev": v.lev} for v in bots.values() if v.custom],
                "live_since": (s.store.get("cursor") or {}).get("ts"), "start": s.store.get("start")}

    def post(self):
        # Fremde Webseiten im Browser dürfen hier nichts auslösen
        origin = self.headers.get("Origin")
        # Hinter HTTPS steht ein Vermittler wie tailscale serve davor. X-Forwarded-Host kann eine fremde Seite nicht ohne Erlaubnis setzen.
        hosts = (self.headers.get("Host"), self.headers.get("X-Forwarded-Host"))
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json" or (origin and urlsplit(origin).netloc not in hosts):
            self.close_connection = True
            return self.reply(403, {"error": "Abgelehnt"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            self.close_connection = True
            return self.reply(413, {"error": "Zu groß"})
        d, s = json.loads(self.rfile.read(n) or b"{}"), self.svc
        if not isinstance(d, dict):
            raise ValueError("Ungültige Anfrage")
        if s.store is None:
            return self.reply(503, {"error": s.status["text"]})
        what, out = self.path[5:], {"ok": True}
        if what == "settings":
            out["rebuild"] = s.configure(d)
        elif what == "rebuild":
            s.later(s.rebuild)
            s.say("signals", "Rechnet neu", 0)
        elif what == "push-test":
            failed = s.push.send([{"title": "Sim-Broker", "body": "Mitteilungen funktionieren."}])
            if not failed:
                raise ValueError("Noch kein Gerät angemeldet")
            if all(failed):
                raise ValueError(f"Senden fehlgeschlagen: {failed[0]}")
        elif what == "push-device":
            if d["on"]:
                s.push.add(d["sub"])
            else:
                s.push.remove(str(d["endpoint"]))
        elif what == "alert":
            s.alert(str(d["vid"]), int(d["budget"]), bool(d["on"]))
        elif what == "storage":
            s.move(str(d.get("path", "")).strip())
            out["storage"] = s.storage()
        elif what == "variant":
            out["vid"] = s.add_variant(str(d["family"]), dict(d["params"]), int(d.get("lev", 1)))
        elif what == "variant-delete":
            s.drop_variant(str(d["vid"]))
        elif what == "favorite":
            s.favorite(str(d["vid"]), bool(d["on"]))
        elif what in ("pause", "reset"):
            if s.m is None:
                return self.reply(503, {"error": s.status["text"]})
            if what == "pause":
                s.pause(str(d["vid"]), int(d["budget"]), bool(d["on"]))
            else:
                s.reset(str(d["vid"]), int(d["budget"]))
        else:
            raise KeyError(what)
        self.reply(200, out)

    def static(self, path):
        f = (STATIC / path.lstrip("/")).resolve() if path != "/" else STATIC / "index.html"
        if not f.is_relative_to(STATIC.resolve()) or not f.is_file():
            return self.reply(404, {"error": "Nicht gefunden"})
        ctype = {".webmanifest": "application/manifest+json", ".js": "text/javascript"}.get(f.suffix) or mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ctype.startswith("text/"):
            ctype += "; charset=utf-8"
        self.reply(200, f.read_bytes(), ctype, "no-cache")


def serve(svc, host, port):
    handler = type("H", (Handler,), {"svc": svc})
    srv = ThreadingHTTPServer((host, port), handler)
    srv.daemon_threads = True
    return srv
