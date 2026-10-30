"""Original Beer metallib, LLVM-text, and AIR ABI readers.

LLVM's generic llvm-dis decodes binary bitcode. All Metal container/metadata and
instruction interpretation here belongs to Beer; no Metal translator is imported.
"""
from dataclasses import dataclass
import hashlib
import math
import re
import struct


def require(condition, message):
    if not condition:
        raise ValueError(message)


def split(text, delimiter=','):
    result, start, stack, quoted, escaped = [], 0, [], False, False
    pairs = {')': '(', ']': '[', '}': '{', '>': '<'}
    for i, char in enumerate(text):
        if quoted:
            if char == '"' and not escaped:
                quoted = False
            escaped = char == '\\' and not escaped
            continue
        if char == '"':
            quoted = True
        elif char in '([{<':
            stack.append(char)
        elif char in ')]}>':
            require(stack and stack.pop() == pairs[char], 'UNBALANCED_IR')
        elif char == delimiter and not stack:
            result.append(text[start:i].strip())
            start = i + 1
    require(not stack and not quoted, 'UNBALANCED_IR')
    result.append(text[start:].strip())
    return result


IDENT = r'(?:[-a-zA-Z$._0-9]+|"(?:[^"\\]|\\[0-9A-Fa-f]{2})*")'


def unquote(text):
    if not text.startswith('"'):
        return text
    data = text[1:-1].encode()
    data = re.sub(rb'\\([0-9a-fA-F]{2})', lambda m: bytes([int(m[1], 16)]), data)
    return data.decode('utf-8')


@dataclass(frozen=True)
class Type:
    kind: str
    fields: tuple = ()
    space: int = 0

    def glsl(self):
        if self.kind in {'half', 'float', 'i1', 'i32'}:
            return {'half': 'float', 'float': 'float', 'i1': 'bool', 'i32': 'uint'}[self.kind]
        if self.kind == 'vector':
            scalar, count = self.fields
            require(2 <= count <= 4 and scalar.kind in {'half', 'float', 'i1', 'i32'}, 'UNSUPPORTED_VECTOR_TYPE')
            return {'half': 'vec', 'float': 'vec', 'i1': 'bvec', 'i32': 'uvec'}[scalar.kind] + str(count)
        raise ValueError('UNSUPPORTED_TYPE: ' + self.kind)

    def children(self):
        if self.kind == 'vector':
            return (self.fields[0],) * self.fields[1]
        require(self.kind == 'struct', 'UNSUPPORTED_AGGREGATE')
        return self.fields


HALF, FLOAT, BOOL, UINT = Type('half'), Type('float'), Type('i1'), Type('i32')


def type_prefix(text, aliases=None, depth=0):
    require(depth <= 32, 'TYPE_DEPTH_LIMIT')
    text = text.lstrip()
    for token in ('void', 'half', 'float', 'i1', 'i32', 'i64'):
        if re.match(re.escape(token) + r'(?![A-Za-z0-9_])', text):
            return Type(token), text[len(token):].strip()
    m = re.match(r'ptr(?:\s+addrspace\((\d+)\))?', text)
    if m:
        return Type('ptr', space=int(m[1] or 0)), text[m.end():].strip()
    m = re.match(r'%' + IDENT, text)
    if m:
        name = unquote(m[0][1:])
        require(aliases is not None and name in aliases, 'UNSUPPORTED_NAMED_TYPE')
        value, tail = type_prefix(aliases[name], aliases, depth + 1)
        require(not tail, 'INVALID_NAMED_TYPE')
        return value, text[m.end():].strip()
    if text.startswith('<{') or text.startswith('{'):
        packed = text.startswith('<{')
        left, right = ('<{', '}>') if packed else ('{', '}')
        end = len(left)
        # A struct's fields are first split after its balanced outer delimiters.
        braces = 1
        while end < len(text):
            if text[end] == '{':
                braces += 1
            elif text[end] == '}':
                braces -= 1
                if not braces:
                    end += 2 if packed else 1
                    break
            end += 1
        require(braces == 0 and text[end-len(right):end] == right, 'INVALID_STRUCT_TYPE')
        fields = []
        for field in split(text[len(left):end-len(right)]):
            if field:
                value, tail = type_prefix(field, aliases, depth + 1)
                require(not tail, 'INVALID_STRUCT_FIELD')
                fields.append(value)
        require(len(fields) <= 16, 'STRUCT_FIELD_LIMIT')
        return Type('struct', tuple(fields)), text[end:].strip()
    m = re.match(r'<(\d+)\s+x\s+', text)
    if m:
        scalar, tail = type_prefix(text[m.end():], aliases, depth + 1)
        require(tail.startswith('>'), 'INVALID_VECTOR_TYPE')
        return Type('vector', (scalar, int(m[1]))), tail[1:].strip()
    raise ValueError('UNSUPPORTED_TYPE: ' + text[:80])


