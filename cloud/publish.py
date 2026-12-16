"""Publish only new demo readings to the local Mosquitto broker."""
import json
import os
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path

DB = Path.home()/'.local/share/esp8266-7/demo.sqlite3'
PORT = os.getenv('DORM_MQTT_PORT', '1883')


def publish(db, offsets):
    for n in (1, 2):
        row = db.execute("SELECT rowid,ts,temp,rh FROM readings WHERE node=? "
                         "ORDER BY ts DESC,rowid DESC LIMIT 1", (n,)).fetchone()
        if not row or offsets.get(n) == row[0] or time.time()-row[1] > 15:
            continue
        device = f'ESP{n:03}'
        payload = dict(mode='demo', id=device, ts=row[1], temp=row[2]/10, rh=row[3]/10)
        subprocess.run(['mosquitto_pub','-h','127.0.0.1','-p',PORT,'-q','1',
                        '-t',f'dorm/demo/{device}/data','-m',json.dumps(payload)],
                       check=True, timeout=4)
        offsets[n] = row[0]


if __name__ == '__main__':
    offsets = {}
    while True:
        try:
            if DB.exists():
                with closing(sqlite3.connect(DB.as_uri()+'?mode=ro', uri=True)) as conn:
                    publish(conn, offsets)
        except (sqlite3.Error, subprocess.SubprocessError) as exc:
            print('MQTT retry:', exc, flush=True)
        time.sleep(1)
