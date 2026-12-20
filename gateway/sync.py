"""Authenticated HTTPS transport for the real gateway. Demo data is never read."""
import control
import json
import sqlite3
import threading
import time
import urllib.request
from contextlib import closing
from pathlib import Path

BASE = Path.home()/'.local/share/esp8266-7'
CONFIG = BASE/'upstream.json'
CURSOR = BASE/'sent.row'
LIVE = BASE/'live.sqlite3'


def init(db):
    db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS readings(node INTEGER, ts INTEGER, temp INTEGER, rh INTEGER,
                                           PRIMARY KEY(node,ts));
        CREATE TABLE IF NOT EXISTS devices(node INTEGER PRIMARY KEY, seen INTEGER, state TEXT);
    """)
    if not any(c[1]=='light' for c in db.execute('PRAGMA table_info(readings)')):
        db.execute('ALTER TABLE readings ADD COLUMN light INTEGER')


def receive(db, obj, now):
    if not isinstance(obj,dict) or obj.get('mode') != 'live':
        raise ValueError()
    rows, states = obj.get('rows'), obj.get('states')
    if not isinstance(rows,list) or len(rows)>32 or not isinstance(states,list) or len(states)>2:
        raise ValueError()
    for row in rows:
        if not isinstance(row,list) or len(row) not in (4,5):
            raise ValueError()
        n,ts,t,h = row[:4]
        if type(n)!=int or type(ts)!=int or n not in (1,2) or not 0<ts<=now+30:
            raise ValueError()
        if len(row)==5 and (n!=2 or type(row[4])!=int or not 0<=row[4]<=100):
            raise ValueError()
        if len(row)==5 and t is None and h is None:
            continue
        if type(t)!=int or type(h)!=int or not -500<=t<=1000 or not 0<=h<=1000:
            raise ValueError()
    for item in states:
        if not isinstance(item,list) or len(item)!=3:
            raise ValueError()
        n,ts,state=item
        if (type(n)!=int or n not in (1,2) or type(ts)!=int or not 0<ts<=now+30
                or state not in ('ok','waiting','offline','error')):
            raise ValueError()
    with db:
        db.executemany('INSERT OR IGNORE INTO readings(node,ts,temp,rh,light) VALUES(?,?,?,?,?)',
                       [r if len(r)==5 else r+[None] for r in rows])
        for n,ts,state in states:
            if state=='ok' and not db.execute('SELECT 1 FROM readings WHERE node=? AND ts=? AND temp IS NOT NULL',
                                              (n,ts)).fetchone():
                continue
            db.execute('INSERT INTO devices VALUES(?,?,?) ON CONFLICT(node) DO UPDATE SET '
                       'seen=excluded.seen,state=excluded.state WHERE excluded.seen>=devices.seen',
                       (n,ts,state))


def batch(db, cursor):
    db.execute('BEGIN')
    rows = db.execute('SELECT rowid,node,ts,temp,rh,light FROM readings WHERE rowid>? ORDER BY rowid LIMIT 32',
                      (cursor,)).fetchall()
    states = db.execute('SELECT node,seen,state FROM devices WHERE node IN (1,2)').fetchall()
    return rows, states


def upload(stop):
    cfg=json.loads(CONFIG.read_text())
    if not cfg['url'].startswith('https://'):
        raise ValueError('HTTPS required')
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args):
            return None
    opener=urllib.request.build_opener(NoRedirect())
    cursor=int(CURSOR.read_text()) if CURSOR.exists() else 0
    delay=1
    while not stop.wait(delay):
        try:
            with closing(sqlite3.connect(LIVE.as_uri()+'?mode=ro',uri=True)) as db:
                rows, states=batch(db,cursor)
                report=control.feedback(db,int(time.time()))
            body=json.dumps(dict(mode='live',report=report,rows=[r[1:] if r[-1] is not None else r[1:5] for r in rows],states=states),
                            separators=(',',':')).encode()
            req=urllib.request.Request(cfg['url'],data=body,headers={'Content-Type':'application/json',
                                      'Authorization':'Bearer '+cfg['token']})
            with opener.open(req,timeout=8) as res:
                reply=json.load(res)
                if res.status!=200 or not isinstance(reply,dict) or reply.get('accepted')!=len(rows):
                    raise OSError('No acknowledgement')
            if rows:
                cursor=rows[-1][0]
                tmp=CURSOR.with_suffix('.tmp')
                tmp.write_text(str(cursor))
                tmp.replace(CURSOR)
            if 'desired' in reply:
                with closing(sqlite3.connect(LIVE)) as db:
                    control.apply(db,reply['desired'],int(time.time()))
            delay=.5 if len(rows)==32 else 2
        except (OSError,ValueError,sqlite3.Error) as exc:
            delay=min(30,max(3,delay*2))
            print('Cloud sync retry:',type(exc).__name__,flush=True)


if __name__=='__main__':
    upload(threading.Event())
