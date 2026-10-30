"""Package only Beer's authored AIR into an original test container."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'src/beer-metal/air'))
import importlib.util
_spec = importlib.util.spec_from_file_location('beer_library_build', ROOT / 'src/beer-metal/air/build.py')
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)


def package(output, fixture='specialized.ll'):
    output = Path(output)
    bitcode = output.with_suffix('.bc')
    assert fixture in {'specialized.ll', 'half.ll'}
    subprocess.run([str(build.LLVM_AS), str(ROOT / 'src/beer-metal/air/fixtures' / fixture), '-o', str(bitcode)],
                   env=build.environment(), check=True)
    module = bitcode.read_bytes()
    def tag(name, data):
        return name + struct.pack('<H', len(data)) + data
    records = []
    for index, (name, stage) in enumerate([('beer_vertex', 0), ('beer_fragment', 1)]):
        fields = tag(b'NAME', name.encode() + b'\0') + tag(b'TYPE', bytes([stage]))
        fields += tag(b'HASH', hashlib.sha256(module).digest()) + tag(b'MDSZ', struct.pack('<Q', len(module)))
        fields += tag(b'OFFT', struct.pack('<QQQ', index * 8, index * 8, index * len(module)))
        fields += tag(b'VERS', struct.pack('<HHHH', 2, 3, 2, 3)) + b'ENDT'
        records.append(struct.pack('<I', len(fields) + 4) + fields)
    table = b''.join(records)
    public = 88 + 4 + len(table) + 4
    private, code = public + 16, public + 32
    header = bytearray(88)
    header[:4] = b'MTLB'
    struct.pack_into('<HHHBBHH', header, 4, 1, 2, 3, 0, 2, 14, 0)
    struct.pack_into('<Q', header, 16, code + 2 * len(module))
    struct.pack_into('<QQQQQQQQ', header, 24, 88, len(table), public, 16, private, 16, code, 2 * len(module))
    metadata = (struct.pack('<I', 8) + b'ENDT') * 4
    output.write_bytes(bytes(header) + struct.pack('<I', 2) + table + b'ENDT' + metadata + module + module)
    return output


if __name__ == '__main__':
    print(package(ROOT / 'build/beer-system/owned-rotating.metallib'))
