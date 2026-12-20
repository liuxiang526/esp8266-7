"""End-to-end tests against real TCP sockets, using an ephemeral loopback port."""
import sqlite3
import tempfile
from pathlib import Path
from server import snapshot, export
import socket
import struct
import subprocess
import threading
import time
import unittest

from nodes import DATA, HEART, REG, frame


import monitor


class AlarmTests(unittest.TestCase):
    def test_alert_lifecycle(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        monitor.init(db)
        db.executescript("""
        CREATE TABLE devices(node, seen, state);
        CREATE TABLE readings(node, ts, temp, rh);
        INSERT INTO devices VALUES(1, 11, 'ok');
        INSERT INTO readings VALUES(1, 11, 315, 480);
        """)
        monitor.evaluate(db,11)
        monitor.evaluate(db,12)
        monitor.evaluate(db,30)
        self.assertEqual(db.execute('SELECT count(*) FROM alarms WHERE ended IS NULL').fetchone()[0],2)
        db.execute('UPDATE devices SET seen=31')
        db.execute('INSERT INTO readings VALUES(1,31,250,440)')
        monitor.evaluate(db,31)
        self.assertEqual(db.execute('SELECT count(*) FROM alarms WHERE ended=31').fetchone()[0],2)

    def test_invalid_settings(self):
        for bad in [dict(temp=[25,20]),dict(names=['A','A']),dict(rh=[0,101])]:
            with self.assertRaises(ValueError):
                monitor.validate({**monitor.DEFAULTS, **bad})


class Gateway(unittest.TestCase):
    def start(self, port=0, database=None):
        self.server = subprocess.Popen(['./gateway', '127.0.0.1', str(port)] + ([str(database)] if database else []),
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, self.server)
        first = self.server.stdout.readline()
        self.assertTrue(first.startswith('LISTEN '), first)
        self.port = int(first.strip().split(':')[-1])
        self.lines = []
        threading.Thread(target=self.collect, args=(self.server, self.lines), daemon=True).start()

    @staticmethod
    def collect(proc, lines):
        for line in proc.stdout:
            lines.append(line.strip())

    @staticmethod
    def stop(proc):
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=4)
        if proc.stdin:
            proc.stdin.close()
        if proc.stdout:
            proc.stdout.close()

    def expect(self, message, timeout=6):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if message in self.lines:
                return
            time.sleep(.03)
        self.fail((message, self.lines))

    def command(self, msg):
        print(msg, file=self.server.stdin, flush=True)

    def connect(self):
        sock = socket.create_connection(('127.0.0.1', self.port), timeout=3)
        self.addCleanup(sock.close)
        return sock

    def test_three_nodes_led_and_restart(self):
        self.start()
        sim = subprocess.Popen(['python3', 'nodes.py', '--port', str(self.port)])
        self.addCleanup(self.stop, sim)
        for iteration in range(2):
            self.expect('DATA ESP001 23.0 C 50.0 %')
            self.expect('DATA ESP002 18.0 C 67.0 %')
            self.expect('ACK ESP003 LED OFF')
            self.command('list')
            self.expect('TOTAL 3')
            self.command('on')
            self.expect('ACK ESP003 LED ON')
            self.lines.clear()
            self.command('off')
            self.expect('ACK ESP003 LED OFF')
            self.command('quit')
            self.assertEqual(self.server.wait(timeout=3), 0)
            if not iteration:
                self.start(self.port)

    def test_automatic_lighting(self):
        self.start()
        room, outdoor, output = self.connect(), self.connect(), self.connect()
        room.sendall(frame(REG,1)+frame(DATA,1,struct.pack('!hH',200,500)))
        outdoor.sendall(frame(REG,2)+frame(DATA,2,struct.pack('!hHB',200,500,60)))
        self.expect('DATA ESP001 20.0 C 50.0 %')
        self.expect('DATA ESP002 20.0 C 50.0 %')
        output.settimeout(4)
        output.sendall(frame(REG,3)+frame(10,3,bytes([0])))
        with output.makefile('rb') as stream:
            self.assertEqual(stream.read(10),frame(9,3,bytes([40])))
            output.sendall(frame(10,3,bytes([40,0,0])))
            self.expect('ACK ESP003 A=40 C=0 B=0')
            outdoor.sendall(frame(6,2,bytes([25])))
            self.assertEqual(stream.read(10),frame(9,3,bytes([60|128])))
            outdoor.close()
            self.assertEqual(stream.read(10),frame(9,3,bytes([128])))

    def test_remote_policy_and_sleep(self):
        import control
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'output.db'
            self.start(database=path)
            room,balcony,output=self.connect(),self.connect(),self.connect()
            room.sendall(frame(REG,1)+frame(DATA,1,struct.pack('!hH',170,450)))
            balcony.sendall(frame(REG,2)+frame(DATA,2,struct.pack('!hHB',160,450,5)))
            self.expect('DATA ESP001 17.0 C 45.0 %')
            self.expect('DATA ESP002 16.0 C 45.0 %')
            with sqlite3.connect(path) as db:
                control.apply(db,dict(fan=2,start=20,lamp=77,sleep=1,until=int(time.time())+60,version=1),int(time.time()))
            output.sendall(frame(REG,3)+frame(10,3,bytes([3])))
            output.settimeout(4)
            with output.makefile('rb') as stream:
                light=stream.read(10)
                self.assertEqual(light[3],11)
                self.assertEqual(light[8]&127,0)
                self.assertEqual(stream.read(13),frame(15,3,struct.pack('!hBB',170,2,20)))
                output.sendall(frame(10,3,bytes([0,1,0]))+frame(13,3,bytes([2,2,20])))
                self.expect('IN4 ESP003 ON')
                self.assertEqual(control.feedback(db,int(time.time()))['2'][1:],[2,2,20])
                db.close()

    def test_local_temperature_relay(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.start(database=Path(tmp)/'relay.db')
            room, output = self.connect(), self.connect()
            room.sendall(frame(REG,1)+frame(DATA,1,struct.pack('!hH',-15,450)))
            self.expect('DATA ESP001 -1.5 C 45.0 %')
            output.sendall(frame(REG,3)+frame(10,3,bytes([2])))
            output.settimeout(4)
            with output.makefile('rb') as stream:
                for t in (-15,32767):
                    for _ in range(5):
                        header=stream.read(8)
                        self.assertEqual(len(header),8)
                        msg=header+stream.read(header[7]+1)
                        self.assertIn(header[3],(9,11,14))
                        if header[3]==14:
                            break
                    self.assertEqual(msg,frame(14,3,struct.pack('!h',t)))
                    if t==-15:
                        room.sendall(frame(6,1))

    def test_motor_lease(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.start(database=Path(tmp)/'motor.db')
            room, output = self.connect(), self.connect()
            room.sendall(frame(REG,1)+frame(DATA,1,struct.pack('!hH',180,450)))
            self.expect('DATA ESP001 18.0 C 45.0 %')
            output.sendall(frame(REG,3)+frame(10,3,bytes([1])))
            output.settimeout(4)
            with output.makefile('rb') as stream:
                for value in (1,2):
                    for _ in range(6):
                        msg=stream.read(10)
                        self.assertEqual(len(msg),10)
                        if msg[3]==12:
                            break
                    self.assertEqual(msg,frame(12,3,bytes([value])))
                    output.sendall(frame(13,3,bytes([0])))
                    if value==1:
                        room.sendall(frame(6,1))
                self.expect('IN4 ESP003 INHIBITED')

    def test_fan_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.start(database=Path(tmp)/'preview.db')
            room, output = self.connect(), self.connect()
            room.sendall(frame(REG,1))
            output.sendall(frame(REG,3)+frame(10,3,bytes([0])))
            output.settimeout(4)
            with output.makefile('rb') as stream:
                def check(temp, expected):
                    room.sendall(frame(HEART,1)+(frame(6,1) if temp is None else
                                 frame(DATA,1,struct.pack('!hH',temp,450))))
                    # No ACK until the next sample, so the gateway retries.
                    while True:
                        msg=stream.read(10)
                        self.assertEqual(len(msg),10)
                        if msg[3]==4:
                            self.assertEqual(msg,frame(4,3,bytes([expected])))
                            return
                for t,want in [(179,0),(180,1),(161,1),(160,0),(181,1),(None,0)]:
                    check(t,want)

    def test_daylight_hysteresis(self):
        self.start()
        sensor, output = self.connect(), self.connect()
        sensor.sendall(frame(REG,2)+frame(6,2,bytes([88])))
        self.expect('SENSOR_ERROR ESP002 check D2, VCC, GND')
        output.settimeout(4)
        output.sendall(frame(REG,3)+frame(10,3,bytes([0])))
        with output.makefile('rb') as stream:
            # Missing DHT data keeps the alarm flag set independently.
            self.assertEqual(stream.read(10),frame(9,3,bytes([128])))
            for light, target in [(82,0),(80,20),(82,20),(85,0)]:
                sensor.sendall(frame(HEART,2)+frame(6,2,bytes([light])))
                output.sendall(frame(HEART,3))
                self.assertEqual(stream.read(10),frame(9,3,bytes([128|target])))

    def test_clock(self):
        self.start()
        sock = self.connect()
        request = frame(7, 1)
        sock.sendall(frame(REG, 1) + request[:5])
        self.expect('ONLINE ESP001')
        sock.sendall(request[5:] + frame(HEART, 1) + request)
        for _ in range(2):
            response = sock.recv(13, socket.MSG_WAITALL)
            self.assertEqual(len(response), 13)
            self.assertEqual(response, frame(8, 1, response[8:12]))
            ms, = struct.unpack('!I', response[8:12])
            self.assertLess(ms, 86400000)
            expected = (int(time.time()*1000)+28800000) % 86400000
            self.assertLess(abs((ms-expected+43200000)%86400000-43200000), 2000)
        sock.sendall(frame(DATA, 1, struct.pack('!hH', 235, 568)))
        self.expect('DATA ESP001 23.5 C 56.8 %')

    def test_stream(self):
        self.start()
        sock = self.connect()
        for b in frame(REG, 1):
            sock.sendall(bytes([b]))
            time.sleep(.01)
        self.expect('ONLINE ESP001')
        data = frame(DATA, 1, struct.pack('!hH', -12, 451))
        bad = data[:-1] + bytes([data[-1] ^ 1])
        sock.sendall(b'noise\xaa\x55\x01\x02\x00\x01\xff\xff' + bad + data*2 + data[:6])
        self.expect('DATA ESP001 -1.2 C 45.1 %')
        sock.sendall(data[6:])
        self.command('list')
        self.expect('TOTAL 1')
        dup = self.connect()
        dup.sendall(frame(REG, 1))
        self.assertEqual(dup.recv(1), b'')
        sock.shutdown(socket.SHUT_WR)
        self.expect('OFFLINE ESP001 disconnected')
        self.assertEqual(self.lines.count('DATA ESP001 -1.2 C 45.1 %'), 3)

    def test_sensor_failure(self):
        self.start()
        sock = self.connect()
        sock.sendall(frame(REG, 1) + frame(DATA, 1, struct.pack('!hH', 231, 500)))
        self.expect('DATA ESP001 23.1 C 50.0 %')
        sock.sendall(frame(6, 1))
        self.expect('SENSOR_ERROR ESP001 check D2, VCC, GND')
        self.command('list')
        self.expect('TOTAL 1')
        self.assertFalse(any(' C ' in line for line in self.lines if line.startswith('ESP001 ')))
        sock.sendall(frame(DATA, 1, struct.pack('!hH', 232, 510)))
        self.expect('DATA ESP001 23.2 C 51.0 %')

    def test_dht_error_with_light(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'light.db'
            self.start(database=path)
            sock=self.connect()
            sock.sendall(frame(REG,2)+frame(6,2,bytes([42])))
            self.expect('SENSOR_ERROR ESP002 check D2, VCC, GND')
            with sqlite3.connect(path) as db:
                now=int(time.time())
                d=snapshot(db,now,600)['devices'][1]
                self.assertEqual(d['light'],42)
                self.assertEqual(d['points'],[])
                self.assertIn(b'ESP002,,,42',export(db,now,600))

    def test_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.db'
            self.start(database=path)
            sock = self.connect()
            sock.sendall(frame(REG, 1) + frame(DATA, 1, struct.pack('!hH', -14, 502)))
            self.expect('DATA ESP001 -1.4 C 50.2 %')
            db = sqlite3.connect(path)
            now = int(time.time())
            view = snapshot(db, now, 600)['devices']
            self.assertEqual(view[0]['latest'][1:], (-1.4, 50.2))
            self.assertEqual(view[1]['status'], 'offline')
            self.assertIn(b'ESP001,-1.4,50.2', export(db, now, 600))
            sock.sendall(frame(6, 1))
            self.expect('SENSOR_ERROR ESP001 check D2, VCC, GND')
            self.assertEqual(snapshot(db, now, 600)['devices'][0]['status'], 'error')
            self.command('quit')
            self.server.wait(timeout=3)
            self.start(database=path)
            view = snapshot(db, int(time.time()), 600)['devices'][0]
            self.assertEqual(view['status'], 'offline')
            self.assertEqual(view['summary'][0], 1)
            self.assertEqual(snapshot(db, now+601, 600)['devices'][0]['summary'][0], 0)
            db.close()

    def test_idle_heartbeat(self):
        self.start()
        active = self.connect()
        active.sendall(frame(REG, 1))
        sock = self.connect()
        sock.sendall(frame(REG, 2))
        self.expect('ONLINE ESP002')
        for _ in range(3):
            time.sleep(4)
            active.sendall(frame(HEART, 1))
        self.expect('OFFLINE ESP002 heartbeat timeout', 6)
        self.assertEqual(sock.recv(1), b'')
        self.command('list')
        self.expect('TOTAL 1')


if __name__ == '__main__':
    unittest.main(verbosity=2)
