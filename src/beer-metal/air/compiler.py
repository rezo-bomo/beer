#!/usr/bin/env python3
"""Beer AIR pipeline compiler with bounded workers and verified immutable caches.

Compile at pipeline creation. Frame execution uses the returned SPIR-V bytes and
keeps a Vulkan pipeline alive; it does not invoke a translator or read this cache.
"""
from collections import OrderedDict
from dataclasses import dataclass
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from specialize import normalize

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('beer_air_build', HERE / 'build.py')
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
ROOT = build.ROOT
LIMIT = 500 * 1024 * 1024
DEADLINE = 20
TARGET = {'vulkan': '1.0', 'color': 'RGBA8Unorm', 'constant': 'vertex buffer(0), float32, 4 bytes',
          'semantics': 4, 'coordinates': 'Metal clip space -> Vulkan Y flip', 'math': 'native-float32+binary16-rounding'}
FILES = ('vertex.spv', 'fragment.spv', 'vertex.vert', 'fragment.frag', 'metadata.json')


def sha(data):
    return hashlib.sha256(data).hexdigest()


class CompileError(RuntimeError):
    def __init__(self, code, detail):
        self.code = code
        super().__init__(detail)


@dataclass(frozen=True)
class Pipeline:
    key: str
    vertex_spirv: bytes
    fragment_spirv: bytes
    metadata_json: bytes

    def materialize(self, directory):
        """Write this verified in-memory artifact into caller-owned private storage."""
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        vertex, fragment = directory / 'vertex.spv', directory / 'fragment.spv'
        vertex.write_bytes(self.vertex_spirv)
        fragment.write_bytes(self.fragment_spirv)
        return vertex, fragment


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


