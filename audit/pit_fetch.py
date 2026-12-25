import snapshot
from simbroker import market
from pit import EXTRA
market.HOME.update({s: h for s, (_, h) in EXTRA.items()})
snapshot.fetch([(s, "stock") for s in EXTRA], ("1h", "1d", "rep"))
from lib import raw
for s, (n, _) in EXTRA.items():
    d = raw(s, "1d")
    print(s, n, "->", d["error"] if "error" in d else (d["chart"]["result"][0]["meta"].get("longName"), d["chart"]["result"][0]["meta"].get("currency"), len(d["chart"]["result"][0].get("timestamp") or [])))
