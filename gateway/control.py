"""ESP003 desired state and recent output acknowledgements. Never simulate measurements."""

# fan: auto / forced off / timed on. Lamp -1 follows ESP002.
LIMITS = {'fan': (0, 2), 'start': (12, 35), 'lamp': (-1, 100), 'sleep': (0, 1)}
FIELDS = tuple(LIMITS) + ('until', 'version')


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS desired(id INTEGER PRIMARY KEY,fan INTEGER,start INTEGER,
            lamp INTEGER,sleep INTEGER,until INTEGER,version INTEGER);
        INSERT OR IGNORE INTO desired VALUES(1,0,18,-1,0,0,0);
        CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY,ts INTEGER,a INTEGER,b INTEGER,c INTEGER);
    """)


def feedback(db, now):
    return {str(i): [ts, a, b, c] for i, ts, a, b, c in
            db.execute('SELECT * FROM feedback WHERE ts BETWEEN ? AND ?', (now-9, now+2))}


def check_report(report, now):
    if not isinstance(report, dict) or set(report) - {'1', '2'}:
        raise ValueError()
    for key, row in report.items():
        if not isinstance(row, list) or len(row) != 4 or any(type(x) != int for x in row):
            raise ValueError()
        ts, a, b, c = row
        if not now-30 <= ts <= now+15:
            raise ValueError()
        if key == '1' and not (0 <= a <= 100 and b in (0, 1) and c in (0, 1)):
            raise ValueError()
        if key == '2' and not (0 <= a <= 2 and -1 <= b <= 2 and 12 <= c <= 35):
            raise ValueError()


def state(db, now):
    desired = dict(zip(FIELDS, db.execute(
        'SELECT fan,start,lamp,sleep,until,version FROM desired WHERE id=1').fetchone()))
    report = feedback(db, now)
    if desired['fan'] == 2 and (desired['until'] <= now or '2' not in report):
        desired.update(fan=1, until=0)
    return dict(desired=desired, report=report)


def exchange(db, report, now):
    check_report(report, now)
    with db:
        db.execute('BEGIN IMMEDIATE')
        # Do not re-arm a timed run after the previous heartbeat expired.
        expired = '2' not in feedback(db, now)
        db.execute('DELETE FROM feedback')
        db.executemany('INSERT INTO feedback VALUES(?,?,?,?,?)',
                       [(int(key), *row) for key, row in report.items()])
        if expired or '2' not in report or report['2'][1] == 0:
            db.execute('UPDATE desired SET fan=1,until=0,version=version+1 WHERE fan=2')
        db.execute('UPDATE desired SET fan=1,until=0,version=version+1 WHERE fan=2 AND until<=?', (now,))
        return state(db, now)['desired']


def change(db, body, now):
    if not isinstance(body, dict) or set(body) != {'key','value','version'}:
        raise ValueError()
    key, value, version = body['key'], body['value'], body['version']
    if (type(key) != str or key not in LIMITS or type(value) != int or type(version) != int
            or not LIMITS[key][0] <= value <= LIMITS[key][1]):
        raise ValueError()
    with db:
        db.execute('BEGIN IMMEDIATE')
        current = state(db, now)
        desired, report = current['desired'], current['report']
        if desired['version'] != version:
            return None
        if key in ('fan', 'start'):
            motor = report.get('2')
            if value != 1 and (not motor or motor[2] < 0 or not motor[1]):
                return None
        elif '1' not in report or (key == 'lamp' and desired['sleep']):
            return None
        if key == 'fan':
            desired['until'] = now + 600 if value == 2 else 0
        desired[key] = value
        desired['version'] += 1
        db.execute('UPDATE desired SET fan=?,start=?,lamp=?,sleep=?,until=?,version=? WHERE id=1',
                   tuple(desired[k] for k in FIELDS))
        return state(db, now)


def apply(db, desired, now):
    if not isinstance(desired, dict) or set(desired) != set(FIELDS):
        raise ValueError()
    if any(type(v) != int for v in desired.values()):
        raise ValueError()
    for k, (low, high) in LIMITS.items():
        if not low <= desired[k] <= high:
            raise ValueError()
    deadline = min(now+9, desired['until'])
    with db:
        db.execute('INSERT OR REPLACE INTO relay VALUES(1,?,?,?,?,?)',
                   (*(desired[k] for k in LIMITS), deadline))
