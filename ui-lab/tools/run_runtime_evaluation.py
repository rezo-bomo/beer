#!/usr/bin/env python3
"""Bounded host test of compiled AIR on Intel; not guest or iOS UI rendering."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
from PIL import Image

ROOT = Path('/home/rezo_bomo/beer')
LIMIT = 500 * 1024 * 1024


def group_rss(group):
    total = 0
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            fields = (entry / 'stat').read_text().rsplit(')', 1)[1].split()
            if int(fields[2]) == group:
                total += int((entry / 'statm').read_text().split()[1]) * os.sysconf('SC_PAGE_SIZE')
        except (OSError, ValueError, IndexError):
            continue
    return total


def main():
    lab = ROOT / 'ui-lab/private-runtime-evaluation'
    lab.mkdir(exist_ok=True)
    output = lab / ('owned-run-' + str(time.time_ns()))
    output.mkdir()
    cache = lab / 'owned-shader-cache'
    shutil.rmtree(cache, ignore_errors=True)
    expected = lab / 'owned-render/gpu-readback.ppm'
    expected.unlink(missing_ok=True)
    env = dict(os.environ)
    env['PATH'] = str(ROOT / 'toolchain/llvm21-root/usr/lib/llvm-21/bin') + ':' + env.get('PATH', '')
    env['LD_LIBRARY_PATH'] = ':'.join(map(str, [ROOT / 'toolchain/vulkan-validation-current',
                                              ROOT / 'toolchain/llvm21-root/usr/lib/x86_64-linux-gnu',
                                              ROOT / 'toolchain/root/usr/lib/x86_64-linux-gnu']))
    env['VK_DRIVER_FILES'] = '/usr/share/vulkan/icd.d/intel_icd.json'
    env['VK_LAYER_PATH'] = str(ROOT / 'toolchain/vulkan-validation-current')
    command = [str(ROOT / 'src/metal2vulkan/target/release/beer-runtime-evaluation')]
    start = time.monotonic()
    peak = 0
    failure = None
    with tempfile.TemporaryDirectory(prefix='beer-runtime-') as temporary, (output / 'runtime.log').open('w+b') as log:
        env['TMPDIR'] = temporary
        process = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            while process.poll() is None:
                peak = max(peak, group_rss(process.pid))
                if time.monotonic() - start >= 19.8:
                    failure = 'end-to-end-deadline-exceeded'
                elif peak > LIMIT:
                    failure = 'process-group-resident-memory-exceeded'
                elif log.tell() > 1024 * 1024:
                    failure = 'diagnostic-output-exceeded'
                if failure:
                    os.killpg(process.pid, signal.SIGKILL)
                    break
                time.sleep(.02)
            process.wait()
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    text = (output / 'runtime.log').read_text(errors='replace')
    passed = process.returncode == 0 and not failure and 'BEER_COMPILED_AIR_RUNTIME_PASS' in text and expected.exists()
    report = {'scope': 'host owned AIR fixture -> metal2vulkan runtime -> Intel Vulkan; not guest or iOS UI',
              'passed': passed, 'exit': process.returncode, 'budget_failure': failure,
              'seconds': time.monotonic() - start, 'sampled_group_peak_bytes': peak,
              'resident_memory_limit': LIMIT, 'deadline_seconds': 20,
              'gpu_validation_enabled': True, 'ios_ui_rendered': False,
              'dependency_revision': '219f01365dc4c8eb346816c405b5b17403793764'}
    if passed:
        shutil.copy2(expected, output / 'gpu-readback.ppm')
        image = Image.open(expected)
        assert image.size == (256, 256)
        image.save(output / 'gpu-readback.png')
        report['rgba_sha256'] = hashlib.sha256(image.convert('RGBA').tobytes()).hexdigest()
        report['png'] = str(output / 'gpu-readback.png')
    else:
        shutil.rmtree(cache, ignore_errors=True)
        expected.unlink(missing_ok=True)
    (output / 'evaluation.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    print('LOG_TAIL', text[-6000:])
    if not passed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
