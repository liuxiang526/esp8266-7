"""Expose only the authenticated dashboard listener on the Windows hotspot."""
import socket
import sys
from live import HOTSPOT, NET, accept_clients


def main():
    if sys.argv[1:] not in (['demo'], ['live']):
        raise SystemExit('python gateway/mobile.py demo|live')
    dest = 8091 if sys.argv[1]=='demo' else 8090
    with socket.create_connection(('127.0.0.1',dest),timeout=3):
        pass
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind((HOTSPOT,18083))
        listener.listen(8)
        print(f'{sys.argv[1]} http://{HOTSPOT}:18083/ ({NET})', flush=True)
        accept_clients(listener, ('127.0.0.1',dest))


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