@dataclass(frozen=True)
class Ref:
    index: int


@dataclass(frozen=True)
class FunctionRef:
    name: str


def metadata_value(text):
    text = text.strip()
    if re.fullmatch(r'!\d+', text):
        return Ref(int(text[1:]))
    if text.startswith('!"') and text.endswith('"'):
        return unquote(text[1:])
    if re.fullmatch(r'i(?:1|32)\s+[-0-9]+', text):
        return int(text.split()[1])
    if text.startswith('ptr @'):
        return FunctionRef(unquote(text[5:]))
    raise ValueError('UNSUPPORTED_METADATA_VALUE: ' + text[:80])


ARITY = {'air.location_index': 2, 'air.buffer_size': 1, 'air.address_space': 1,
         'air.arg_type_size': 1, 'air.arg_type_align_size': 1, 'air.arg_type_name': 1,
         'air.arg_name': 1, 'air.vertex_output': 1, 'air.fragment_input': 1, 'air.render_target': 2}
FLAGS = {'air.position', 'air.vertex_id', 'air.buffer', 'air.read', 'air.arg_unused',
         'air.center', 'air.perspective', 'air.no_perspective', 'air.flat', 'air.invariant', 'beer.inactive',
         'air.vertex_input', 'air.point_size'}


def attributes(values):
    out, i = {}, 0
    while i < len(values):
        key = values[i]
        require(isinstance(key, str) and key not in out, 'INVALID_OR_DUPLICATE_ABI_ATTRIBUTE')
        if key in ARITY:
            count = ARITY[key]
            require(i + count < len(values), 'TRUNCATED_ABI_ATTRIBUTE')
            out[key] = values[i + 1:i + 1 + count]
            i += count + 1
        else:
            require(key in FLAGS, 'UNSUPPORTED_ABI_ATTRIBUTE: ' + key)
            out[key] = True
            i += 1
    return out


@dataclass
class Function:
    name: str
    result: Type
    params: list
    instructions: list
    stage: str
    inputs: list
    outputs: list


