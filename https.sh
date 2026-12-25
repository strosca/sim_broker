#!/usr/bin/env bash
# Macht Sim-Broker zusätzlich über HTTPS erreichbar, nur im eigenen Tailscale-Netz.
# Mitteilungen aufs Handy brauchen das. Nochmaliges Ausführen schadet nicht.
set -euo pipefail
. "$(cd "$(dirname "$0")" && pwd)/deploy.sh"
need_root
[ -f "$CONF" ] || fail "Sim-Broker ist noch nicht installiert: sudo bash install.sh"
command -v tailscale >/dev/null || fail "Tailscale fehlt auf dem Server. Installieren: https://tailscale.com/download/linux, danach: sudo tailscale up"
tailscale status >/dev/null 2>&1 || fail "Tailscale ist nicht verbunden. Einmal ausführen: sudo tailscale up"

target="http://127.0.0.1:$(port)"
# Schon eingerichteten Port behalten, sonst einen nehmen, den weder Tailscale noch ein anderer Dienst nutzt
https="$(tailscale serve status --json | python3 -I -c '
import json, subprocess, sys
cfg = json.loads(sys.stdin.read() or "{}") or {}
web = cfg.get("Web") or {}
for host, x in web.items():
    if ((x.get("Handlers") or {}).get("/") or {}).get("Proxy") == sys.argv[1]:
        sys.exit(print(host.rsplit(":", 1)[1]))
used = set(cfg.get("TCP") or {}) | {h.rsplit(":", 1)[1] for h in web}
used |= {l.split()[3].rsplit(":", 1)[1] for l in subprocess.check_output(["ss", "-Hltn"], text=True).splitlines()}
print(next(p for p in range(8443, 8500) if str(p) not in used))
' "$target")"

say "Richte HTTPS ein. Zeigt Tailscale einen Link, öffne ihn einmal und erlaube HTTPS."
tailscale serve --bg --https="$https" "$target"
name="$(tailscale status --json | python3 -I -c 'import json, sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
say "Fertig: https://$name:$https"
echo "iPhone: Adresse in Safari öffnen, Teilen, Zum Home-Bildschirm. Von dort öffnen und in den Einstellungen Mitteilungen einschalten."
