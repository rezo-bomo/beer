#!/usr/bin/env python3
"""Read committed Beer guest logs, pausing a live VM only for the read.

This never patches a filesystem. A committed log snapshot can lag guest memory.
Each inspection gets a new directory so stale extracted files cannot leak in.
"""
import argparse
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[4]
IMAGE = ROOT / 'ui-lab/system-metal-hook/state/nvme.1.raw'


@contextmanager
def readable(live):
    if not live:
        path = ROOT / 'src/linux-restore-reference/scripts/linux-apfs/patch-filesystem.py'
        spec = importlib.util.spec_from_file_location('offline_guard', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.require_offline(IMAGE)
        yield
        return
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(15)
        connection.connect(str(ROOT / 'run/system-metal-qmp.sock'))
        pid, _, _ = struct.unpack('3i', connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        arguments = (Path('/proc') / str(pid) / 'cmdline').read_bytes().split(b'\0')
        if not arguments[0].endswith(b'/qemu-system-aarch64') or not any(
                argument.startswith(b'file=' + os.fsencode(IMAGE) + b',') for argument in arguments):
            raise RuntimeError('QMP peer does not own the disposable Beer disk')
        with connection.makefile('rwb') as stream:
            json.loads(stream.readline())
            serial = 0

            def command(name):
                nonlocal serial
                serial += 1
                stream.write((json.dumps({'execute': name, 'id': serial}) + '\n').encode())
                stream.flush()
                while True:
                    response = json.loads(stream.readline())
                    if response.get('id') == serial:
                        if 'error' in response:
                            raise RuntimeError(response)
                        return response.get('return')

            command('qmp_capabilities')
            if not command('query-status')['running']:
                raise RuntimeError('Refusing to resume a VM paused by somebody else')
            command('stop')
            try:
                assert not command('query-status')['running']
                yield
            finally:
                command('cont')
                print('VM_RESUMED', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    records = []
    with readable(args.live):
        inventory = subprocess.check_output([str(ROOT / 'bin/apfs-list'), str(IMAGE), '/tmp'],
                                           env=dict(os.environ, APFS_VOLUME='role:data'), text=True)
        (args.output / 'inventory.txt').write_text(inventory)
        for line in inventory.splitlines():
            size, path = line.split('\t', 1)
            if not re.fullmatch(r'/tmp/beer-(?:metal-\d+|mobile-probe\.(?:stdout|stderr)|com\.apple\.(?:backboardd|SpringBoard)\.(?:stdout|stderr))\.log', path):
                continue
            if not 0 < int(size) < 1024 * 1024:
                continue
            target = args.output / Path(path).name
            subprocess.run([str(ROOT / 'bin/extent-probe'), '-img', str(IMAGE), '-base', '24576',
                            '-vol', 'role:data', '-extract', path + '=' + str(target)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            # Avoid dumping uncommitted/stale blocks as terminal control sequences.
            text = target.read_bytes().decode(errors='replace')
            calls = re.findall(r'BEER_SYSTEM_UNSUPPORTED [A-Za-z]+ selector=[A-Za-z0-9_:]+', text)
            providers = re.findall(r'BEER_SYSTEM_PROVIDER pid=\d+ process=[A-Za-z0-9_.-]+', text)
            libraries = re.findall(r'BEER_SYSTEM_COMPILED_LIBRARY unsupported file=(\S+)', text)
            records.append({'path': path, 'bytes': target.stat().st_size,
                            'providers': providers, 'unsupported': calls,
                            'compiled_libraries_refused': libraries})
    report = {'scope': 'committed diagnostic log snapshot; may lag live guest memory; no UI claim',
              'live_vm_paused_for_read': args.live, 'files': records}
    (args.output / 'inspection.json').write_text(json.dumps(report, indent=2) + '\n')
    unique = sorted({call for record in records for call in record['unsupported']})
    print(json.dumps({'files': len(records), 'unsupported': unique}, indent=2))


if __name__ == '__main__':
    main()
