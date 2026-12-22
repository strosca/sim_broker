#!/usr/bin/env bash
# Holt die neueste Version und startet neu. Startet sie nicht, läuft die alte weiter.
set -euo pipefail
. "$(cd "$(dirname "$0")" && pwd)/deploy.sh"
need_root
[ -f "$CONF" ] || fail "Sim-Broker ist noch nicht installiert: sudo bash install.sh"

if [ "${1:-}" != "--pulled" ]; then
  if [ -d "$SRC/.git" ]; then
    owner="$(stat -c %U "$SRC")"
    say "Hole die neueste Version"
    runuser -u "$owner" -- git -C "$SRC" pull --ff-only || fail "git pull ist fehlgeschlagen, es wurde nichts verändert."
  fi
  exec bash "$SRC/update.sh" --pulled   # mit dem frisch geholten Skript weitermachen
fi

packages
copy_app
write_unit
start_or_roll_back
say "Aktualisiert auf $(git -c safe.directory="$SRC" -C "$SRC" log -1 --format='%h vom %cd' --date=format:'%d.%m.%Y' 2>/dev/null || echo 'die lokale Version'): $(address)"
