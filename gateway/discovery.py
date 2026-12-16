"""UDP discovery for the Windows hotspot and the isolated Linux loopback demo."""
import asyncio
import ipaddress
import json
import os
import re
import secrets
import socket
import threading
import time
from pathlib import Path

PORT = 18084
PERIOD = 5
TTL = 15
SPOOL = Path(__file__).with_name('.hotspot-discovery.json')
LOOPBACK = '127.255.255.255'
QUERY = re.compile(rb'ESP7\? ([0-9a-f]{16}) ([1-9][0-9]{0,4})')
REPLY = re.compile(rb'ESP7! ([0-9a-f]{16}) ([12])')


def parse_reply(packet, peer, network, token):
    match = REPLY.fullmatch(packet)
    if not match or match[1] != token or ipaddress.ip_address(peer) not in network:
        return None
    return int(match[2])


class Discovery:
    def __init__(self, interface, tcp_port, udp_port=PORT):
        self.address = ipaddress.ip_interface(interface)
        self.tcp_port = tcp_port
        self.udp_port = udp_port
        self.results = {}
        self.lock = threading.Lock()
        self.stop = threading.Event()

    def snapshot(self):
        with self.lock:
            return dict(self.results)

    def scan(self, sock):
        token = secrets.token_hex(8).encode()
        target = str(self.address.network.broadcast_address)
        start = time.monotonic()
        sock.sendto(b'ESP7? ' + token + b' ' + str(self.tcp_port).encode(),
                    (target, self.udp_port))
        received = set()
        while not self.stop.is_set() and len(received) < 2:
            remaining = 2 - (time.monotonic()-start)
            if remaining <= 0:
                break
            sock.settimeout(remaining)
            try:
                packet, (peer, _) = sock.recvfrom(128)
            except TimeoutError:
                break
            node = parse_reply(packet, peer, self.address.network, token)
            if not node or node in received:
                continue
            received.add(node)
            result = dict(ip=peer, seen=int(time.time()),
                          ms=round((time.monotonic()-start)*1000, 1))
            with self.lock:
                self.results[str(node)] = result

    def run(self, spool=False):
        while not self.stop.is_set():
            start = time.monotonic()
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    sock.bind((str(self.address.ip), 0))
                    self.scan(sock)
                if spool:
                    tmp = SPOOL.with_suffix('.tmp')
                    tmp.write_text(json.dumps(self.snapshot()), encoding='ascii')
                    os.replace(tmp, SPOOL)
            except OSError as exc:
                print('UDP discovery:', exc, flush=True)
            self.stop.wait(max(0, PERIOD-(time.monotonic()-start)))


def hotspot_results():
    try:
        return json.loads(SPOOL.read_text(encoding='ascii'))
    except (OSError, ValueError):
        return {}


class SimulatedSensor(asyncio.DatagramProtocol):
    """A simulated node learns the TCP destination exclusively from the probe."""
    def __init__(self, node, connect):
        self.node = node
        self.connect = connect
        self.target = self.task = None
        self.paused = False

    def datagram_received(self, packet, addr):
        match = QUERY.fullmatch(packet)
        if self.paused or not match or addr[0] != '127.0.0.1':
            return
        port = int(match[2])
        if port > 65535:
            return
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reply:
            reply.bind((f'127.0.0.{10+self.node}', 0))
            reply.sendto(b'ESP7! ' + match[1] + b' ' + str(self.node).encode(), addr)
        if self.target != (addr[0], port) or self.task is None or self.task.done():
            self.pause(False)
            self.target = addr[0], port
            self.task = asyncio.create_task(self.connect(addr[0], port, self.node))

    def pause(self, paused):
        self.paused = paused
        if self.task:
            self.task.cancel()
            self.task = None


class Simulation:
    def __init__(self, connect, udp_port=PORT):
        self.loop = asyncio.new_event_loop()
        self.sensors = {n: SimulatedSensor(n, connect) for n in (1, 2)}
        self.udp_port = udp_port
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)

    async def bind(self):
        self.transports = []
        for sensor in self.sensors.values():
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((LOOPBACK, self.udp_port))
            sock.setblocking(False)
            transport, _ = await self.loop.create_datagram_endpoint(lambda: sensor, sock=sock)
            self.transports.append(transport)

    def start(self):
        self.loop.run_until_complete(self.bind())
        self.thread.start()

    def pause(self, node, paused):
        self.loop.call_soon_threadsafe(self.sensors[node].pause, paused)

    async def shutdown(self):
        for transport in self.transports:
            transport.close()
        tasks = [s.task for s in self.sensors.values() if s.task]
        for sensor in self.sensors.values():
            sensor.pause(True)
        await asyncio.gather(*tasks, return_exceptions=True)

    def close(self):
        asyncio.run_coroutine_threadsafe(self.shutdown(), self.loop).result(5)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)
        self.loop.close()
