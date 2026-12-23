import argparse
import logging
import os
import threading

from .market import Yahoo
from .service import Service
from .web import serve


def check():
    try:
        bars, _, _, quote, cur, _ = Yahoo().chart("SAP.DE", "1h", 30)
        print(f"Kurse kommen an: {len(bars)} Stundenkerzen, SAP zuletzt {quote[0]:.2f} {cur}")
    except Exception as e:
        raise SystemExit(f"Keine Kurse: {e}")


def main():
    p = argparse.ArgumentParser(prog="simbroker")
    p.add_argument("--data", default=os.environ.get("SIMBROKER_DATA", "data"))
    p.add_argument("--host", default=os.environ.get("SIMBROKER_HOST", "0.0.0.0"))
    p.add_argument("--port", type=int, default=int(os.environ.get("SIMBROKER_PORT", 8420)))
    p.add_argument("--check", action="store_true", help="nur prüfen, ob echte Kurse ankommen")
    a = p.parse_args()
    if a.check:
        return check()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    svc = Service(a.data)
    srv = serve(svc, a.host, a.port)
    threading.Thread(target=svc.run, daemon=True, name="engine").start()
    logging.info("Sim-Broker läuft auf Port %d", a.port)
    srv.serve_forever()


if __name__ == "__main__":
    main()
