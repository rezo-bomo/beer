#!/usr/bin/env python3
"""Exercise the actual broker against a pseudoterminal and Unix-socket clients."""
import json
import os
from pathlib import Path
import pty
import re
import select
import socket
import subprocess
import tempfile
import time
import tty

HERE = Path(__file__).resolve().parent


def main():
    results = []
    with tempfile.TemporaryDirectory(prefix='beer-broker-test-') as temp:
        exe = str(Path(temp) / 'broker')
        subprocess.run(['cc', '-O2', '-Wall', '-Wextra', '-Werror',
                        str(HERE.parent / 'guest/system/metal_broker.c'), '-o', exe], check=True)

        def run(allowed, exercise):
            master, slave = pty.openpty()
            tty.setraw(slave)
            path = str(Path(temp) / 'broker.sock')
            process = subprocess.Popen([exe, path, os.ttyname(slave), str(allowed)])

            def uart_line():
                data = b''
                deadline = time.monotonic() + 5
                while not data.endswith(b'\n'):
                    assert select.select([master], [], [], max(0, deadline - time.monotonic()))[0], 'UART timeout'
                    data += os.read(master, 1)
                return data

            try:
                assert uart_line() == b'BEER_BROKER READY\n'
                exercise(master, path, uart_line)
                assert process.poll() is None, 'broker exited during RPC'
            finally:
                process.terminate()
                process.wait(timeout=5)
                os.close(master)
                os.close(slave)

        def round_trips(master, path, line):
            for index, status in [(1, 'OK'), (2, 'ERROR'), (3, 'OK')]:
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(5)
                    client.connect(path)
                    packet = b'BEER_SUBMIT:16384:00000000:' + b'x' * 16384 + b'\n'
                    client.sendall(packet[:7])
                    client.sendall(packet[7:])
                    identity = re.fullmatch(rb'BEER_BROKER CLIENT uid=(\d+) token=(\d+)\n', line())
                    assert identity and int(identity[1]) == os.getuid()
                    token = int(identity[2])
                    assert line() == packet
                    if index == 1:
                        os.write(master, f'BEER_BROKER_RETRY:{token}\n'.encode())
                        assert line() == packet, 'retry changed the request bytes'
                    reply = f'BEER_REPLY:{index}:{status}:test-fence\n'.encode()
                    # A stale fence reply must never complete a later caller's request.
                    stale = f'BEER_BROKER_REPLY:{token-1}:'.encode() + reply
                    os.write(master, b'kernel console noise\n' + stale + f'BEER_BROKER_REPLY:{token}:'.encode() + reply)
                    assert client.recv(1024) == reply
            results.append('three 16 KiB fragmented RPCs preserve OK/ERROR replies, retransmit identical bytes on retry, and ignore stale fence tokens')

        def rejected(master, path, line):
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(5)
                client.connect(path)
                client.sendall(b'BEER_SUBMIT:0:0:\n')
                try:
                    assert client.recv(1024) == b''
                except ConnectionResetError:
                    pass
            assert not select.select([master], [], [], .1)[0]
            results.append('unauthorized UID rejected without UART forwarding')

        run(os.getuid(), round_trips)
        if os.getuid() != 0:
            run(os.getuid() + 1, rejected)
        else:
            results.append('UID rejection skipped: root is always authorized')
    print(json.dumps({'passed': results, 'scope': 'Linux socket/UART integration; no Darwin guest or GPU claim'}, indent=2))


if __name__ == '__main__':
    main()
