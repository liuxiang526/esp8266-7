import sqlite3
import unittest

import sync
from server import snapshot


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        sync.init(self.db)
        self.msg=dict(mode='live',rows=[[1,200,182,365]],states=[[1,200,'ok']])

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

    def test_validation(self):
        for bad in [dict(mode='demo'),dict(rows=[[1,200,200,1001]]),dict(states=[[3,200,'ok']]),
                    dict(rows=[[1,400,1,2]]),dict(rows=None)]:
            with self.assertRaises(ValueError):
                sync.receive(self.db,{**self.msg,**bad},201)
        self.assertEqual(self.db.execute('SELECT count(*) FROM readings').fetchone()[0],0)
