"""Guest-selected compiled AIR pipelines through Beer's independent compiler.

Known local mirrors are matched to the guest container's size/CRC, then host
module SHA-256 and LLVM verification run in the compiler. CRC is a transport/input
identity check in this trusted research guest, not an authentication mechanism.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import zlib

ROOT = Path(__file__).resolve().parents[4]
AIR = ROOT / 'src/beer-metal/air'
sys.path.insert(0, str(AIR))
_spec = importlib.util.spec_from_file_location('beer_guest_air_compiler', AIR / 'compiler.py')
_module = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _module
_spec.loader.exec_module(_module)


class CompiledPipelines:
    def __init__(self, output):
        self.output = Path(output) / 'compiled-pipelines'
        self.compiler = _module.BeerAirCompiler(Path(output) / 'compiler-cache')
        self.libraries, self.prepared = {}, {}
        for path in [ROOT / 'build/beer-system/owned-rotating.metallib',
                     ROOT / 'build/beer-system/owned-half.metallib',
                     ROOT / 'ui-lab/private-shader-evaluation/quartzcore-ios14.metallib']:
            if path.is_file():
                data = path.read_bytes()
                key = (zlib.crc32(data), len(data))
                if key in self.libraries:
                    raise RuntimeError('Ambiguous local container identity')
                self.libraries[key] = (data, hashlib.sha256(data).hexdigest())

    def identity(self, packet):
        library = self.libraries.get((packet['library_crc32'], packet['library_length']))
        if library is None:
            raise ValueError('COMPILED_LIBRARY_NOT_MIRRORED')
        data, sha = library
        key = self.compiler.key(data, packet['vertex'], packet['fragment'], packet['constants'])
        return key, data, sha

    def prepare(self, packet):
        key, data, sha = self.identity(packet)
        artifact = self.compiler.compile(data, packet['vertex'], packet['fragment'], packet['constants'])
        assert artifact.key == key
        directory = self.output / key
        vertex, fragment = artifact.materialize(directory)
        record = {'key': key, 'library_sha256': sha, 'vertex': packet['vertex'], 'fragment': packet['fragment'],
                  'constants': packet['constants'], 'metadata': json.loads(artifact.metadata_json),
                  'compiler_identity': self.compiler.identity,
                  'guest_pid': packet.get('guest_pid'), 'guest_process': packet.get('guest_process'),
                  'caller_identity_scope': 'guest-reported PID/process; broker separately verifies UID',
                  'metal2vulkan_used': False, 'ui_proven': False}
        (directory / 'pipeline.json').write_text(json.dumps(record, indent=2) + '\n')
        self.prepared[key] = (vertex, fragment, record)
        return self.prepared[key]

    def get(self, packet):
        key, _, _ = self.identity(packet)
        if key not in self.prepared:
            raise ValueError('COMPILED_PIPELINE_NOT_PREPARED')
        return self.prepared[key]
