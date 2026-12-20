import sqlite3
import unittest

import sync
import control
from server import snapshot, Sessions
from unittest.mock import patch


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        sync.init(self.db)
        self.msg=dict(mode='live',rows=[[1,200,182,365]],states=[[1,200,'ok']])

    def test_output_policy(self):
        db=self.db
        control.init(db)
        report={'1':[100,40,0,1],'2':[100,1,0,18]}
        control.exchange(db,report,100)
        def change(key,value,version=0):
            return control.change(db,dict(key=key,value=value,version=version),100)
        self.assertIsNone(change('fan',2,1))
        for key,value in [('fan',True),('lamp',101),('sleep',2),('start',11),('start',36),('other',0)]:
            with self.assertRaises(ValueError):
                change(key,value)
        self.assertEqual(change('fan',2)['desired']['until'],700)
        self.assertEqual(change('sleep',1,1)['desired']['lamp'],-1)
        self.assertIsNone(change('lamp',60,2))
        self.assertEqual(control.state(db,110)['desired']['fan'],1)
        self.assertEqual(control.exchange(db,{},110)['fan'],1)
        self.assertIsNone(change('fan',2,3))
        self.assertEqual(change('fan',1,3)['desired']['fan'],1)
        with self.assertRaises(ValueError):
            control.exchange(db,{'2':[100,3,1,18]},101)

    def test_retries_and_stale_data(self):
        sync.receive(self.db,self.msg,201)
        sync.receive(self.db,self.msg,201)
        sync.receive(self.db,dict(mode='live',rows=[[1,100,220,300]],states=[[1,100,'ok']]),201)
        d=snapshot(self.db,201,600)['devices'][0]
        self.assertEqual(d['summary'][0],2)
        self.assertEqual(d['latest'],(200,18.2,36.5))
        self.assertEqual(d['status'],'ok')
        self.assertEqual(snapshot(self.db,220,600)['devices'][0]['status'],'offline')

    def test_light(self):
        for row in [[1,200,210,500,1],[2,200,210,500,101],[2,200,210,500,-1]]:
            with self.assertRaises(ValueError):
                sync.receive(self.db,dict(self.msg,rows=[row]),201)
        for light in (0,72,100):
            ts=200+light
            sync.receive(self.db,dict(self.msg,rows=[[2,ts,210,500,light]]),ts)
            self.assertEqual(snapshot(self.db,ts,600)['devices'][1]['light'],light)

    def test_partial_light(self):
        rows=[[2,101,211,500,0],[2,111,None,None,100]]
        sync.receive(self.db,dict(mode='live',rows=rows,states=[[2,111,'error']]),112)
        view=snapshot(self.db,112,600)['devices'][1]
        self.assertEqual(view['lightStats'],(0,50,100))
        self.assertEqual(view['lightPoints'],[(101,0),(111,100)])
        self.assertEqual(view['points'],[(101,21.1,50)])
        self.assertEqual(view['status'],'error')
        for row in [[2,115,None,100,50],[1,115,None,None,12],[2,115,None,None,True]]:
            with self.assertRaises(ValueError):
                sync.receive(self.db,dict(self.msg,rows=[row]),115)

    def test_sessions(self):
        sessions=Sessions()
        with patch('server.time.monotonic',return_value=1):
            a=sessions.issue('admin')
            b=sessions.issue('viewer')
            self.assertEqual(sessions.lookup(a, revoke=True),'admin')
            self.assertIsNone(sessions.lookup(a))
            self.assertEqual(sessions.lookup(b),'viewer')
        with patch('server.time.monotonic',return_value=30000):
            self.assertIsNone(sessions.lookup(b))

    def test_legacy_schema_and_sparse_history(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE readings(node,ts,temp,rh,PRIMARY KEY(node,ts))')
        db.execute('INSERT INTO readings VALUES(2,1,220,450)')
        sync.init(db)
        sync.init(db)
        rows=[[2,100,200,400,0],[2,106,220,500,99]]
        sync.receive(db,dict(mode='live',rows=rows,states=[]),120)
        view=snapshot(db,120,86400)['devices'][1]
        self.assertEqual(view['lightStats'],(0,49.5,99))
        self.assertEqual(view['lightPoints'],[(100,0),(106,99)])
        self.assertEqual(snapshot(db,800,600)['devices'][1]['lightPoints'],[])

    def test_validation(self):
        for bad in [dict(mode='demo'),dict(rows=[[1,200,200,1001]]),dict(states=[[3,200,'ok']]),
                    dict(rows=[[1,400,1,2]]),dict(rows=None)]:
            with self.assertRaises(ValueError):
                sync.receive(self.db,{**self.msg,**bad},201)
        self.assertEqual(self.db.execute('SELECT count(*) FROM readings').fetchone()[0],0)
