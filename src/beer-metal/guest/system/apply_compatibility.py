#!/usr/bin/env python3
"""Apply only a guarded loader diagnostic update and baseband compatibility.

Uses the existing APFS helper's offline check, complete-file preflight, rollback
and verification. No software-rendering or Metal-disabling patch is selected.
"""
import argparse
import fcntl
import importlib.util
import json
from pathlib import Path
import re
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[4]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def records(path):
    result = []
    with path.open('rb') as stream:
        while header := stream.read(12):
            assert len(header) == 12
            offset, size = struct.unpack('<QI', header)
            data = stream.read(size)
            assert len(data) == size
            result.append((offset, data))
    return result


def write_records(path, items):
    with path.open('wb') as stream:
        for offset, data in items:
            stream.write(struct.pack('<QI', offset, len(data)) + data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authenticate-hook', action='store_true')
    args = parser.parse_args()
    lab = ROOT / 'ui-lab/system-metal-hook'
    image = lab / 'state/nvme.1.raw'
    original = ROOT / 'ui-lab/full-boot-low-memory/dyld_shared_cache_arm64e'
    helper = module('apfs_patch', ROOT / 'src/linux-restore-reference/scripts/linux-apfs/patch-filesystem.py')
    digest_helper = module('hook_install', Path(__file__).with_name('install_test.py'))
    session_lock = (lab / 'system-test.lock').open('a')
    fcntl.flock(session_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    helper.require_offline(image)
    work = lab / ('ptrauth-hook-compatibility' if args.authenticate_hook else 'baseband-loader-compatibility')
    work.mkdir(exist_ok=False)
    initial = json.loads((lab / 'installation/manifest.json').read_text())
    prior_dir = lab / ('baseband-loader-compatibility' if args.authenticate_hook else 'installation')
    prior = json.loads((prior_dir / 'manifest.json').read_text())
    assert prior['status'] == 'verified' and prior['software_rendering_patches'] is False
    assert helper.digest(original) == initial['files'][0]['before_sha256']
    old_diff = prior_dir / 'cache.diff'
    old_hook = records(old_diff)
    assert digest_helper.modified_digest(original, old_diff) == prior['files'][0]['after_sha256']
    plan = subprocess.check_output([str(ROOT / 'bin/telephony-plan'), str(original)], text=True)
    (work / 'telephony-plan.txt').write_text(plan)
    telephony = []
    for line in plan.splitlines():
        match = re.fullmatch(r'\s*(0x[0-9a-f]+):\s*(.*?)\s*', line)
        if match:
            telephony.append((int(match[1], 16), bytes(int(x, 16) for x in match[2].split())))
    # Pin the four records for this cache; do not accept another patch family.
    assert dict(telephony) == {0x12838aa4: bytes.fromhex('c0035fd6'),
                              0x59e6ac6c: bytes(4), 0x59e6ac70: bytes(4), 0x59e6ac74: bytes(4)}
    hook_dir = lab / ('hook-authenticated' if args.authenticate_hook else 'hook-diagnostics')
    if args.authenticate_hook:
        previous = (lab / 'hook-diagnostics/hook.bin').read_bytes()
        current = (hook_dir / 'hook.bin').read_bytes()
        raw_call = bytes.fromhex('00003fd6')
        assert previous.count(raw_call) == 1
        index = previous.index(raw_call)
        assert current == previous[:index] + bytes.fromhex('1f083fd6') + previous[index+4:], 'unexpected trampoline change'
    combined = sorted(records(hook_dir / 'cache.diff') + telephony)
    assert all(a + len(data) <= b for (a, data), (b, _) in zip(combined, combined[1:]))
    write_records(work / 'cache.diff', combined)
    undo = []
    with original.open('rb') as stream:
        for offset, data in combined:
            stream.seek(offset)
            previous = bytearray(stream.read(len(data)))
            for old_offset, old_data in old_hook:
                begin = max(offset, old_offset)
                end = min(offset + len(data), old_offset + len(old_data))
                if begin < end:
                    previous[begin-offset:end-offset] = old_data[begin-old_offset:end-old_offset]
            undo.append((offset, bytes(previous)))
    write_records(work / 'cache.undo', undo)
    ep = [str(ROOT / 'bin/extent-probe'), '-img', str(image), '-base', '24576', '-vol', 'role:system']
    runtime_files = []
    for name, guest in [('libBeerSystem.dylib', '/usr/lib/libBeerSystem.dylib'),
                        ('beer-system-probe', '/usr/bin/beer-system-probe'),
                        ('beer-metal-broker', '/usr/libexec/beer-metal-broker')]:
        check = work / (name + '.verified')
        helper.run(*ep, '-extract', guest + '=' + str(check))
        expected = helper.digest(ROOT / 'build/beer-system' / name)
        assert helper.digest(check) == expected, 'installed bytes differ: ' + name
        runtime_files.append({'path': guest, 'sha256': expected})
        check.unlink()
    manifest = {'image': str(image), 'base': 24576, 'volume': 'role:system', 'status': 'prepared',
                'software_rendering_patches': False,
                'rendering_change': 'same Beer Metal factory interception, with caller/dlerror diagnostics' + (' and authenticated dlsym call' if args.authenticate_hook else ''),
                'non_rendering_patches': ['Inferno LibTelephonyUtilDynamicPatches: absent-baseband compatibility'],
                'runtime_files_verified': runtime_files,
                'trustcache_sha256': helper.digest(lab / 'beer-system.trustcache'),
                'files': [{'name': 'cache', 'path': helper.DSC, 'size': original.stat().st_size,
                           'before_sha256': prior['files'][0]['after_sha256'],
                           'after_sha256': digest_helper.modified_digest(original, work / 'cache.diff'),
                           'records': len(combined)}]}
    helper.atomic_save_manifest(work, manifest)
    print('PREFLIGHT_AND_APPLY', work, flush=True)
    with image.open('r+b') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        helper.require_offline(image)
        helper.apply_patches(ep, work, manifest)
    print('VERIFIED', work, flush=True)


if __name__ == '__main__':
    main()
