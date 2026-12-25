"""Lädt alle Yahoo-Daten genau einmal als Rohantwort nach audit/data/raw. Vorhandene Dateien werden nie neu geladen."""
import gzip, json, sys, time, urllib.parse
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from simbroker import market
from simbroker.universe import UNIVERSE

RAW = HERE / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)


def name(sym, kind):
    return RAW / f"{urllib.parse.quote(sym)}.{kind}.json.gz"


def grab(y, sym, kind, call):
    f = name(sym, kind)
    if f.exists():
        return
    try:
        doc = call()
    except market.Refused:
        raise
    except Exception as e:
        doc = {"error": str(e)}
        print(sym, kind, e, flush=True)
    f.write_bytes(gzip.compress(json.dumps(doc).encode()))


def fetch(syms, kinds, pause=1.0):
    y, raw = market.Yahoo(pause=pause), lambda d: d
    now = int(time.time())
    for sym, art in syms:
        if "1h" in kinds:
            grab(y, sym, "1h", lambda: y.get("/v8/finance/chart/", sym, raw, {"interval": "1h", "period1": now - 725 * 86400, "period2": now + 86400, "events": "div,splits"}))
        if "1d" in kinds:
            grab(y, sym, "1d", lambda: y.get("/v8/finance/chart/", sym, raw, {"interval": "1d", "period1": now - 5 * 365 * 86400, "period2": now + 86400, "events": "div,splits"}))
        if "rep" in kinds and art == "stock":
            grab(y, sym, "rep", lambda: y.get("/ws/fundamentals-timeseries/v1/finance/timeseries/", market.HOME.get(sym, sym), raw,
                                             {"type": ",".join("annual" + x for x in market.FIGURES), "period1": 1262304000, "period2": now}))


if __name__ == "__main__":
    f = HERE / "data" / "SNAPSHOT.json"
    if not f.exists():
        f.write_text(json.dumps({"start": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "ts": int(time.time())}))
    fetch([(u[0], u[2]) for u in UNIVERSE], ("1h", "1d", "rep"))
    print("fertig", len(list(RAW.iterdir())))
