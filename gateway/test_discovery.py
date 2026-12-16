import ipaddress
import socket
import subprocess
import unittest
import time
import threading
from contextlib import closing

from discovery import Discovery, Simulation, parse_reply
from nodes import simulate


class DiscoveryTests(unittest.TestCase):
    def test_reject_invalid(self):
        net = ipaddress.ip_network('127.0.0.0/8')
        token = b'0123456789abcdef'
        valid = b'ESP7! '+token+b' 2'
        for packet in (b'',valid+b'x',valid[:-1]+b'3',valid.replace(b'0',b'1')):
            self.assertIsNone(parse_reply(packet,'127.0.0.12',net,token))
        self.assertIsNone(parse_reply(valid,'192.168.137.1',net,token))
        self.assertEqual(parse_reply(valid,'127.0.0.12',net,token),2)

    def test_loopback_broadcast(self):
        with closing(socket.socket(socket.AF_INET,socket.SOCK_DGRAM)) as sock:
            sock.bind(('127.255.255.255',0))
            port=sock.getsockname()[1]
        proc=subprocess.Popen(['./gateway','127.0.0.1','0'],stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE,text=True)
        self.addCleanup(self.stop,proc)
        first=proc.stdout.readline()
        tcp=int(first.rsplit(':',1)[1])
        lines=[]
        threading.Thread(target=lines.extend,args=(proc.stdout,),daemon=True).start()
        sim=Simulation(simulate,port)
        sim.start()
        self.addCleanup(sim.close)
        probe=Discovery('127.0.0.1/8',tcp,port)
        def scan():
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
                sock.bind(('127.0.0.1',0))
                probe.scan(sock)
        def wait_for(msg,count=1):
            for _ in range(60):
                if sum(line.startswith(msg) for line in lines)>=count:
                    return
                time.sleep(.05)
            self.fail((msg,lines))
        scan()
        self.assertEqual({v['ip'] for v in probe.snapshot().values()},
                         {'127.0.0.11','127.0.0.12'})
        wait_for('DATA ESP001')
        wait_for('DATA ESP002')
        sim.pause(1,True)
        wait_for('OFFLINE ESP001')
        probe.results.clear()
        scan()
        self.assertEqual(set(probe.snapshot()),{'2'})
        sim.pause(1,False)
        time.sleep(.1)
        scan()
        wait_for('DATA ESP001',2)
        self.assertEqual(lines.count('ONLINE ESP002\n'),1)

    @staticmethod
    def stop(proc):
        print('quit',file=proc.stdin,flush=True)
        proc.wait(timeout=4)
        proc.stdin.close()
        proc.stdout.close()
