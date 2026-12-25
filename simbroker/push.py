"""Mitteilungen aufs Handy über Web Push: direkt vom Server an den Dienst des Browsers, ohne weitere App.

Der Inhalt ist verschlüsselt (RFC 8291), nur das angemeldete Gerät kann ihn lesen. Der Server weist
sich mit einem eigenen Schlüssel aus (VAPID, RFC 8292), der in der Datenbank liegt.
"""
import base64
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

log = logging.getLogger("push")
# Nur an echte Push-Dienste senden, sonst ließe sich der Server zu beliebigen Adressen schicken
SERVICES = (".push.apple.com", "fcm.googleapis.com", ".push.services.mozilla.com", ".notify.windows.com")
CONTACT = "mailto:sim-broker@example.com"  # Pflichtangabe, bewusst ohne persönliche Daten
KEEP = 86400            # so lange hebt der Dienst eine Mitteilung auf, wenn das Handy aus ist
PAUSES = (5, 30, 120)   # Sekunden bis zum nächsten Versuch, wenn der Dienst nicht antwortet
MAX_DEVICES = 20
CURVE = ec.SECP256R1()


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def raw(public):
    return public.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def derive(secret, salt, info, n):
    return HKDF(hashes.SHA256(), n, salt, info).derive(secret)


def encrypt(data, p256dh, auth):
    """Inhalt für ein Gerät verschlüsseln, Format aes128gcm in einem einzigen Block."""
    theirs, mine, salt = unb64(p256dh), ec.generate_private_key(CURVE), os.urandom(16)
    own = raw(mine.public_key())
    shared = mine.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(CURVE, theirs))
    ikm = derive(shared, unb64(auth), b"WebPush: info\0" + theirs + own, 32)
    key = derive(ikm, salt, b"Content-Encoding: aes128gcm\0", 16)
    nonce = derive(ikm, salt, b"Content-Encoding: nonce\0", 12)
    return salt + (4096).to_bytes(4, "big") + bytes([len(own)]) + own + AESGCM(key).encrypt(nonce, data + b"\2", None)


def check(sub):
    """Anmeldung eines Geräts prüfen und auf das Nötige kürzen."""
    try:
        url, p256dh, auth = str(sub["endpoint"]), str(sub["keys"]["p256dh"]), str(sub["keys"]["auth"])
        u = urlsplit(url)
        host = u.hostname or ""
        good = u.scheme == "https" and u.port in (None, 443) and len(url) < 2000 and any(
            host.endswith(s) if s[0] == "." else host == s for s in SERVICES)
        ec.EllipticCurvePublicKey.from_encoded_point(CURVE, unb64(p256dh))
        good = good and len(unb64(auth)) == 16
    except (KeyError, TypeError, ValueError):
        good = False
    if not good:
        raise ValueError("Diese Anmeldung für Mitteilungen ist ungültig")
    return {"endpoint": url, "p256dh": p256dh, "auth": auth}


class Push:
    def __init__(self, store):
        self.store, self.lock, self.tokens = store, threading.RLock(), {}
        pem = store.get("push_key")
        if not pem:
            pem = ec.generate_private_key(CURVE).private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
            store.set("push_key", pem)
        self.private = serialization.load_pem_private_key(pem.encode(), None)
        self.key = b64(raw(self.private.public_key()))

    def devices(self):
        return self.store.get("push_devices", [])

    def add(self, sub):
        d = check(sub)
        with self.lock:
            rest = [x for x in self.devices() if x["endpoint"] != d["endpoint"]]
            self.store.set("push_devices", (rest + [d])[-MAX_DEVICES:])

    def remove(self, endpoint):
        with self.lock:
            self.store.set("push_devices", [x for x in self.devices() if x["endpoint"] != endpoint])

    def token(self, url):
        """Ausweis für einen Push-Dienst. Apple möchte ihn höchstens einmal je Stunde erneuert haben."""
        u = urlsplit(url)
        aud, now = f"{u.scheme}://{u.netloc}", int(time.time())
        with self.lock:
            text, until = self.tokens.get(aud, ("", 0))
            if until - now < 3600:
                until = now + 12 * 3600
                part = lambda x: b64(json.dumps(x, separators=(",", ":")).encode())
                text = part({"typ": "JWT", "alg": "ES256"}) + "." + part({"aud": aud, "exp": until, "sub": CONTACT})
                r, s = decode_dss_signature(self.private.sign(text.encode(), ec.ECDSA(hashes.SHA256())))
                text += "." + b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
                self.tokens[aud] = (text, until)
        return text

    def post(self, device, message):
        body = encrypt(json.dumps(message, ensure_ascii=False).encode(), device["p256dh"], device["auth"])
        req = urllib.request.Request(device["endpoint"], data=body, headers={
            "Authorization": f"vapid t={self.token(device['endpoint'])}, k={self.key}", "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream", "TTL": str(KEEP), "Urgency": "high", "User-Agent": "sim-broker"})
        with urllib.request.urlopen(req, timeout=15):
            pass

    def deliver(self, device, message, pauses=()):
        """Eine Mitteilung an ein Gerät. Liefert None oder den Grund, warum es nicht ging."""
        for pause in (*pauses, None):
            try:
                self.post(device, message)
                return None
            except urllib.error.HTTPError as e:
                why = f"{e.code} {e.read(300).decode(errors='replace')}".strip()
                if e.code in (404, 410):  # abgemeldet oder App gelöscht
                    self.remove(device["endpoint"])
                    return "Das Gerät ist nicht mehr angemeldet"
                if e.code != 429 and e.code < 500:
                    break
            except OSError as e:
                why = str(e)
            if pause:
                time.sleep(pause)
        log.warning("Mitteilung fehlgeschlagen: %s", why)
        return why

    def send(self, messages, pauses=()):
        return [self.deliver(d, m, pauses) for d in self.devices() for m in messages]

    def later(self, messages):
        """Im Hintergrund senden, damit die Bots nicht auf das Internet warten."""
        if messages and self.devices():
            threading.Thread(target=self.send, args=(messages, PAUSES), daemon=True, name="push").start()
