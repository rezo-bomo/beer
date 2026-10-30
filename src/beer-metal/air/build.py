#!/usr/bin/env python3
"""Check Beer's independent AIR compiler and record its generic toolchain."""
import hashlib
import json
import os
from pathlib import Path
import py_compile
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LLVM_DIS = ROOT / 'toolchain/llvm21-root/usr/lib/llvm-21/bin/llvm-dis'
LLVM_AS = ROOT / 'toolchain/llvm21-root/usr/lib/llvm-21/bin/llvm-as'
LLVM_OPT = ROOT / 'toolchain/llvm21-root/usr/lib/llvm-21/bin/opt'
MANIFEST = ROOT / 'build/beer-air/compiler.json'


def fingerprint():
    digest = hashlib.sha256()
    for path in sorted(HERE / name for name in ['build.py', 'reader.py', 'lower.py', 'compiler.py', 'specialize.py']):
        digest.update(path.name.encode() + b'\0' + path.read_bytes())
    return digest.hexdigest()


def environment():
    env = dict(os.environ)
    env['LD_LIBRARY_PATH'] = ':'.join(map(str, [ROOT / 'toolchain/llvm21-root/usr/lib/x86_64-linux-gnu',
                                               ROOT / 'toolchain/root/usr/lib/x86_64-linux-gnu']))
    return env


def main():
    for path in HERE.glob('*.py'):
        py_compile.compile(str(path), doraise=True)
    tools = {'llvm-dis': LLVM_DIS, 'llvm-as': LLVM_AS, 'opt': LLVM_OPT,
             'glslangValidator': ROOT / 'toolchain/root/usr/bin/glslangValidator',
             'spirv-val': ROOT / 'toolchain/root/usr/bin/spirv-val'}
    versions = {name: subprocess.check_output([str(path), '--version'], env=environment(), text=True).splitlines()[0]
                for name, path in tools.items()}
    report = {'compiler': 'Independent Beer AIR compiler', 'metal2vulkan_used': False,
              'source_fingerprint': fingerprint(), 'tool_versions': versions,
              'tool_sha256s': {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in tools.items()}}
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(report, indent=2) + '\n')
    print('BEER_AIR_READY', MANIFEST)


if __name__ == '__main__':
    main()
