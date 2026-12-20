"""Run the live C gateway and its read-only dashboard inside WSL."""
import os
import base64
import hashlib
import sync
import control
import csv
import monitor
import discovery
from nodes import simulate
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
    has_light = any(c[1]=='light' for c in db.execute('PRAGMA table_info(readings)'))
    for node in (1, 2):
        state = db.execute('SELECT seen,state FROM devices WHERE node=?', (node,)).fetchone()
        status = state[1] if state and now-state[0] <= 15 else 'offline'
        latest = db.execute('SELECT ts,temp/10.,rh/10. FROM readings WHERE node=? '
                            'ORDER BY ts DESC,rowid DESC LIMIT 1', (node,)).fetchone()
        light = None
        if node==2 and latest and has_light:
            light = db.execute('SELECT light FROM readings WHERE node=2 AND ts=? '
                               'ORDER BY rowid DESC LIMIT 1', (latest[0],)).fetchone()[0]
        params = (node, now-span, now)
        bucket=max(1, span//480)
        light_points=[]
        light_stats=None
        light_bucket=bucket
        if node==2 and has_light:
            where=' FROM readings WHERE node=? AND ts BETWEEN ? AND ? AND light IS NOT NULL'
            stats=db.execute('SELECT min(light),round(avg(light),1),max(light),min(ts),max(ts)' +
                             where,params).fetchone()
            if stats[0] is not None:
                light_stats=stats[:3]
                light_bucket=max(1,(stats[4]-stats[3]+479)//480)
                light_points=db.execute('SELECT max(ts),round(avg(light),1)' + where +
                                        ' GROUP BY ts/? ORDER BY max(ts)',
                                        (*params,light_bucket)).fetchall()
        summary = db.execute('SELECT count(*),min(temp)/10.,max(temp)/10.,min(rh)/10.,max(rh)/10. '
                             'FROM readings WHERE node=? AND ts BETWEEN ? AND ?', params).fetchone()
        points = db.execute('SELECT max(ts),round(avg(temp)/10.,2),round(avg(rh)/10.,2) '
                            'FROM readings WHERE node=? AND ts BETWEEN ? AND ? '
                            'AND temp IS NOT NULL GROUP BY ts/? ORDER BY max(ts)', (*params,bucket)).fetchall()
        result.append(dict(id=f'ESP{node:03}', status=status, latest=latest, light=light,
                           summary=summary, points=points,
                           lightPoints=light_points, lightStats=light_stats, lightBucket=light_bucket))
    return dict(now=now, span=span, devices=result)


def export(db, now, span):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['时间 (UTC+8)', '设备', '温度 (°C)', '相对湿度 (%)', '相对光照 (%)'])
    light='light' if any(c[1]=='light' for c in db.execute('PRAGMA table_info(readings)')) else 'NULL'
    for ts, n, t, h, l in db.execute(f'SELECT ts,node,temp,rh,{light} FROM readings WHERE ts BETWEEN ? AND ? '
                                  'ORDER BY ts,node', (now-span, now)):
        writer.writerow([datetime.fromtimestamp(ts, ZONE).strftime('%Y-%m-%d %H:%M:%S'),
                         f'ESP{n:03}', None if t is None else t/10, None if h is None else h/10, l])
    return buf.getvalue().encode('utf-8-sig')


CLOUD = os.environ.get("DORM_CLOUD") == "1"
RECEIVER = CLOUD and os.getenv("DORM_RECEIVER") == "1"
MODE = "live"


scanner = simulation = None


def add_discovery(data):
    results = scanner.snapshot() if scanner else discovery.hotspot_results()
    for n, device in enumerate(data['devices'], 1):
        entry = results.get(str(n))
        device['udp'] = entry
        device['discovered'] = bool(entry and 0 <= data['now']-entry['seen'] < discovery.TTL)
        device['paused'] = bool(simulation and simulation.sensors[n].paused)


class Sessions:
    """Independent eight-hour sessions for cloud logins."""
    def __init__(self):
        self.lock = threading.Lock()
        self.tokens = {}

    def issue(self, role):
        with self.lock:
            now = time.monotonic()
            self.tokens = {k:v for k,v in self.tokens.items() if v[1] > now}
            if len(self.tokens) >= 512:
                self.tokens.pop(next(iter(self.tokens)))
            token = secrets.token_urlsafe(32)
            self.tokens[token] = (role, now + 8*3600)
            return token

    def lookup(self, token, revoke=False):
        with self.lock:
            role, expires = self.tokens.get(token, (None, 0))
            expired = expires <= time.monotonic()
            if revoke or expired:
                self.tokens.pop(token, None)
            return None if expired else role


class Handler(BaseHTTPRequestHandler):
    timeout = 10
    def log_message(self, *args):
        pass

    def role(self):
        key = self.headers.get('Authorization', '')
        if self.headers.get('Host') not in self.server.hosts:
            return None
        if RECEIVER:
            return self.server.sessions.lookup(key[7:]) if key.startswith('Bearer ') else None
        for role, token in self.server.keys.items():
            if secrets.compare_digest(key.encode(), ('Bearer '+token).encode()):
                return role
        if not key and not self.server.mobile and not CLOUD:
            return 'guest'
        return None

    def cloud_post(self):
        try:
            if self.path == '/api/upload':
                expected = ('Bearer '+self.server.upload_key).encode()
                if not secrets.compare_digest(self.headers.get('Authorization','').encode(), expected):
                    return self.send_error(403)
            size=int(self.headers.get('Content-Length','0'))
            if not 0 < size <= 2048 or self.headers.get_content_type() != 'application/json':
                return self.send_error(400)
            body=json.loads(self.rfile.read(size))
            if self.path=='/api/login':
                if not isinstance(body,dict) or not isinstance(body.get('code'),str):
                    return self.send_error(400)
                for role, code in self.server.codes.items():
                    if secrets.compare_digest(code.encode(),body['code'].encode()):
                        return self.reply(json.dumps({'token':self.server.sessions.issue(role)}).encode(),
                                          'application/json')
                return self.send_error(401)
            with closing(sqlite3.connect(DB)) as db:
                now=int(time.time())
                sync.receive(db,body,now)
                desired=control.exchange(db,body.get('report',{}),now)
            self.reply(json.dumps(dict(accepted=len(body['rows']),desired=desired)).encode(),'application/json')
        except (ValueError,OverflowError,RecursionError):
            self.send_error(400)
        except sqlite3.Error:
            self.send_error(503)

    def do_POST(self):
        if RECEIVER and self.headers.get('Host') not in self.server.hosts:
            return self.send_error(403)
        if RECEIVER and self.path == '/api/logout':
            if self.role() is None:
                return self.send_error(401)
            self.server.sessions.lookup(self.headers['Authorization'][7:], revoke=True)
            return self.reply(b'{}','application/json')
        if RECEIVER and self.path in ('/api/login','/api/upload'):
            return self.cloud_post()
        if self.role() != 'admin':
            return self.send_error(403)
        if RECEIVER and self.path == '/api/control':
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=256 or self.headers.get_content_type()!='application/json':
                    return self.send_error(400)
                body=json.loads(self.rfile.read(size))
                with closing(sqlite3.connect(DB)) as db:
                    result=control.change(db,body,int(time.time()))
                if result is None:
                    return self.send_error(409)
                return self.reply(json.dumps(result).encode(),'application/json')
            except (ValueError,OverflowError,RecursionError):
                return self.send_error(400)
            except sqlite3.Error:
                return self.send_error(503)
        if self.path == '/api/simulation' and MODE == 'demo' and simulation:
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 128 or self.headers.get_content_type() != 'application/json':
                    return self.send_error(400)
                msg = json.loads(self.rfile.read(size))
                if (not isinstance(msg, dict) or type(msg.get('node')) is not int
                        or msg['node'] not in (1, 2) or type(msg.get('paused')) is not bool):
                    return self.send_error(400)
                simulation.pause(msg['node'], msg['paused'])
                return self.reply(b'{}', 'application/json')
            except ValueError:
                return self.send_error(400)
        if self.path != '/api/settings':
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
            return self.reply(PAGE.read_bytes().replace(b'__MODE__', MODE.encode()).replace(b'__REMOTE__',str(int(RECEIVER)).encode()), 'text/html; charset=utf-8')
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
                add_discovery(data)
                if RECEIVER:
                    data['control']=control.state(db,now)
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
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        script_policy = "'none'"
        if kind.startswith("text/html"):
            inline = data.partition(b'<script>')[2].partition(b'</script>')[0].replace(b'\r\n',b'\n')
            digest = base64.b64encode(hashlib.sha256(inline).digest()).decode('ascii')
            script_policy = f"'sha256-{digest}'"
        self.send_header('Content-Security-Policy',
                         f"default-src 'self'; script-src {script_policy}; "
                         "style-src 'self' 'unsafe-inline'; object-src 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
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
    global MODE, DB, scanner, simulation
    if RECEIVER:
        DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        cfg=json.loads((DB.parent/'receiver.json').read_text())
        with closing(sqlite3.connect(DB)) as db:
            sync.init(db)
            control.init(db)
            monitor.init(db)
        with ThreadingHTTPServer(('127.0.0.1',18091),Handler) as http:
            http.sessions=Sessions()
            http.codes=cfg['codes']
            http.upload_key=cfg['upload']
            http.hosts=['127.0.0.1:18091']
            http.mobile=True
            threading.Thread(target=monitor.monitor,args=(DB,threading.Event()),daemon=True).start()
            http.serve_forever()
        return 0
    demo = sys.argv[1:] == ['--demo']
    MODE = 'demo' if demo else 'live'
    if demo:
        DB = DB.with_name('demo.sqlite3')
    elif len(sys.argv) != 3:
        raise SystemExit('server.py --demo | IPv4 port')
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    port = 18091 if CLOUD else (8081 if demo else 8080)
    keys = {role: secrets.token_hex(16 if CLOUD else 6) for role in ('viewer','admin')}
    stop = threading.Event()
    with ExitStack() as stack:
        http = start_http(port,keys,False)
        stack.callback(http.server_close)
        stack.callback(http.shutdown)
        if not CLOUD:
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
        if CLOUD and codes.is_file():
            saved = dict(line.split() for line in codes.read_text().splitlines())
            if set(saved) != set(keys) or any(len(v) != 32 for v in saved.values()):
                raise ValueError("Invalid access code file")
            keys.update(saved)
        else:
            codes.write_text(''.join(f'{k} {v}\n' for k,v in keys.items()))
        codes.chmod(0o600)
        print(f'{MODE} http://127.0.0.1:{port}/  Access codes: {codes}',flush=True)
        threading.Thread(target=monitor.monitor, args=(DB,stop), daemon=True).start()
        stack.callback(stop.set)
        if not demo and not CLOUD and sync.CONFIG.exists():
            threading.Thread(target=sync.upload,args=(stop,),daemon=True).start()
        if demo:
            udp_port = 18085 if CLOUD else discovery.PORT
            simulation = discovery.Simulation(simulate, udp_port)
            simulation.start()
            stack.callback(simulation.close)
            scanner = discovery.Discovery('127.0.0.1/8', int(ready.strip().rsplit(':',1)[1]), udp_port)
            threading.Thread(target=scanner.run, daemon=True).start()
            stack.callback(scanner.stop.set)
        for line in proc.stdout:
            print(line.rstrip(), flush=True)
        return proc.wait()


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
