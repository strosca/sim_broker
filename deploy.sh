# Gemeinsame Schritte für install.sh und update.sh. Wird eingebunden, nicht direkt gestartet.
APP=/opt/sim-broker
DATA=/var/lib/sim-broker
CONF=/etc/sim-broker.conf
UNIT=/etc/systemd/system/sim-broker.service
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

say()  { printf '\033[1m%s\033[0m\n' "$*"; }
fail() { printf '\033[31m%s\033[0m\n' "$*" >&2; exit 1; }

need_root() {
  [ "$(id -u)" = 0 ] || fail "Bitte mit sudo starten: sudo bash $(basename "$0")"
  command -v apt-get >/dev/null && command -v systemctl >/dev/null || fail "Das Skript ist für Debian mit systemd gedacht."
}

port() { sed -n 's/^SIMBROKER_PORT=//p' "$CONF" 2>/dev/null; }

packages() {
  local missing=()
  for p in python3 python3-numpy python3-cryptography tzdata ca-certificates git iproute2; do
    dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q 'ok installed' || missing+=("$p")
  done
  if [ ${#missing[@]} -gt 0 ]; then
    say "Installiere ${missing[*]}"
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${missing[@]}" >/dev/null
  fi
}

copy_app() {
  install -d -m 755 "$APP"
  rm -rf "$APP/new"
  install -d -m 755 "$APP/new"
  cp -r "$SRC/simbroker" "$APP/new/"
  find "$APP/new" -name __pycache__ -type d -prune -exec rm -rf {} +
  chown -R root:root "$APP/new"
  chmod -R u=rwX,go=rX "$APP/new"
  rm -rf "$APP/old"
  [ -d "$APP/app" ] && mv "$APP/app" "$APP/old"
  mv "$APP/new" "$APP/app"
}

write_unit() {
  cat > "$UNIT" <<UNITFILE
[Unit]
Description=Sim-Broker, virtuelle Boerse mit Trading-Bots
After=network-online.target local-fs.target
Wants=network-online.target

[Service]
User=sim-broker
Group=sim-broker
EnvironmentFile=$CONF
Environment=SIMBROKER_DATA=$DATA PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
WorkingDirectory=$APP/app
ExecStart=/usr/bin/python3 -m simbroker
Restart=always
RestartSec=5
# Plex und Webserver haben Vorrang
Nice=10
CPUWeight=40
MemoryMax=3G
NoNewPrivileges=yes
# "full" statt "strict", damit die Daten auf eine externe Platte umziehen koennen
ProtectSystem=full
ProtectHome=read-only
PrivateTmp=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes

[Install]
WantedBy=multi-user.target
UNITFILE
  systemctl daemon-reload
}

healthy() {
  local p; p="$(port)"
  for _ in $(seq 30); do
    python3 -I - "$p" 2>/dev/null <<'PY' && return 0
import sys, urllib.request
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
op.open(f"http://127.0.0.1:{sys.argv[1]}/api/status", timeout=3).read()
PY
    sleep 1
  done
  return 1
}

start_or_roll_back() {
  systemctl enable -q sim-broker
  systemctl restart sim-broker
  if healthy; then rm -rf "$APP/old"; return; fi
  journalctl -u sim-broker -n 25 --no-pager >&2 || true
  if [ -d "$APP/old" ]; then
    rm -rf "$APP/app"; mv "$APP/old" "$APP/app"
    systemctl restart sim-broker
    fail "Die neue Version startet nicht. Die vorherige läuft wieder, das Protokoll steht oben."
  fi
  fail "Der Dienst startet nicht, das Protokoll steht oben."
}

address() {
  local ip; ip="$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p')"
  echo "http://${ip:-$(hostname)}:$(port)"
}
