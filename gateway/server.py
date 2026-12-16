"""Run the live C gateway and its read-only dashboard inside WSL."""
import csv
import io
import json
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

DB = Path.home() / '.local/share/esp8266-7/live.sqlite3'
PAGE = Path(__file__).with_name('index.html')
ZONE = timezone(timedelta(hours=8))
WINDOWS = {'10m': 600, '1h': 3600, '24h': 86400, '7d': 604800}


def snapshot(db, now, span):
    result = []
    for node in (1, 2):
        state = db.execute('SELECT seen,state FROM devices WHERE node=?', (node,)).fetchone()
        status = state[1] if state and now-state[0] <= 15 else 'offline'
        latest = db.execute('SELECT ts,temp/10.,rh/10. FROM readings WHERE node=? '
                            'ORDER BY ts DESC,rowid DESC LIMIT 1', (node,)).fetchone()
        params = (node, now-span, now)
        summary = db.execute('SELECT count(*),min(temp)/10.,max(temp)/10.,min(rh)/10.,max(rh)/10. '
                             'FROM readings WHERE node=? AND ts BETWEEN ? AND ?', params).fetchone()
        points = db.execute('SELECT max(ts),round(avg(temp)/10.,2),round(avg(rh)/10.,2) '
                            'FROM readings WHERE node=? AND ts BETWEEN ? AND ? '
                            'GROUP BY ts/? ORDER BY max(ts)', (*params, max(1, span//480))).fetchall()
        result.append(dict(id=f'ESP{node:03}', status=status, latest=latest,
                           summary=summary, points=points))
    return dict(now=now, span=span, devices=result)


def export(db, now, span):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['时间 (UTC+8)', '设备', '温度 (°C)', '相对湿度 (%)'])
    for ts, n, t, h in db.execute('SELECT ts,node,temp,rh FROM readings WHERE ts BETWEEN ? AND ? '
                                  'ORDER BY ts,node', (now-span, now)):
        writer.writerow([datetime.fromtimestamp(ts, ZONE).strftime('%Y-%m-%d %H:%M:%S'),
                         f'ESP{n:03}', t/10, h/10])
    return buf.getvalue().encode('utf-8-sig')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlsplit(self.path)
        period = parse_qs(url.query).get('range', ['10m'])[0]
        if period not in WINDOWS:
            return self.send_error(400)
        if url.path == '/':
            return self.reply(PAGE.read_bytes(), 'text/html; charset=utf-8')
        if url.path not in ('/api/devices', '/history.csv'):
            return self.send_error(404)
        try:
            with closing(sqlite3.connect(DB.as_uri()+'?mode=ro', uri=True, timeout=2)) as db:
                db.execute('BEGIN')
                now = int(time.time())
                if url.path == '/history.csv':
                    return self.reply(export(db, now, WINDOWS[period]), 'text/csv', period)
                data = snapshot(db, now, WINDOWS[period])
                return self.reply(json.dumps(data).encode(), 'application/json')
        except sqlite3.Error:
            self.send_error(503, 'Storage unavailable')

    def reply(self, data, kind, period=None):
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        if period:
            self.send_header('Content-Disposition', f'attachment; filename="esp-{period}.csv"')
        self.end_headers()
        self.wfile.write(data)


def main():
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with ThreadingHTTPServer(('127.0.0.1', 8080), Handler) as http:
        with subprocess.Popen(['./gateway', *sys.argv[1:], str(DB)]) as proc:
            try:
                threading.Thread(target=http.serve_forever, daemon=True).start()
                print('Dashboard http://127.0.0.1:8080/  DB:', DB, flush=True)
                return proc.wait()
            finally:
                if proc.poll() is None:
                    proc.terminate()


if __name__ == '__main__':
    raise SystemExit(main())
