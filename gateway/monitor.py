"""Threshold evaluation, settings and event history for two acquisition nodes."""
import json
import math
import sqlite3
import threading
import time
from contextlib import closing

DEFAULTS = {'names': ['寝室', '阳台'], 'temp': [16, 28], 'rh': [30, 65]}


def validate(s):
    if not isinstance(s, dict) or set(s) != set(DEFAULTS):
        raise ValueError()
    names = s['names']
    if not isinstance(names, list) or len(names) != 2 or not all(
            isinstance(n, str) and 0 < len(n.strip()) <= 12 and n.isprintable() for n in names):
        raise ValueError()
    s['names'] = [n.strip() for n in names]
    if len(set(s['names'])) != 2:
        raise ValueError()
    for key, floor in [('temp', -40), ('rh', 0)]:
        pair = s[key]
        if not isinstance(pair, list) or len(pair) != 2 or not all(
                type(x) in (int, float) and math.isfinite(x) for x in pair):
            raise ValueError()
        if not floor <= pair[0] < pair[1] <= 100:
            raise ValueError()
    return s


def init(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS alarms(
            id INTEGER PRIMARY KEY, node INTEGER NOT NULL, kind TEXT NOT NULL,
            started INTEGER NOT NULL, ended INTEGER, value REAL, threshold REAL);
        CREATE UNIQUE INDEX IF NOT EXISTS active ON alarms(node,kind) WHERE ended IS NULL;
    ''')
    db.execute('INSERT OR IGNORE INTO settings VALUES(1,?)', (json.dumps(DEFAULTS),))
    db.commit()


def config(db):
    return json.loads(db.execute('SELECT body FROM settings WHERE id=1').fetchone()[0])


def evaluate(db, now):
    settings = config(db)
    for node in (1, 2):
        row = db.execute('SELECT seen,state FROM devices WHERE node=?', (node,)).fetchone()
        if not row:
            continue
        state = row[1] if now-row[0] <= 15 else 'offline'
        active = dict(db.execute('SELECT kind,id FROM alarms WHERE node=? AND ended IS NULL',
                                 (node,)))
        current = {}
        # No sample is not evidence that a temperature alarm has recovered.
        if state in ('error', 'offline'):
            current[state] = (None, None)
        if state == 'ok':
            sample = db.execute('SELECT temp/10.,rh/10. FROM readings WHERE node=? '
                                'ORDER BY ts DESC,rowid DESC LIMIT 1', (node,)).fetchone()
            if not sample or None in sample:
                continue
            for key, val in zip(('temp', 'rh'), sample):
                lo, hi = settings[key]
                if val < lo:
                    current[key+'_low'] = (val, lo)
                elif val > hi:
                    current[key+'_high'] = (val, hi)
        for kind, alarm_id in active.items():
            if kind not in current and (state == 'ok' or kind == 'offline' and state == 'error'):
                db.execute('UPDATE alarms SET ended=? WHERE id=?', (now, alarm_id))
        for kind, (val, limit) in current.items():
            if kind not in active:
                db.execute('INSERT INTO alarms(node,kind,started,value,threshold) VALUES(?,?,?,?,?)',
                           (node, kind, now, val, limit))


def monitor(path, stop):
    with closing(sqlite3.connect(path)) as db:
        while not stop.wait(1):
            try:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    evaluate(db, int(time.time()))
            except sqlite3.Error as e:
                print('Alarm monitor:', e, flush=True)


def overview(db, data):
    data['settings'] = config(db)
    data['alarms'] = db.execute('SELECT node,kind,started,ended,value,threshold FROM alarms '
                                'ORDER BY ended IS NULL DESC,id DESC LIMIT 50').fetchall()
    midnight = (data['now']+28800)//86400*86400-28800
    for i, device in enumerate(data['devices'], 1):
        device['today'] = db.execute('SELECT round(avg(temp)/10,1),round(avg(rh)/10,1) '
                                     'FROM readings WHERE node=? AND ts>=?', (i, midnight)).fetchone()
