#!/usr/bin/env bash
# Installiert Sim-Broker als Dienst. Nochmaliges Ausführen repariert, Daten bleiben erhalten.
# Anderer Port: sudo PORT=9000 bash install.sh
set -euo pipefail
. "$(cd "$(dirname "$0")" && pwd)/deploy.sh"
need_root
packages

if [ ! -f "$CONF" ]; then
  want="${PORT:-8420}"
  case "$want" in *[!0-9]*|'') fail "Ungültiger Port: $want";; esac
  while ss -Hltn "sport = :$want" | grep -q .; do
    [ -z "${PORT:-}" ] || fail "Port $want ist schon belegt."
    want=$((want + 1))
  done
  printf 'SIMBROKER_PORT=%s\nSIMBROKER_HOST=0.0.0.0\n' "$want" > "$CONF"
elif [ -n "${PORT:-}" ]; then
  case "$PORT" in *[!0-9]*) fail "Ungültiger Port: $PORT";; esac
  sed -i "s/^SIMBROKER_PORT=.*/SIMBROKER_PORT=$PORT/" "$CONF"
fi

id sim-broker >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin sim-broker
install -d -m 750 -o sim-broker -g sim-broker "$DATA"
copy_app
write_unit
start_or_roll_back

say "Sim-Broker läuft: $(address)"
echo "Beim ersten Start lädt er echte Kurse und rechnet alle Bots zurück. Das dauert ein paar Minuten."
echo "iPhone: Adresse in Safari öffnen, Teilen, Zum Home-Bildschirm."
