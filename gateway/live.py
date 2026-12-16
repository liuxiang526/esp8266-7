"""Windows hotspot TCP bridge to the real WSL gateway. Never launches nodes.py."""
import ipaddress
from discovery import Discovery
import os
from pathlib import Path
import socket
import subprocess
import threading

ROOT = Path(__file__).resolve().parent
WSL = ['wsl.exe', '-d', 'Ubuntu-24.04', '--']
HOTSPOT = '192.168.137.1'
NET = ipaddress.ip_network('192.168.137.0/24')


def copy_stream(src, dst):
    try:
        while chunk := src.recv(4096):
            dst.sendall(chunk)
    except OSError:
        pass
    finally:
        for sock in (src, dst):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def bridge(client, address):
    with client:
        try:
            with socket.create_connection(address, timeout=3) as upstream:
                upstream.settimeout(None)
                back = threading.Thread(target=copy_stream, args=(upstream, client), daemon=True)
                back.start()
                copy_stream(client, upstream)
                back.join()
        except OSError as exc:
            print("WSL unavailable:", exc, flush=True)


def accept_clients(listener, address):
    while True:
        try:
            client, peer = listener.accept()
        except OSError:
            return
        if ipaddress.ip_address(peer[0]) not in NET:
            client.close()
            continue
        print("HOTSPOT", peer[0], flush=True)
        threading.Thread(target=bridge, args=(client, address), daemon=True).start()


def main():
    os.chdir(ROOT)
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind((HOTSPOT, 18080))
        except OSError as exc:
            raise SystemExit(f"Check Windows hotspot {HOTSPOT} and port 18080: {exc}")
        subprocess.run(WSL + ['make', 'gateway'], check=True)
        # Bind to the WSL NAT interface only, never the campus WLAN.
        raw = subprocess.check_output(WSL + ['ip', '-4', '-o', 'addr', 'show', 'eth0'])
        host = str(ipaddress.ip_interface(raw.decode().split('inet ')[1].split()[0]).ip)
        with subprocess.Popen(WSL + ['python3', 'server.py', host, '18081']) as proc:
            try:
                listener.listen(8)
                print(f"REAL ONLY {HOTSPOT}:18080 -> {host}:18081", flush=True)
                threading.Thread(target=accept_clients, args=(listener, (host, 18081)),
                                 daemon=True).start()
                scanner = Discovery(f'{HOTSPOT}/{NET.prefixlen}', 18080)
                threading.Thread(target=scanner.run, kwargs={'spool': True}, daemon=True).start()
                try:
                    return proc.wait()
                finally:
                    scanner.stop.set()
            except KeyboardInterrupt:
                proc.terminate()
                return proc.wait()


if __name__ == '__main__':
    raise SystemExit(main())
