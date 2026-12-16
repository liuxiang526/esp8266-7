"""Run the live C gateway and its read-only dashboard inside WSL."""
import csv
import monitor
import secrets
from contextlib import ExitStack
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


MODE = "live"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def role(self):
        key = self.headers.get('Authorization', '')
        if self.headers.get('Host') not in self.server.hosts:
            return None
        for role, token in self.server.keys.items():
            if secrets.compare_digest(key.encode(), ('Bearer '+token).encode()):
                return role
        if not key and not self.server.mobile:
            return 'guest'
        return None

    def do_POST(self):
        if self.path != '/api/settings' or self.role() != 'admin':
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length','0'))
            if not 0 < size <= 1024 or self.headers.get_content_type() != 'application/json':
                return self.send_error(400)
            settings = monitor.validate(json.loads(self.rfile.read(size)))
            with closing(sqlite3.connect(DB)) as db, db:
                db.execute('UPDATE settings SET body=? WHERE id=1', (json.dumps(settings),))
                monitor.evaluate(db, int(time.time()))
            self.reply(b'{}','application/json')
        except (ValueError, OverflowError, RecursionError):
            self.send_error(400)
        except sqlite3.Error:
            self.send_error(503)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == '/':
            return self.reply(PAGE.read_bytes().replace(b'__MODE__', MODE.encode()), 'text/html; charset=utf-8')
        role = self.role()
        if role is None:
            return self.send_error(401)
        period = parse_qs(url.query).get('range', ['10m'])[0]
        if period not in WINDOWS:
            return self.send_error(400)
        if url.path not in ('/api/devices', '/history.csv'):
            return self.send_error(404)
        try:
            with closing(sqlite3.connect(DB.as_uri()+'?mode=ro', uri=True, timeout=2)) as db:
                db.execute('BEGIN')
                now = int(time.time())
                if url.path == '/history.csv':
                    raw = export(db, now, WINDOWS[period])
                    if MODE == 'demo':
                        raw = raw.replace(b'ESP00',b'DEMO-ESP00')
                    return self.reply(raw, 'text/csv', period)
                data = snapshot(db, now, WINDOWS[period])
                monitor.overview(db,data)
                data.update(mode=MODE, role=role)
                return self.reply(json.dumps(data).encode(), 'application/json')
        except sqlite3.Error:
            self.send_error(503, 'Storage unavailable')

    def reply(self, data, kind, period=None):
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Frame-Options', 'DENY')
        if period:
            self.send_header('Content-Disposition', f'attachment; filename="{MODE}-{period}.csv"')
        self.end_headers()
        self.wfile.write(data)


def start_http(port, keys, mobile):
    http = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    http.mobile = mobile
    http.hosts = (['192.168.137.1:18083'] if mobile else
                  [f'127.0.0.1:{port}', f'localhost:{port}'])
    http.keys = keys
    threading.Thread(target=http.serve_forever, daemon=True).start()
    return http


def main():
    global MODE, DB
    demo = sys.argv[1:] == ['--demo']
    MODE = 'demo' if demo else 'live'
    if demo:
        DB = DB.with_name('demo.sqlite3')
    elif len(sys.argv) != 3:
        raise SystemExit('server.py --demo | IPv4 port')
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    port = 8081 if demo else 8080
    keys = {role: secrets.token_hex(6) for role in ('viewer','admin')}
    stop = threading.Event()
    with ExitStack() as stack:
        http = start_http(port,keys,False)
        stack.callback(http.server_close)
        stack.callback(http.shutdown)
        mobile = start_http(port+10,keys,True)
        stack.callback(mobile.server_close)
        stack.callback(mobile.shutdown)
        args = ['127.0.0.1','0'] if demo else sys.argv[1:]
        proc = stack.enter_context(subprocess.Popen(['./gateway', *args, str(DB)],
                                    stdout=subprocess.PIPE, text=True))
        def terminate(p):
            if p.poll() is None:
                p.terminate()
                p.wait()
        stack.callback(terminate,proc)
        ready = proc.stdout.readline()
        if not ready.startswith('LISTEN'):
            raise SystemExit('Gateway failed to start')
        print(ready.strip(), flush=True)
        with closing(sqlite3.connect(DB)) as db:
            monitor.init(db)
        codes = DB.with_name(MODE+'.keys')
        codes.write_text(''.join(f'{k} {v}\n' for k,v in keys.items()))
        codes.chmod(0o600)
        print(f'{MODE} http://127.0.0.1:{port}/  Access codes: {codes}',flush=True)
        threading.Thread(target=monitor.monitor, args=(DB,stop), daemon=True).start()
        stack.callback(stop.set)
        if demo:
            sim = stack.enter_context(subprocess.Popen(
                [sys.executable,'nodes.py','--sensors-only','--port',ready.strip().rsplit(':',1)[1]]))
            stack.callback(terminate,sim)
        for line in proc.stdout:
            print(line.rstrip(), flush=True)
        return proc.wait()


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