def parse_ir(text, entry, expected_stage):
    require(len(text.encode()) <= 4 * 1024 * 1024, 'LLVM_TEXT_LIMIT')
    lines = text.splitlines()
    aliases, nodes, named = {}, {}, {}
    for line in lines:
        m = re.fullmatch(r'\s*%(' + IDENT + r')\s*=\s*type\s+(.*)', line)
        if m:
            aliases[unquote(m[1])] = m[2]
        m = re.fullmatch(r'!(\d+) = !\{(.*)\}', line)
        if m:
            nodes[int(m[1])] = m[2]
        m = re.fullmatch(r'!(air\.[a-zA-Z0-9_.]+) = !\{(.*)\}', line)
        if m:
            named[m[1]] = m[2]
    require('air.function_constants' not in named, 'NEEDS_INPUT: function constants are not implemented')
    require(set(named) <= {'air.vertex', 'air.fragment', 'air.version', 'air.language_version', 'air.compile_options'},
            'UNSUPPORTED_NAMED_AIR_METADATA')

    def resolve(value):
        require(isinstance(value, Ref) and value.index in nodes, 'INVALID_METADATA_REFERENCE')
        return [metadata_value(item) for item in split(nodes[value.index]) if item]

    def list_named(name):
        return [metadata_value(item) for item in split(named.get(name, '')) if item]

    for name in ['air.version', 'air.language_version']:
        values = list_named(name)
        require(len(values) == 1, 'AIR_VERSION_REQUIRED')
        version = resolve(values[0])
        if name == 'air.version':
            require(len(version) == 3 and all(isinstance(v, int) for v in version)
                    and version[0] == 2 and 0 <= version[1] <= 3, 'UNSUPPORTED_AIR_VERSION')
        else:
            require(len(version) == 4 and version[0] == 'Metal' and all(isinstance(v, int) for v in version[1:])
                    and 1 <= version[1] <= 2 and 0 <= version[2] and version[1:3] <= [2, 3], 'UNSUPPORTED_MSL_VERSION')
    for option in list_named('air.compile_options'):
        require(resolve(option) in [['air.compile.fast_math_enable'], ['air.compile.denorms_disable'],
                                    ['air.compile.framebuffer_fetch_enable']], 'UNSUPPORTED_COMPILE_OPTION')
    binding = None
    for stage in ['vertex', 'fragment']:
        for reference in list_named('air.' + stage):
            record = resolve(reference)
            require(len(record) == 3 and isinstance(record[0], FunctionRef), 'INVALID_ENTRY_METADATA')
            if record[0].name == entry:
                require(binding is None and stage == expected_stage, 'STAGE_MISMATCH')
                binding = (resolve(record[1]), resolve(record[2]))
    require(binding is not None, 'ENTRY_NOT_FOUND')
    header = None
    for i, line in enumerate(lines):
        m = re.match(r'define (.+?) @(' + IDENT + r')\((.*)\).*\{\s*$', line)
        if m and unquote(m[2]) == entry:
            require(header is None, 'DUPLICATE_ENTRY')
            header = (i, m)
    require(header is not None, 'ENTRY_BODY_NOT_FOUND')
    index, match = header
    prefix = match[1]
    # Only optimization/linkage attributes with no ABI transformation are ignored.
    prefix = re.sub(r'^(?:(?:internal|private|linkonce_odr|weak_odr|dso_local|noundef)\s+)*', '', prefix)
    result, tail = type_prefix(prefix, aliases)
    require(not tail, 'UNSUPPORTED_FUNCTION_ABI')
    params = []
    for parameter in split(match[3]):
        if not parameter:
            continue
        kind, rest = type_prefix(parameter, aliases)
        require(not re.search(r'\b(byval|sret|inalloca|preallocated|swiftself|swifterror)\b', rest), 'UNSUPPORTED_PARAMETER_ABI')
        name = re.search(r'%(' + IDENT + r')\s*$', rest)
        require(name is not None, 'PARAMETER_NAME_REQUIRED')
        params.append(('%' + name[1], kind))
    require(len(params) <= 16, 'PARAMETER_LIMIT')
    inputs = [None] * len(params)
    for reference in binding[1]:
        fields = resolve(reference)
        require(fields and isinstance(fields[0], int) and 0 <= fields[0] < len(inputs), 'INVALID_PARAMETER_INDEX')
        require(inputs[fields[0]] is None, 'DUPLICATE_PARAMETER_BINDING')
        inputs[fields[0]] = attributes(fields[1:])
    require(all(value is not None for value in inputs), 'PARAMETER_BINDING_MISSING')
    outputs = [attributes(resolve(reference)) for reference in binding[0]]
    diagnostics = {'air.arg_name', 'air.arg_type_name', 'air.arg_type_size', 'air.arg_type_align_size'}
    for binding in inputs:
        if 'beer.inactive' in binding:
            continue
        roles = set(binding) & {'air.vertex_id', 'air.buffer', 'air.fragment_input', 'air.position'}
        require(len(roles) == 1, 'INVALID_PARAMETER_ROLE')
        role = next(iter(roles))
        allowed = diagnostics | {role, 'air.arg_unused'}
        if role == 'air.buffer':
            allowed |= {'air.read', 'air.location_index', 'air.buffer_size', 'air.address_space'}
        if role in {'air.position', 'air.fragment_input'}:
            allowed |= {'air.flat', 'air.center', 'air.perspective', 'air.no_perspective'}
        require(set(binding) <= allowed, 'UNSUPPORTED_PARAMETER_ATTRIBUTE')
    for binding in outputs:
        if 'beer.inactive' in binding:
            continue
        roles = set(binding) & {'air.position', 'air.vertex_output', 'air.render_target'}
        require(len(roles) == 1, 'INVALID_OUTPUT_ROLE')
        require(set(binding) <= diagnostics | roles | ({'air.invariant'} if 'air.position' in roles else set()),
                'UNSUPPORTED_OUTPUT_ATTRIBUTE')
    instructions, blocks, ended = [], 0, False
    for line in lines[index + 1:]:
        if line.strip() == '}':
            ended = True
            break
        value = line.split(';', 1)[0].strip()
        if not value:
            continue
        if re.fullmatch(IDENT + ':', value):
            blocks += 1
        else:
            instructions.append(value)
    require(ended and blocks <= 1 and len(instructions) <= 4096, 'UNSUPPORTED_CONTROL_FLOW_OR_INSTRUCTION_LIMIT')
    return Function(entry, result, params, instructions, expected_stage, inputs, outputs), aliases


