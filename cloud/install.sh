#!/usr/bin/env bash
# Run from a checked-out release on a fresh Ubuntu ECS machine.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID == 0 && -d /run/systemd/system ]] || { echo "Run as root on Ubuntu with systemd"; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y --no-install-recommends gcc make libc6-dev libsqlite3-dev python3 mosquitto mosquitto-clients curl iproute2
systemctl enable --now mosquitto
if ss -H -lnt 'sport = :1883' | awk '$4 !~ /^(127\.0\.0\.1|\[::1\]):1883$/ {bad=1} END {exit !bad}'; then
    echo "Unexpected nonlocal broker. Check existing Mosquitto configuration."
    exit 1
fi
account=dorm-esp
home=/var/lib/dorm-esp
if ! id "$account" >/dev/null 2>&1; then
    useradd --system --user-group --home-dir "$home" --shell /usr/sbin/nologin "$account"
fi
[[ $(getent passwd "$account" | cut -d: -f6) == "$home" ]] || exit 1
install -d -m 0700 -o "$account" -g "$account" "$home"
dest=$(mktemp -d /opt/dorm-esp.XXXXXXXX)
chmod 0755 "$dest"
install -m 0644 gateway/{Makefile,main.c,storage.h,server.py,control.py,sync.py,monitor.py,nodes.py,discovery.py,index.html} cloud/publish.py "$dest/"
make -C "$dest" gateway
python3 -m compileall -q "$dest"
make_unit() {
    local name=$1 program=$2
    cat >"/etc/systemd/system/$name.service" <<EOF
[Unit]
Description=ESP8266 dorm demo ($name)
After=network.target mosquitto.service

[Service]
User=$account
WorkingDirectory=$dest
Environment=HOME=$home DORM_CLOUD=1
ExecStart=/usr/bin/python3 -u $program
Restart=on-failure
RestartSec=4
UMask=0077
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$home
ProtectHome=yes
PrivateTmp=yes
LimitCORE=0

[Install]
WantedBy=multi-user.target
EOF
}
make_unit dorm-web 'server.py --demo'
make_unit dorm-mqtt 'publish.py'
systemctl daemon-reload
systemctl enable dorm-web dorm-mqtt
systemctl restart dorm-web dorm-mqtt
for attempt in {1..25}; do
    if python3 - "$home" 2>/dev/null <<'PY'
import json, sys, urllib.request
from pathlib import Path
keys=dict(line.split() for line in (Path(sys.argv[1])/'.local/share/esp8266-7/demo.keys').read_text().splitlines())
req=urllib.request.Request('http://127.0.0.1:18091/api/devices',headers={'Authorization':'Bearer '+keys['viewer']})
d=json.load(urllib.request.urlopen(req,timeout=2))
assert d['mode']=='demo' and len(d['devices'])==2
assert all(x['status']=='ok' and x['discovered'] for x in d['devices'])
PY
    then
        [[ $(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18091/api/devices) == 401 ]]
        echo 'WEB OK | ESP001 + ESP002 | SIMULATED'
        for node in ESP001 ESP002; do
            mosquitto_sub -h 127.0.0.1 -t "dorm/demo/$node/data" -v -C 1 -W 15
        done
        echo 'MQTT OK | LOCAL ONLY'
        echo 'HTTPS setup is separate. Keep the access codes private.'
        exit 0
    fi
    sleep 1
done
journalctl -u dorm-web -u dorm-mqtt -n 20 --no-pager
exit 1
