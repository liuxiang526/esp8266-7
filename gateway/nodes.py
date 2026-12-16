"""Three simulated nodes. Only the gateway is written in C."""
import argparse
import asyncio
import math
import struct
from functools import reduce
from operator import xor

REG, DATA, HEART, CONTROL, ACK = range(1, 6)


def frame(kind, node, payload=b''):
    header = struct.pack('!HBBHH', 0xaa55, 1, kind, node, len(payload))
    data = header + payload
    return data + bytes([reduce(xor, data)])


async def report(writer, node):
    tick = 0
    while True:
        writer.write(frame(HEART, node))
        if node != 3:
            temp = (230 if node == 1 else 180) + round(12 * math.sin(tick / 3))
            rh = (480 if node == 1 else 650) + round(20 * math.cos(tick / 4))
            writer.write(frame(DATA, node, struct.pack('!hH', temp, rh)))
        await writer.drain()
        tick += 1
        await asyncio.sleep(5)


async def receive(reader, writer, node):
    while True:
        msg = await reader.readexactly(10)
        if node != 3 or msg[8] > 1 or msg != frame(CONTROL, 3, msg[8:9]):
            raise ValueError("unexpected command")
        writer.write(frame(ACK, node, msg[8:9]))
        await writer.drain()


async def simulate(host, port, node):
    while True:
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(host, port), timeout=4)
            try:
                writer.write(frame(REG, node))
                if node == 3:
                    writer.write(frame(ACK, 3, b'\0'))
                tasks = [asyncio.create_task(report(writer, node)),
                         asyncio.create_task(receive(reader, writer, node))]
                try:
                    await asyncio.gather(*tasks)
                finally:
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
            finally:
                writer.close()
                await writer.wait_closed()
        except (OSError, EOFError, ValueError, asyncio.TimeoutError):
            await asyncio.sleep(2)
        print(f'ESP{node:03} reconnecting', flush=True)


async def relay(stream):
    async for line in stream:
        print(line.decode().rstrip(), flush=True)


async def run(args):
    proc = None
    if args.demo:
        # Inherit stdin so the operator can control the gateway directly.
        proc = await asyncio.create_subprocess_exec(
            './gateway', args.host, str(args.port), stdout=asyncio.subprocess.PIPE)
        ready = await proc.stdout.readline()
        if not ready:
            return await proc.wait()
        print(ready.decode().rstrip(), flush=True)
        args.port = int(ready.rsplit(b':', 1)[1])
    tasks = [asyncio.create_task(simulate(args.host, args.port, n)) for n in range(1, 3 if args.sensors_only else 4)]
    try:
        if proc:
            await relay(proc.stdout)
            return await proc.wait()
        else:
            await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if proc and proc.returncode is None:
            proc.terminate()
            await proc.wait()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--sensors-only', action='store_true')
    parser.add_argument('--demo', action='store_true')
    try:
        raise SystemExit(asyncio.run(run(parser.parse_args())))
    except KeyboardInterrupt:
        pass