def metallib_modules(data, selections):
    """Validate the container and return selected hash-checked function modules."""
    require(len(data) >= 88 and data[:4] == b'MTLB', 'INVALID_METALLIB_HEADER')
    require(struct.unpack_from('<H', data, 6)[0] in (1, 2) and data[10] == 0, 'UNSUPPORTED_METALLIB_KIND')
    size = struct.unpack_from('<Q', data, 16)[0]
    require(88 <= size <= len(data), 'METALLIB_SIZE_MISMATCH')
    regions = [struct.unpack_from('<QQ', data, i) for i in [24, 40, 56, 72]]
    require(all(88 <= offset <= size and length <= size - offset for offset, length in regions), 'METALLIB_SECTION_BOUNDS')
    cursor, table_size = regions[0]
    require(cursor + 4 <= size and table_size <= size - cursor - 4, 'METALLIB_TABLE_BOUNDS')
    count = struct.unpack_from('<I', data, cursor)[0]
    require(count <= 4096 and count * 8 <= table_size, 'METALLIB_FUNCTION_LIMIT')
    cursor += 4
    end = cursor + table_size
    output, names = {}, set()
    for _ in range(count):
        require(cursor + 8 <= end, 'TRUNCATED_METALLIB_RECORD')
        length = struct.unpack_from('<I', data, cursor)[0]
        require(8 <= length <= end - cursor, 'METALLIB_RECORD_BOUNDS')
        record_end, at, tags, terminated = cursor + length, cursor + 4, {}, False
        while at + 4 <= record_end:
            tag = data[at:at + 4]
            if tag == b'ENDT':
                require(at + 4 == record_end, 'METALLIB_TAG_TRAILING_BYTES')
                terminated = True
                break
            require(at + 6 <= record_end, 'TRUNCATED_METALLIB_TAG')
            n = struct.unpack_from('<H', data, at + 4)[0]
            require(n <= record_end - at - 6 and tag not in tags, 'METALLIB_TAG_BOUNDS_OR_DUPLICATE')
            tags[tag] = data[at + 6:at + 6 + n]
            at += 6 + n
        require(terminated and all(k in tags for k in [b'NAME', b'TYPE', b'HASH', b'MDSZ', b'OFFT']), 'METALLIB_REQUIRED_TAG_MISSING')
        name_bytes = tags[b'NAME']
        require(1 < len(name_bytes) <= 1025 and name_bytes[-1] == 0 and b'\0' not in name_bytes[:-1], 'METALLIB_NAME_INVALID')
        name = name_bytes[:-1].decode('utf-8')
        require(name not in names, 'METALLIB_DUPLICATE_FUNCTION')
        names.add(name)
        if name in selections:
            require(tags[b'TYPE'] == bytes([selections[name]]), 'METALLIB_STAGE_MISMATCH')
            require(len(tags[b'HASH']) == 32 and len(tags[b'MDSZ']) == 8 and len(tags[b'OFFT']) == 24, 'METALLIB_TAG_SIZE')
            relative = struct.unpack_from('<Q', tags[b'OFFT'], 16)[0]
            module_size = struct.unpack('<Q', tags[b'MDSZ'])[0]
            base, section_size = regions[3]
            require(relative <= section_size and module_size <= section_size - relative, 'METALLIB_BITCODE_BOUNDS')
            module = data[base + relative:base + relative + module_size]
            require(hashlib.sha256(module).digest() == tags[b'HASH'], 'METALLIB_HASH_MISMATCH')
            output[name] = module
        cursor = record_end
    require(cursor == end and set(output) == set(selections), 'METALLIB_ENTRY_NOT_FOUND_OR_TABLE_MISMATCH')
    return output
