"""Mitteilungen über ntfy: kommt ohne HTTPS und ohne eigene Domain aufs iPhone."""
import json
import urllib.parse
import urllib.request


def valid(url):
    u = urllib.parse.urlsplit(url)
    return u.scheme in ("http", "https") and bool(u.netloc) and len(u.path.strip("/")) >= 6 and "/" not in u.path.strip("/")


def send(url, title, text):
    u = urllib.parse.urlsplit(url)
    body = json.dumps({"topic": u.path.strip("/"), "title": title, "message": text}).encode()
    req = urllib.request.Request(f"{u.scheme}://{u.netloc}", data=body,
                                 headers={"Content-Type": "application/json", "User-Agent": "sim-broker"})
    with urllib.request.urlopen(req, timeout=10):
        pass
