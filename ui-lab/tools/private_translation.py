#!/usr/bin/env python3
"""Evaluate one private shader pipeline under an isolated 20 s / 500 MiB cap.

This measures translation and SPIR-V validation only, never GPU execution or UI.
All inputs, generated modules and diagnostic logs stay in the consumer's lab.
"""
import argparse
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import tempfile
import time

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
            pass
    return total


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('input', type=Path)
    p.add_argument('--profile', type=Path, required=True)
    p.add_argument('--function', required=True)
    p.add_argument('--fragment')
    p.add_argument('--constant', action='append', default=[])
    p.add_argument('--vertex-descriptor', type=Path)
    p.add_argument('--color-format', default='BGRA8Unorm')
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    env = dict(os.environ)
    env['PATH'] = str(ROOT / 'toolchain/root/usr/bin') + ':' + env.get('PATH', '')
    env['LD_LIBRARY_PATH'] = str(ROOT / 'toolchain/root/usr/lib/x86_64-linux-gnu')
    env['METAL2VULKAN_SPIRV_VAL'] = str(ROOT / 'toolchain/root/usr/bin/spirv-val')
    env['METAL2VULKAN_REPRO_DIR'] = str(args.output / 'private-repros')
    command = [str(ROOT / 'src/metal2vulkan/target/release/metal2vulkan'),
               str(args.input.resolve()), str((args.output / 'pipeline.spv').resolve()),
               '--profile', str(args.profile.resolve()), '--function', args.function,
               '--emit-meta', str((args.output / 'pipeline.json').resolve())]
    if args.fragment:
        command += ['--fragment', args.fragment, '--color-format', '0:' + args.color_format]
    for constant in args.constant:
        command += ['--constant', constant]
    if args.vertex_descriptor:
        command += ['--vertex-descriptor', str(args.vertex_descriptor.resolve())]

    def limits():
        resource.setrlimit(resource.RLIMIT_AS, (LIMIT, LIMIT))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    start = time.monotonic()
    peak = 0
    stopped = None
    with tempfile.TemporaryDirectory(prefix='beer-shader-') as temp, \
            (args.output / 'private-compiler.log').open('w+b') as log:
        env['TMPDIR'] = temp
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                   start_new_session=True, preexec_fn=limits, env=env)
        while process.poll() is None:
            peak = max(peak, group_rss(process.pid))
            if time.monotonic() - start >= 19.8:
                stopped = 'translation-deadline-exceeded'
            elif peak > LIMIT:
                stopped = 'process-group-memory-exceeded'
            elif log.tell() > 1024 * 1024:
                stopped = 'diagnostic-output-exceeded'
            if stopped:
                os.killpg(process.pid, signal.SIGKILL)
                break
            time.sleep(0.02)
        process.wait()
        # No tool child or temporary file survives the worker boundary.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        log.seek(0)
        detail = log.read(4096).decode(errors='replace')
    if stopped:
        for artifact in args.output.glob('pipeline*'):
            artifact.unlink()
        shutil.rmtree(args.output / 'private-repros', ignore_errors=True)
    report = {'scope': 'private offline translation and SPIR-V validation; no GPU execution',
              'command': command, 'exit': process.returncode, 'budget_failure': stopped,
              'wall_seconds': time.monotonic() - start, 'sampled_group_peak_bytes': peak,
              'address_space_limit_per_process': LIMIT, 'resident_limit_process_group': LIMIT,
              'compiler_log_prefix': detail, 'gpu_executed': False, 'ui_rendered': False}
    (args.output / 'evaluation.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
