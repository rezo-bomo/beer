#!/usr/bin/env python3
"""Verify installed own binaries against the prepared payload before a boot."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
from macho_support import cdhashes

ROOT = Path(__file__).resolve().parents[4]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    lab = ROOT / 'ui-lab/system-metal-hook'
    image = lab / 'state/nvme.1.raw'
    spec = importlib.util.spec_from_file_location('apfs_check', ROOT / 'src/linux-restore-reference/scripts/linux-apfs/patch-filesystem.py')
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    checker.require_offline(image)
    payload = json.loads((lab / 'installer-manifest.json').read_text())
    expected_hashes = set(payload['hashes'].values())
    trust_hash = digest(lab / 'beer-system.trustcache')
    assert trust_hash == payload['system_trustcache_sha256'], 'trust cache differs from prepared payload'
    files = []
    assets = []
    with tempfile.TemporaryDirectory(prefix='runtime-verification-', dir=lab) as temporary:
        for name, guest in [('libBeerSystem.dylib', '/usr/lib/libBeerSystem.dylib'),
                            ('beer-system-probe', '/usr/bin/beer-system-probe'),
                            ('beer-metal-broker', '/usr/libexec/beer-metal-broker')]:
            expected = payload['runtime_sha256s'][name]
            assert digest(ROOT / 'build/beer-system' / name) == expected, 'build changed since packaging: ' + name
            extracted = Path(temporary) / name
            subprocess.run([str(ROOT / 'bin/extent-probe'), '-img', str(image), '-base', '24576',
                            '-vol', 'role:system', '-extract', guest + '=' + str(extracted)], check=True, stdout=subprocess.DEVNULL)
            assert digest(extracted) == expected, 'installed bytes differ: ' + name
            hashes = {arch: value.hex() for arch, value in cdhashes(extracted).items()}
            assert set(hashes.values()) <= expected_hashes, 'slice hash absent from prepared trust cache: ' + name
            files.append({'guest_path': guest, 'sha256': expected, 'slice_cdhashes': hashes})
        for guest, expected in payload.get('assets', {}).items():
            assets_map = {'/usr/share/beer-rotating.metallib': 'owned-rotating.metallib',
                          '/usr/share/beer-half.metallib': 'owned-half.metallib'}
            assert guest in assets_map
            extracted = Path(temporary) / assets_map[guest]
            subprocess.run([str(ROOT / 'bin/extent-probe'), '-img', str(image), '-base', '24576',
                            '-vol', 'role:system', '-extract', guest + '=' + str(extracted)], check=True, stdout=subprocess.DEVNULL)
            assert digest(extracted) == expected, 'installed asset differs: ' + guest
            assert digest(ROOT / 'build/beer-system' / assets_map[guest]) == expected, 'local shader mirror changed'
            assets.append({'guest_path': guest, 'sha256': expected})
    report = {'status': 'verified', 'scope': 'own binaries match prepared payload; no UI rendering claim',
              'image': str(image), 'trustcache_sha256': trust_hash, 'files': files, 'assets': assets}
    target = lab / 'runtime-installation.json'
    pending = target.with_suffix('.pending')
    pending.write_text(json.dumps(report, indent=2) + '\n')
    pending.replace(target)
    print('RUNTIME_PAYLOAD_VERIFIED', target)


if __name__ == '__main__':
    main()
