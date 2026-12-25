#!/usr/bin/env bash
# Macht Sim-Broker zusätzlich über HTTPS erreichbar, nur im eigenen Tailscale-Netz.
# Mitteilungen aufs Handy brauchen das. Nochmaliges Ausführen schadet nicht.
set -euo pipefail
. "$(cd "$(dirname "$0")" && pwd)/deploy.sh"
need_root
[ -f "$CONF" ] || fail "Sim-Broker ist noch nicht installiert: sudo bash install.sh"

box=""
if ! command -v tailscale >/dev/null && command -v docker >/dev/null; then  # Tailscale als Container
  box="$(docker ps --format '{{.Names}} {{.Image}}' | awk '$2 ~ /tailscale\/tailscale/ {print $1; exit}')"
fi
ts() { if [ -n "$box" ]; then docker exec "$box" tailscale "$@"; else tailscale "$@"; fi; }
[ -n "$box" ] || command -v tailscale >/dev/null || fail "Kein Tailscale gefunden, weder installiert noch als laufender Container. Installieren: https://tailscale.com/download/linux, danach: sudo tailscale up"
ts status >/dev/null 2>&1 || fail "Tailscale ist nicht verbunden. Einmal ausführen: sudo ${box:+docker exec $box }tailscale up"

host=127.0.0.1
if [ -n "$box" ]; then
  say "Tailscale läuft im Container $box"
  # Ohne eigenes Netz erreicht der Container den Server unter 127.0.0.1, sonst über das Gateway oder die Adresse im Heimnetz
  host=""
  for ip in 127.0.0.1 $(docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}} {{end}}' "$box") $(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p'); do
    if docker exec "$box" wget -q -T 5 -O /dev/null "http://$ip:$(port)/api/status" 2>/dev/null; then host="$ip"; break; fi
  done
  [ -n "$host" ] || fail "Der Container $box erreicht Sim-Broker auf Port $(port) nicht. Es wurde nichts verändert."
  if docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$box" | grep -q '^TS_SERVE_CONFIG=.'; then
    echo "Hinweis: Der Container lädt seine Freigaben aus einer Datei (TS_SERVE_CONFIG). Nach einem Neustart des Containers dieses Skript noch einmal ausführen."
  fi
fi
target="http://$host:$(port)"
# Schon eingerichteten Port behalten, sonst einen nehmen, den weder Tailscale noch ein anderer Dienst nutzt
https="$(ts serve status --json | python3 -I -c '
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
ts serve --bg --https="$https" "$target" || fail "Tailscale hat die Freigabe abgelehnt, der Grund steht oben."
name="$(ts status --json | python3 -I -c 'import json, sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
say "Fertig: https://$name:$https"
echo "iPhone: Adresse in Safari öffnen, Teilen, Zum Home-Bildschirm. Von dort öffnen und in den Einstellungen Mitteilungen einschalten."
