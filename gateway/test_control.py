"""Check the actual cloud routes with temporary sessions and an isolated database."""
from http.client import HTTPConnection
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import control
import monitor
import server
import sync


class Routes(unittest.TestCase):
    def test_control_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'RECEIVER', True), \
                patch.object(server, 'DB', Path(tmp)/'test.db'), \
                server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
            with closing(sqlite3.connect(server.DB)) as db:
                sync.init(db)
                monitor.init(db)
                control.init(db)
            http.sessions=server.Sessions()
            http.upload_key='gateway-test'
            http.hosts=['127.0.0.1:'+str(http.server_port)]
            admin=http.sessions.issue('admin')
            viewer=http.sessions.issue('viewer')
            threading.Thread(target=http.serve_forever,daemon=True).start()

            def request(token, body, status, path='/api/control'):
                with closing(HTTPConnection('127.0.0.1',http.server_port,timeout=3)) as c:
                    c.request('POST' if body else 'GET',path,json.dumps(body) if body else None,
                              {'Authorization':'Bearer '+token,'Content-Type':'application/json'})
                    res=c.getresponse()
                    self.assertEqual(res.status,status)
                    return json.loads(res.read()) if status==200 else None

            try:
                now=int(time.time())
                msg=dict(mode='live',rows=[],states=[],report={'1':[now,55,0,0],'2':[now,1,0,18]})
                change=dict(key='fan',value=2,version=0)
                request(viewer,change,403)
                request('',change,403)
                request(admin,change,409)
                request(admin,msg,403,'/api/upload')
                request('gateway-test',msg,200,'/api/upload')
                request(admin,change,200)
                request(admin,change,409)
                self.assertEqual(request('gateway-test',msg,200,'/api/upload')['desired']['fan'],2)
                request(admin,dict(key='sleep',value=1,version=1),200)
                request(admin,dict(key='lamp',value=40,version=2),409)
                request(admin,dict(key='sleep',value=0,version=2),200)
                request(admin,dict(key='lamp',value=40,version=3),200)
                self.assertEqual(request(viewer,None,200,'/api/devices')['control']['desired']['lamp'],40)
            finally:
                http.shutdown()
