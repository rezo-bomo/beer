"""Read our signed Mach-O slices and make host-only SDK link stubs.

The link stubs contain exported names, not Apple implementations. They are never
installed in the guest: LC_LOAD_DYLIB refers to the guest's real Apple libraries.
"""
import hashlib
from pathlib import Path
import struct


def _uleb(value):
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def link_stub(path, install_name, symbols):
    names = sorted(set(symbols))
    assert len(names) < 256
    root_size = 2
    while True:
        root = b'\0' + bytes([len(names)])
        for index, name in enumerate(names):
            root += name.encode() + b'\0' + _uleb(root_size + index * 4)
        if len(root) == root_size:
            break
        root_size = len(root)
    trie = root + b'\x02\0\0\0' * len(names)
    name = install_name.encode() + b'\0'
    size = (24 + len(name) + 7) & ~7
    segment = lambda label, vm, file_offset, file_size: struct.pack(
        '<II16sQQQQIIII', 0x19, 72, label, vm, 4096, file_offset, file_size, 5, 5, 0, 0)
    commands = [segment(b'__TEXT', 0, 0, 4096),
                segment(b'__LINKEDIT', 4096, 4096, len(trie)),
                struct.pack('<IIIIII', 0xd, size, 24, 0, 0x10000, 0x10000)
                + name + bytes(size - 24 - len(name)),
                struct.pack('<IIIIIIIIIIII', 0x80000022, 48, *([0] * 8), 4096, len(trie)),
                struct.pack('<IIIIII', 0x32, 24, 2, 0xe0000, 0xe0000, 0)]
    data = struct.pack('<IIIIIIII', 0xfeedfacf, 0x100000c, 0x80000002, 6,
                       len(commands), sum(map(len, commands)), 0x100085, 0) + b''.join(commands)
    assert len(data) <= 4096
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data + bytes(4096 - len(data)) + trie)


def slices(data):
    if data[:4] == b'\xcf\xfa\xed\xfe':
        return [(0, len(data))]
    if data[:4] != b'\xca\xfe\xba\xbe':
        raise ValueError('Expected a thin 64-bit Mach-O or a universal Mach-O')
    count = struct.unpack_from('>I', data, 4)[0]
    if count > 16 or 8 + count * 20 > len(data):
        raise ValueError('Malformed universal architecture table')
    result = []
    for index in range(count):
        cpu, subtype, offset, size, alignment = struct.unpack_from('>IIIII', data, 8 + index * 20)
        if offset < 8 + count * 20 or offset + size > len(data) or size < 32:
            raise ValueError('Mach-O slice outside file')
        if data[offset:offset+4] != b'\xcf\xfa\xed\xfe' or struct.unpack_from('<II', data, offset+4) != (cpu, subtype):
            raise ValueError('Architecture table and slice disagree')
        if any(max(offset, a) < min(offset+size, a+n) for a, n in result):
            raise ValueError('Overlapping Mach-O slices')
        result.append((offset, size))
    return result


def cdhashes(path):
    data = Path(path).read_bytes()
    result = {}
    for start, length in slices(data):
        image = data[start:start+length]
        cpu, subtype = struct.unpack_from('<II', image, 4)
        if cpu != 0x100000c or subtype & 0xffffff not in (0, 2):
            raise ValueError('Unsupported CPU in own binary')
        arch = 'arm64e' if subtype & 0xffffff == 2 else 'arm64'
        if arch in result:
            raise ValueError('Duplicate architecture')
        count, command_bytes = struct.unpack_from('<II', image, 16)
        if 32 + command_bytes > length or count > command_bytes // 8:
            raise ValueError('Invalid load commands')
        at = 32
        for _ in range(count):
            command, size = struct.unpack_from('<II', image, at)
            if size < 8 or at + size > 32 + command_bytes:
                raise ValueError('Invalid load command size')
            if command == 0x1d:
                offset, signature_size = struct.unpack_from('<II', image, at+8)
                signature = image[offset:offset+signature_size]
                if len(signature) != signature_size or struct.unpack_from('>I', signature)[0] != 0xfade0cc0:
                    raise ValueError('Invalid embedded signature')
                entries = struct.unpack_from('>I', signature, 8)[0]
                for index in range(entries):
                    slot, position = struct.unpack_from('>II', signature, 12 + index * 8)
                    if slot == 0:
                        magic, n = struct.unpack_from('>II', signature, position)
                        directory = signature[position:position+n]
                        if magic != 0xfade0c02 or len(directory) != n or n < 40 or directory[37] != 2:
                            raise ValueError('Expected SHA-256 CodeDirectory')
                        result[arch] = hashlib.sha256(directory).digest()[:20]
            at += size
        if arch not in result:
            raise ValueError('Missing signed CodeDirectory for ' + arch)
    return result