class BeerAirCompiler:
    def __init__(self, cache=None):
        self.cache = Path(cache or ROOT / 'cache/beer-air-v4')
        self.cache.mkdir(parents=True, exist_ok=True)
        report = json.loads(build.MANIFEST.read_text())
        if report['source_fingerprint'] != build.fingerprint():
            raise CompileError('BUILD_STALE', 'Run python3 ' + str(HERE / 'build.py'))
        tools = ROOT / 'toolchain/root/usr/bin'
        self.glslang, self.validator = tools / 'glslangValidator', tools / 'spirv-val'
        self.identity = {'source': report['source_fingerprint'], 'llvm_dis': sha(build.LLVM_DIS.read_bytes()),
                         'llvm_as': sha(build.LLVM_AS.read_bytes()),
                         'llvm_opt': sha(build.LLVM_OPT.read_bytes()),
                         'glslang': sha(self.glslang.read_bytes()), 'validator': sha(self.validator.read_bytes()),
                         'target': TARGET}
        self.memory = OrderedDict()
        self.stats = {'compilations': 0, 'memory_hits': 0, 'disk_hits': 0, 'corrupt_entries': 0,
                      'worker_seconds': 0.0, 'worker_peak_bytes': 0}

    def key(self, data, vertex, fragment, constants=None):
        return sha(json.dumps({'input': sha(data), 'vertex': vertex, 'fragment': fragment,
                               'constants': normalize(constants), 'compiler': self.identity}, sort_keys=True, separators=(',', ':')).encode())

    def _remember(self, pipeline):
        self.memory[pipeline.key] = pipeline
        self.memory.move_to_end(pipeline.key)
        while len(self.memory) > 16 or sum(len(p.vertex_spirv) + len(p.fragment_spirv) + len(p.metadata_json)
                                          for p in self.memory.values()) > 32 * 1024 * 1024:
            self.memory.popitem(last=False)
        return pipeline

    def _read(self, key):
        folder = self.cache / key
        if not folder.exists():
            return None
        try:
            manifest = json.loads((folder / 'artifact.json').read_text())
            if manifest['key'] != key or manifest['identity'] != self.identity:
                raise ValueError('cache identity mismatch')
            values = {}
            for name in FILES:
                path = folder / name
                if path.stat().st_size > 2 * 1024 * 1024:
                    raise ValueError('cache size limit')
                data = path.read_bytes()
                if sha(data) != manifest['sha256s'][name]:
                    raise ValueError('cache checksum mismatch')
                values[name] = data
            for name in ['vertex.spv', 'fragment.spv']:
                if values[name][:4] != b'\x03\x02\x23\x07' or len(values[name]) % 4:
                    raise ValueError('cache SPIR-V header mismatch')
            return Pipeline(key, values['vertex.spv'], values['fragment.spv'], values['metadata.json'])
        except (OSError, ValueError, KeyError, TypeError):
            self.stats['corrupt_entries'] += 1
            return None

    def compile(self, data, vertex, fragment, constants=None):
        if not isinstance(data, bytes) or len(data) > 8 * 1024 * 1024:
            raise CompileError('INPUT_LIMIT', 'Compiled AIR/metallib input must be bytes, at most 8 MiB')
        if any(not isinstance(name, str) or not name or len(name.encode()) > 1024 for name in (vertex, fragment)):
            raise CompileError('ENTRY_LIMIT', 'Entry names must be nonempty UTF-8 strings, at most 1024 bytes')
        try:
            constants = normalize(constants)
        except ValueError as error:
            raise CompileError('CONSTANTS', str(error)) from error
        key = self.key(data, vertex, fragment, constants)
        if key in self.memory:
            self.stats['memory_hits'] += 1
            self.memory.move_to_end(key)
            return self.memory[key]
        deadline = time.monotonic() + DEADLINE
        with (self.cache / '.lock').open('a') as lock:
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise CompileError('BUDGET', 'Compile queue deadline exceeded')
                    time.sleep(.005)
            cached = self._read(key)
            if cached:
                if time.monotonic() >= deadline:
                    raise CompileError('BUDGET', 'Disk cache result arrived after its deadline')
                self.stats['disk_hits'] += 1
                os.utime(self.cache / key, None)
                return self._remember(cached)
            with tempfile.TemporaryDirectory(prefix='beer-air-') as temporary:
                work = Path(temporary)
                (work / 'input.bin').write_bytes(data)
                (work / 'constants.json').write_text(json.dumps(constants))
                request = {'lower': str(HERE / 'lower.py'), 'input': str(work / 'input.bin'),
                           'vertex': vertex, 'fragment': fragment, 'output': str(work / 'output'),
                           'glslang': str(self.glslang), 'validator': str(self.validator)}
                request['constants'] = str(work / 'constants.json')
                (work / 'request.json').write_text(json.dumps(request))
                env = dict(os.environ)
                env['LD_LIBRARY_PATH'] = str(ROOT / 'toolchain/root/usr/lib/x86_64-linux-gnu')
                env['TMPDIR'] = str(work)
                started = time.monotonic()
                failure = None
                peak = 0
                with (work / 'worker.log').open('w+b') as log:
                    process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--worker', str(work / 'request.json')],
                                               env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                    try:
                        while process.poll() is None:
                            peak = max(peak, group_rss(process.pid))
                            if time.monotonic() >= deadline:
                                failure = 'BUDGET'
                            elif peak > LIMIT:
                                failure = 'MEMORY_LIMIT'
                            elif log.tell() > 1024 * 1024:
                                failure = 'OUTPUT_LIMIT'
                            if failure:
                                os.killpg(process.pid, signal.SIGKILL)
                                break
                            time.sleep(.005)
                        process.wait()
                    finally:
                        try:
                            os.killpg(process.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                self.stats['compilations'] += 1
                self.stats['worker_seconds'] += time.monotonic() - started
                self.stats['worker_peak_bytes'] = max(self.stats['worker_peak_bytes'], peak)
                log = (work / 'worker.log').read_text(errors='replace')
                if failure:
                    raise CompileError(failure, 'Compiler worker exceeded its bounded attempt')
                if process.returncode:
                    refused = next((line.partition('BEER_AIR_REFUSED ')[2] for line in log.splitlines()
                                    if line.startswith('BEER_AIR_REFUSED ')), None)
                    raise CompileError('REFUSED' if refused else 'TOOL_ERROR', refused or log[-4000:])
                if time.monotonic() >= deadline:
                    raise CompileError('BUDGET', 'Compiler result arrived after its deadline')
                output = work / 'output'
                values = {name: (output / name).read_bytes() for name in FILES}
                if any(len(value) > 2 * 1024 * 1024 for value in values.values()):
                    raise CompileError('OUTPUT_LIMIT', 'Compiled artifact exceeds 2 MiB per file')
                pipeline = Pipeline(key, values['vertex.spv'], values['fragment.spv'], values['metadata.json'])
                staging = Path(tempfile.mkdtemp(prefix='.publish-', dir=self.cache))
                try:
                    for name, value in values.items():
                        (staging / name).write_bytes(value)
                    (staging / 'artifact.json').write_text(json.dumps({'key': key, 'identity': self.identity,
                        'sha256s': {name: sha(value) for name, value in values.items()}}, sort_keys=True))
                    target = self.cache / key
                    if target.exists():
                        shutil.rmtree(target)
                    staging.rename(target)
                finally:
                    if staging.exists():
                        shutil.rmtree(staging)
                self._prune(key)
                if time.monotonic() >= deadline:
                    shutil.rmtree(self.cache / key)
                    raise CompileError('BUDGET', 'Artifact publication exceeded its deadline')
                return self._remember(pipeline)

    def _prune(self, keep):
        entries = []
        for path in self.cache.iterdir():
            if path.is_dir() and re.fullmatch(r'[0-9a-f]{64}', path.name):
                size = sum(p.stat().st_size for p in path.iterdir() if p.is_file())
                entries.append((path.stat().st_mtime_ns, path, size))
        entries.sort()
        total = sum(size for _, _, size in entries)
        count = len(entries)
        for _, path, size in entries:
            if total <= 128 * 1024 * 1024 and count <= 32:
                break
            if path.name != keep:
                shutil.rmtree(path)
                total -= size
                count -= 1


def worker(request_path):
    resource.setrlimit(resource.RLIMIT_AS, (LIMIT, LIMIT))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    request = json.loads(Path(request_path).read_text())
    output = Path(request['output'])
    commands = [[sys.executable, request['lower'], request['input'], request['vertex'], request['fragment'], str(output), request['constants']]]
    for stage, name in [('vert', 'vertex'), ('frag', 'fragment')]:
        commands.extend([[request['glslang'], '-V', '--target-env', 'vulkan1.0', '-S', stage,
                          '-o', str(output / (name + '.spv')), str(output / (name + '.' + stage))],
                         [request['validator'], '--target-env', 'vulkan1.0', str(output / (name + '.spv'))]])
    for command in commands:
        result = subprocess.run(command)
        if result.returncode:
            raise SystemExit(result.returncode)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--worker':
        worker(sys.argv[2])
    else:
        raise SystemExit('Use BeerAirCompiler at pipeline creation, or air/verify.py')
