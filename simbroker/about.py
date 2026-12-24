"""Logos und Nachrichten zu einzelnen Werten. Beides ist Beiwerk: fällt es aus, fehlt es einfach."""
import json
import logging
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .company import ABOUT
from .market import UA

log = logging.getLogger("about")
LOGO = "https://www.google.com/s2/favicons?sz=128&domain="
NEWS = "https://query2.finance.yahoo.com/v1/finance/search?"
DAY = 86400
# Nur Redaktionen und Nachrichtenagenturen, keine Pressemitteilungen, Kauftipps oder Werbung
SOURCES = {"dpa-AFX", "Reuters", "Euronews", "Handelsblatt", "WirtschaftsWoche", "manager magazin"}
# Hier liefert die eigentliche Seite kein oder nur ein winziges Bild
ICONS = {"abc.xyz": "google.com", "amd.com": "ir.amd.com", "conocophillips.com": "www.conocophillips.com", "costco.com": "costco.co.uk",
         "deere.com": "shop.deere.com", "dhl.com": "dhl.de", "exxonmobil.com": "exxon.com", "intesasanpaolo.com": "group.intesasanpaolo.com",
         "mtu.de": "aeroreport.de", "paloaltonetworks.com": "www.paloaltonetworks.com", "statestreet.com": "careers.statestreet.com", "totalenergies.com": "totalenergies.fr", "unitedhealthgroup.com": "uhc.com", "vaneck.com": "vaneck.eu"}
KINDS = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF8": "image/gif", b"\x00\x00\x01\x00": "image/x-icon", b"RIFF": "image/webp"}


def get(url, limit=400_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read(limit)


def picture(blob):
    """Bildtyp am Inhalt erkennen. Alles andere und unscharfe Winzlinge ablehnen, dann erscheinen Initialen."""
    if blob.startswith(b"\x89PNG") and (len(blob) < 24 or struct.unpack(">I", blob[16:20])[0] < 32):
        return None
    return next((kind for head, kind in KINDS.items() if blob.startswith(head)), None)


def relevant(items, name, now):
    """Nur aktuelle Meldungen, die den Namen im Titel tragen. Wiederholungen fallen weg."""
    short = name.lower().replace("-", " ").split()
    words = [w for w in short if len(w) > 2 and w not in ("group", "etf", "the", "deutsche", "general", "american")][:1] or short[:1]
    if name.split()[0] in ("Deutsche", "General", "American"):  # sonst trifft jede Deutsche Bank auch die Telekom
        words = [name.lower().replace("-", " ")]
    out, seen = [], set()
    for x in sorted(items, key=lambda x: -x.get("providerPublishTime", 0)):
        title, link = str(x.get("title", "")), str(x.get("link", ""))
        plain = title.lower().replace("-", " ")
        key = plain.replace("wdh/", "").replace("roundup", "").strip(" :/0123456789")
        if x.get("publisher") not in SOURCES or not link.startswith("https://") or key in seen:
            continue
        if now - x.get("providerPublishTime", 0) > 45 * DAY or not all(w in plain for w in words):
            continue
        seen.add(key)
        out.append({"title": title, "source": x["publisher"], "ts": int(x["providerPublishTime"]), "link": link})
    return out[:6]


class About:
    def __init__(self, store, fetch=get):
        self.s, self.fetch = store, fetch
        self.gate = threading.Semaphore(3)
        if store.get("icons") != repr(sorted(ICONS.items())):  # nach neuen Ersatzadressen die Fehlschläge gleich noch einmal versuchen
            store.q("DELETE FROM logos WHERE kind=''")
            store.set("icons", repr(sorted(ICONS.items())))

    def logo(self, sym):
        """(Bild, Typ) oder None. Einmal geladen, bleibt das Logo in der Datenbank."""
        if sym not in ABOUT:
            return None
        row = self.s.q("SELECT ts, kind, blob FROM logos WHERE sym=?", (sym,))
        if row and picture(row[0][2]):
            return row[0][2], row[0][1]
        if row and not row[0][1] and time.time() - row[0][0] < 7 * DAY:
            return None
        lost = False  # ohne Netz schon nach einer Stunde wieder versuchen, nicht erst nach einer Woche
        with self.gate:
            try:
                site = ABOUT[sym][0]
                blob = self.fetch(LOGO + urllib.parse.quote(ICONS.get(site, site)))
            except (OSError, ValueError) as e:
                log.info("Logo %s: %s", sym, e)
                blob, lost = b"", not isinstance(e, urllib.error.HTTPError)
        kind = picture(blob)
        self.s.q("INSERT OR REPLACE INTO logos VALUES(?,?,?,?)", (sym, int(time.time()) - lost * (7 * DAY - 3600), kind or "", blob if kind else b""))
        return (blob, kind) if kind else None

    def news(self, sym, name):
        key, now = "news-" + sym, time.time()
        old = self.s.get(key)
        if old and now - old["ts"] < 3600:
            return old["items"]
        try:
            with self.gate:
                q = urllib.parse.urlencode({"q": name, "newsCount": 20, "quotesCount": 0, "lang": "de-DE", "region": "DE"})
                items = relevant(json.loads(self.fetch(NEWS + q)).get("news") or [], name, now)
        except (OSError, ValueError) as e:
            log.info("Nachrichten %s: %s", sym, e)
            return old["items"] if old else []
        self.s.set(key, {"ts": now, "items": items})
        return items
