#!/usr/bin/env python3
"""Verify actual guest probe readbacks; this never certifies a compositor frame."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
from PIL import Image

ROOT = Path(__file__).resolve().parents[4]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('attempt', type=Path)
    args = parser.parse_args()
    report = json.loads((args.attempt / 'bridge-report.json').read_text())
    assert report['software_fallback'] is False and 'Intel' in report['gpu']
    paths = {name: ROOT / 'build/beer-system' / name for name in ['owned-rotating.metallib', 'owned-half.metallib']}
    hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}
    q = lambda value: struct.unpack('e', struct.pack('e', value))[0]
    half_expected = (0, round(q(q(1 / 3) + q(1 / 3)) * 255),
                     round(q(q(q(1 / 3) * q(1 / 3)) / q(2)) * 255), 255)
    counts = {'source': 0, 'indexed': 0, 'named': 0, 'half': 0}
    per_uid = {uid: dict(counts) for uid in [0, 501]}
    callers = set()
    for frame in report['frames']:
        assert frame['compiler_workers_during_draw'] == 0
        uid = frame['broker_uid']
        if uid not in {0, 501}:
            continue
        path = Path(frame['png'])
        assert path.resolve().is_relative_to(args.attempt.resolve())
        rgba = Image.open(path).convert('RGBA')
        assert hashlib.sha256(rgba.tobytes()).hexdigest() == frame['rgba_sha256']
        packet = json.loads((path.parent / 'command.json').read_text())
        mode = 'source'
        if frame['compiled_air']:
            if frame.get('guest_process') != 'beer-system-probe':
                continue
            assert isinstance(frame['guest_pid'], int) and frame['guest_pid'] > 0
            callers.add((uid, frame['guest_pid'], frame['guest_process']))
            if frame['source_sha256'] == hashes['owned-half.metallib']:
                mode = 'half'
                assert rgba.size == (512, 512) and rgba.getpixel((256, 256)) == half_expected
            else:
                assert frame['source_sha256'] == hashes['owned-rotating.metallib']
                constants = packet['constants']['fragment']
                if 'name:beer_mode' in constants:
                    mode = 'named'
                    assert constants['name:beer_mode'] == {'type': 'bool', 'value': 1}
                    assert rgba.size == (384, 256) and rgba.getpixel((192, 128)) == (255, 0, 255, 255)
                else:
                    mode = 'indexed'
                    assert constants['7'] == {'type': 'bool', 'value': 0}
        if mode in {'source', 'indexed'}:
            index = round(packet['angle'] / (math.pi / 2))
            assert index in {0, 1, 2} and rgba.size == (512, 512)
            reference = Image.open(ROOT / f'run/verification/metal-rotations/frame-{index}.ppm').convert('RGBA')
            assert rgba.tobytes() == reference.tobytes()
        counts[mode] += 1
        per_uid[uid][mode] += 1
    assert counts == {'source': 6, 'indexed': 6, 'named': 6, 'half': 6}, counts
    assert all(count == {'source': 3, 'indexed': 3, 'named': 3, 'half': 3} for count in per_uid.values()), per_uid
    assert {uid for uid, _, _ in callers} == {0, 501}
    assert all(not p['metal2vulkan_used'] for p in report['compiled_pipelines'])
    status_path = args.attempt / 'status.json'
    if status_path.exists():
        assert json.loads(status_path.read_text())['guest_panic'] is False
    proof = {'passed': True, 'scope': 'full-system root/mobile Beer-owned compiled-AIR probes; not iOS UI',
             'gpu': report['gpu'], 'frames': counts, 'compiled_air_frames': 18,
             'per_broker_uid': per_uid,
             'guest_reported_callers': sorted(callers), 'broker_verified_uids': [0, 501],
             'compiler_workers_during_draw': 0, 'metal2vulkan_used': False, 'ios_ui_rendered': False,
             'air_compiler_stats': report['air_compiler_stats'], 'observed_errors': report['errors']}
    (args.attempt / 'compiled-proof.json').write_text(json.dumps(proof, indent=2) + '\n')
    print(json.dumps(proof, indent=2))


if __name__ == '__main__':
    main()
