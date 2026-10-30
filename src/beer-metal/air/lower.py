#!/usr/bin/env python3
"""Original Beer SSA lowering to GLSL/SPIR-V's small graphics ABI."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
import build
from reader import Type, HALF, FLOAT, BOOL, UINT, IDENT, parse_ir, metallib_modules, type_prefix, split, unquote, require
from specialize import specialize, normalize


@dataclass
class Value:
    ty: Type
    code: str | None = None
    parts: list | None = None
    slot: bool = False

    def expression(self):
        if self.code is not None:
            return self.code
        if self.parts is not None and self.ty.kind == 'vector':
            return self.ty.glsl() + '(' + ','.join(p.expression() for p in self.parts) + ')'
        raise ValueError('UNDEFINED_VALUE_READ: incomplete aggregate or poison')

    def components(self):
        kinds = self.ty.children()
        if self.parts is not None:
            require(len(self.parts) == len(kinds), 'AGGREGATE_SIZE_MISMATCH')
            return list(self.parts)
        if self.code is not None:
            require(self.ty.kind == 'vector', 'UNSUPPORTED_AGGREGATE_VALUE')
            return [Value(kind, f'({self.code})[{i}]') for i, kind in enumerate(kinds)]
        require(not self.slot, 'POINTER_USED_AS_AGGREGATE')
        return [Value(kind) for kind in kinds]


def output_type(function, field):
    kinds = function.result.fields if function.result.kind == 'struct' else (function.result,)
    require(field < len(kinds), 'INVALID_OUTPUT_FIELD')
    return kinds[field]


def floating(kind):
    return kind in {HALF, FLOAT} or (kind.kind == 'vector' and kind.fields[0] in {HALF, FLOAT})


def half_value(kind):
    return kind == HALF or (kind.kind == 'vector' and kind.fields[0] == HALF)


def rounded_half(kind, expression):
    def scalar(code):
        return 'unpackHalf2x16(packHalf2x16(vec2(' + code + ',0.0))).x'
    if kind == HALF:
        return scalar(expression)
    return kind.glsl() + '(' + ','.join(scalar(f'({expression})[{i}]') for i in range(kind.fields[1])) + ')'


def link(vertex, fragment):
    outputs, positions = {}, 0
    for i, out in enumerate(vertex.outputs):
        if 'beer.inactive' in out:
            continue
        if 'air.position' in out:
            require(output_type(vertex, i) == Type('vector', (FLOAT, 4)), 'POSITION_REQUIRES_FLOAT4')
            positions += 1
        elif 'air.vertex_output' in out:
            key = out['air.vertex_output'][0]
            require(isinstance(key, str) and key not in outputs, 'INVALID_OR_DUPLICATE_VARYING')
            kind = output_type(vertex, i)
            require(kind.glsl() == 'float' or kind.glsl().startswith('vec'), 'UNSUPPORTED_VARYING_TYPE')
            outputs[key] = kind
        else:
            raise ValueError('UNSUPPORTED_VERTEX_OUTPUT')
    require(positions == 1, 'ONE_POSITION_REQUIRED')
    inputs = {}
    for (name, kind), binding in zip(fragment.params, fragment.inputs):
        if 'beer.inactive' in binding:
            continue
        if 'air.fragment_input' in binding:
            key = binding['air.fragment_input'][0]
            require(key in outputs and outputs[key] == kind and key not in inputs, 'VARYING_INTERFACE_MISMATCH')
            require(not ('air.perspective' in binding and 'air.no_perspective' in binding), 'INVALID_INTERPOLATION')
            if 'air.flat' in binding:
                qualifier = 'flat '
            else:
                require('air.center' in binding and ('air.perspective' in binding or 'air.no_perspective' in binding), 'UNSUPPORTED_INTERPOLATION')
                qualifier = 'noperspective ' if 'air.no_perspective' in binding else ''
            inputs[key] = (kind, qualifier)
    require(len(inputs) <= 16, 'VARYING_LIMIT')
    require(len(fragment.outputs) == 1 and fragment.outputs[0].get('air.render_target') == [0, 0]
            and output_type(fragment, 0) in {Type('vector', (FLOAT, 4)), Type('vector', (HALF, 4))}, 'UNSUPPORTED_FRAGMENT_OUTPUT')
    return {key: (i, *inputs[key]) for i, key in enumerate(sorted(inputs))}


class Lower:
    def __init__(self, function, aliases, interface):
        self.function, self.aliases, self.interface = function, aliases, interface
        self.vertex = function.stage == 'vertex'
        self.values, self.lines = {}, ['#version 450']
        for location, kind, qualifier in interface.values():
            self.lines.append(f'layout(location={location}) {qualifier}{"out" if self.vertex else "in"} {kind.glsl()} beer_v{location};')
        if not self.vertex:
            self.lines.append('layout(location=0) out vec4 beer_color;')
        slots = 0
        for (name, kind), binding in zip(function.params, function.inputs):
            if 'beer.inactive' in binding:
                value = Value(kind)
            elif 'air.vertex_id' in binding and self.vertex and kind == UINT:
                value = Value(kind, 'uint(gl_VertexIndex)')
            elif 'air.buffer' in binding and self.vertex:
                require(kind == Type('ptr', space=2) and binding.get('air.location_index') == [0, 1]
                        and binding.get('air.buffer_size') == [4] and binding.get('air.arg_type_size') == [4]
                        and binding.get('air.address_space') == [2] and 'air.read' in binding, 'UNSUPPORTED_BUFFER_ABI')
                slots += 1
                self.lines.append('layout(push_constant) uniform BeerConstants { float slot0; } beer_constants;')
                value = Value(kind, slot=True)
            elif 'air.fragment_input' in binding and not self.vertex:
                location = interface[binding['air.fragment_input'][0]][0]
                expression = f'beer_v{location}'
                value = Value(kind, rounded_half(kind, expression) if half_value(kind) else expression)
            elif 'air.position' in binding and not self.vertex and 'air.arg_unused' in binding:
                value = Value(kind)
            else:
                raise ValueError('UNSUPPORTED_PARAMETER_ABI')
            require(name not in self.values, 'DUPLICATE_PARAMETER')
            self.values[name] = value
        require(slots <= 1, 'CONSTANT_SLOT_LIMIT')
        if self.vertex and any('air.invariant' in out for out in function.outputs):
            self.lines.append('invariant gl_Position;')
        self.lines.append('void main(){')

    def typed(self, text):
        kind, rest = type_prefix(text, self.aliases)
        return self.value(kind, rest)

    def value(self, kind, text):
        text = text.strip()
        if text.startswith('%'):
            require(text in self.values and self.values[text].ty == kind, 'SSA_VALUE_OR_TYPE_MISMATCH')
            return self.values[text]
        if text in {'poison', 'undef'}:
            return Value(kind)
        if text == 'zeroinitializer':
            if kind.kind in {'struct', 'vector'}:
                return Value(kind, parts=[self.value(child, 'zeroinitializer') for child in kind.children()])
            return Value(kind, 'false' if kind == BOOL else '0u' if kind == UINT else '0.0')
        if kind in {FLOAT, HALF}:
            try:
                if kind == HALF and text.startswith('0xH'):
                    number = struct.unpack('>e', bytes.fromhex(text[3:]))[0]
                else:
                    number = struct.unpack('>d', bytes.fromhex(text[2:]))[0] if text.startswith('0x') else float(text)
                require(math.isfinite(number), 'UNSUPPORTED_NONFINITE_CONSTANT')
                if kind == HALF:
                    number = struct.unpack('e', struct.pack('e', number))[0]
                bits = struct.unpack('<I', struct.pack('<f', number))[0]
            except (ValueError, OverflowError, struct.error) as error:
                raise ValueError('INVALID_OR_UNSUPPORTED_FLOAT_CONSTANT') from error
            return Value(kind, f'uintBitsToFloat(0x{bits:08x}u)')
        if kind == BOOL:
            require(text in {'true', 'false', '0', '1'}, 'INVALID_BOOL_CONSTANT')
            return Value(kind, 'true' if text in {'true', '1'} else 'false')
        if kind == UINT:
            require(re.fullmatch(r'-?\d+', text) is not None, 'INVALID_UINT_CONSTANT')
            number = int(text)
            require(-(1 << 31) <= number < 1 << 32, 'INTEGER_CONSTANT_LIMIT')
            return Value(kind, str(number & 0xffffffff) + 'u')
        if kind.kind in {'vector', 'struct'}:
            left, right = ('<', '>') if kind.kind == 'vector' else ('<{', '}>')
            require(text.startswith(left) and text.endswith(right), 'UNSUPPORTED_AGGREGATE_CONSTANT')
            values = [self.typed(value) for value in split(text[len(left):-len(right)])]
            require(tuple(v.ty for v in values) == kind.children(), 'AGGREGATE_CONSTANT_TYPE_MISMATCH')
            return Value(kind, parts=values)
        raise ValueError('UNSUPPORTED_VALUE_TYPE: ' + kind.kind)

    def define(self, name, value):
        require(name is not None and name not in self.values, 'INVALID_OR_DUPLICATE_SSA_RESULT')
        if value.parts is None and value.code is not None:
            variable = 'v' + str(len(self.values))
            kind = value.ty.glsl()
            precise = 'precise ' if kind == 'float' or kind.startswith('vec') else ''
            expression = rounded_half(value.ty, value.code) if half_value(value.ty) else value.code
            self.lines.append(f' {precise}{kind} {variable}={expression};')
            value = Value(value.ty, variable)
        self.values[name] = value

    def instruction(self, line):
        # These annotations constrain optimization; they do not add operations.
        line = re.sub(r', !(?:dbg|tbaa|alias.scope|noalias) !\d+(?=,|$)', '', line)
        assignment = re.match(r'(%' + IDENT + r') = (.*)', line)
        name, text = (assignment[1], assignment[2]) if assignment else (None, line)
        text = re.sub(r'^tail ', '', text)
        op, _, rest = text.partition(' ')
        if op in {'fadd', 'fsub', 'fmul', 'fdiv', 'fneg', 'select', 'call'}:
            rest = re.sub(r'^(?:(?:fast|nnan|ninf|nsz|arcp|contract|reassoc|afn)\s+)*', '', rest)
        if op in {'fadd', 'fsub', 'fmul', 'fdiv'}:
            kind, operands = type_prefix(rest, self.aliases)
            require(floating(kind), 'UNSUPPORTED_ARITHMETIC_TYPE')
            values = split(operands)
            require(len(values) == 2, 'INVALID_BINARY_ARITY')
            a, b = [self.value(kind, item).expression() for item in values]
            symbol = {'fadd': '+', 'fsub': '-', 'fmul': '*', 'fdiv': '/'}[op]
            self.define(name, Value(kind, f'({a}){symbol}({b})'))
        elif op == 'fneg':
            value = self.typed(rest)
            require(floating(value.ty), 'UNSUPPORTED_NEGATION_TYPE')
            self.define(name, Value(value.ty, '-(' + value.expression() + ')'))
        elif op in {'fptrunc', 'fpext'}:
            pieces = rest.rsplit(' to ', 1)
            require(len(pieces) == 2, 'INVALID_FLOAT_CONVERSION')
            value = self.typed(pieces[0])
            kind, trailing = type_prefix(pieces[1], self.aliases)
            expected_source, expected_target = (FLOAT, HALF) if op == 'fptrunc' else (HALF, FLOAT)
            require(not trailing and ((value.ty == expected_source and kind == expected_target)
                or (value.ty.kind == kind.kind == 'vector' and value.ty.fields[0] == expected_source
                    and kind.fields[0] == expected_target and value.ty.fields[1] == kind.fields[1])), 'UNSUPPORTED_FLOAT_CONVERSION')
            self.define(name, Value(kind, value.expression()))
        elif op == 'icmp':
            predicate, _, rest = rest.partition(' ')
            kind, operands = type_prefix(rest, self.aliases)
            symbols = {'eq': '==', 'ne': '!=', 'ult': '<', 'ule': '<=', 'ugt': '>', 'uge': '>=',
                       'slt': '<', 'sle': '<=', 'sgt': '>', 'sge': '>='}
            require(kind == UINT and predicate in symbols, 'UNSUPPORTED_COMPARISON')
            values = split(operands)
            require(len(values) == 2, 'INVALID_COMPARISON_ARITY')
            a, b = [self.value(kind, item).expression() for item in values]
            if predicate.startswith('s'):
                a, b = f'int({a})', f'int({b})'
            self.define(name, Value(BOOL, f'({a}){symbols[predicate]}({b})'))
        elif op == 'select':
            values = [self.typed(item) for item in split(rest)]
            require(len(values) == 3 and values[0].ty == BOOL and values[1].ty == values[2].ty, 'UNSUPPORTED_SELECT')
            c, t, f = [item.expression() for item in values]
            self.define(name, Value(values[1].ty, f'({c})?({t}):({f})'))
        elif op == 'load':
            values = split(rest)
            require(len(values) in {2, 3}, 'UNSUPPORTED_LOAD')
            kind, tail = type_prefix(values[0], self.aliases)
            pointer = self.typed(values[1])
            require(not tail and kind == FLOAT and pointer.slot, 'UNSUPPORTED_LOAD')
            require(len(values) == 2 or re.fullmatch(r'align (?:1|2|4|8|16)', values[2]), 'UNSUPPORTED_LOAD_ATTRIBUTE')
            self.define(name, Value(FLOAT, 'beer_constants.slot0'))
        elif op == 'call':
            kind, tail = type_prefix(rest, self.aliases)
            match = re.fullmatch(r'@(' + IDENT + r')\((.*)\)(?: #[0-9]+)?', tail)
            require(match is not None and kind == FLOAT, 'UNSUPPORTED_CALL')
            intrinsic = re.fullmatch(r'(?:air|llvm)\.(?:fast_)?(sin|cos)\.f32', unquote(match[1]))
            values = [self.typed(item) for item in split(match[2])]
            require(intrinsic is not None and len(values) == 1 and values[0].ty == FLOAT, 'UNSUPPORTED_CALL')
            self.define(name, Value(FLOAT, intrinsic[1] + '(' + values[0].expression() + ')'))
        elif op in {'insertelement', 'extractelement', 'insertvalue', 'extractvalue'}:
            items = split(rest)
            insert = op.startswith('insert')
            require(len(items) == (3 if insert else 2), 'UNSUPPORTED_AGGREGATE_OPERATION')
            aggregate = self.typed(items[0])
            require(aggregate.ty.kind == ('vector' if op.endswith('element') else 'struct'), 'AGGREGATE_KIND_MISMATCH')
            index_text = items[-1]
            if op.endswith('element'):
                index_kind, index_text = type_prefix(index_text, self.aliases)
                require(index_kind in {UINT, Type('i64')}, 'VECTOR_INDEX_TYPE')
            require(re.fullmatch(r'\d+', index_text) is not None, 'UNSUPPORTED_DYNAMIC_INDEX')
            index = int(index_text)
            parts = aggregate.components()
            require(index < len(parts), 'AGGREGATE_INDEX_OUT_OF_RANGE')
            if insert:
                value = self.typed(items[1])
                require(value.ty == parts[index].ty, 'AGGREGATE_MEMBER_TYPE_MISMATCH')
                parts[index] = value
                self.define(name, Value(aggregate.ty, parts=parts))
            else:
                self.define(name, parts[index])
        elif op == 'ret':
            require(name is None, 'INVALID_RETURN')
            value = self.typed(rest)
            require(value.ty == self.function.result, 'RETURN_TYPE_MISMATCH')
            fields = value.components() if value.ty.kind == 'struct' else [value]
            require(len(fields) == len(self.function.outputs), 'OUTPUT_FIELD_COUNT_MISMATCH')
            for field, out in zip(fields, self.function.outputs):
                if 'beer.inactive' in out:
                    continue
                if self.vertex and 'air.position' in out:
                    self.lines.append(f' gl_Position={field.expression()}; gl_Position.y=-gl_Position.y;')
                elif self.vertex and 'air.vertex_output' in out:
                    slot = self.interface.get(out['air.vertex_output'][0])
                    if slot:
                        self.lines.append(f' beer_v{slot[0]}={field.expression()};')
                elif not self.vertex and 'air.render_target' in out:
                    self.lines.append(' beer_color=' + field.expression() + ';')
                else:
                    raise ValueError('UNSUPPORTED_OUTPUT')
            return True
        else:
            raise ValueError('UNSUPPORTED_OPCODE: ' + op)
        return False

    def run(self):
        returned = False
        for line in self.function.instructions:
            require(not returned, 'INSTRUCTION_AFTER_RETURN')
            returned = self.instruction(line)
        require(returned, 'RETURN_REQUIRED')
        return '\n'.join(self.lines + ['}']) + '\n'


def disassemble(data, folder, name):
    require(data[:4] in {b'BC\xc0\xde', b'\xde\xc0\x17\x0b'}, 'AIR_INPUT: invalid bitcode magic')
    binary, output = folder / (name + '.bc'), folder / (name + '.ll')
    binary.write_bytes(data)
    result = subprocess.run([str(build.LLVM_DIS), str(binary), '-o', str(output)], capture_output=True, env=build.environment())
    require(result.returncode == 0, 'AIR_INPUT: LLVM refused bitcode: ' + result.stderr.decode(errors='replace')[:300])
    require(output.stat().st_size <= 4 * 1024 * 1024, 'LLVM_TEXT_LIMIT')
    # llvm-as verifies the disassembled module without a target-machine/codegen
    # pass. Its verification is target-neutral, including for the AIR triple.
    verified = folder / (name + '-verified.bc')
    result = subprocess.run([str(build.LLVM_AS), str(output), '-o', str(verified)], capture_output=True, env=build.environment())
    require(result.returncode == 0, 'AIR_INPUT: LLVM verification failed: ' + result.stderr.decode(errors='replace')[:300])
    return output.read_text()


def main():
    require(len(sys.argv) in {5, 6}, 'USAGE: lower.py INPUT VERTEX FRAGMENT OUTPUT [CONSTANTS_JSON]')
    started = time.monotonic()
    path, vertex_name, fragment_name, folder = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4])
    constants = normalize(json.loads(Path(sys.argv[5]).read_text()) if len(sys.argv) == 6 else None)
    require(path.stat().st_size <= 8 * 1024 * 1024, 'INPUT_LIMIT')
    data = path.read_bytes()
    folder.mkdir(parents=True, exist_ok=True)
    if data.startswith(b'MTLB'):
        modules = metallib_modules(data, {vertex_name: 0, fragment_name: 1})
        vertex_text = disassemble(modules[vertex_name], folder, 'vertex-input')
        fragment_text = disassemble(modules[fragment_name], folder, 'fragment-input')
    else:
        vertex_text = fragment_text = disassemble(data, folder, 'input')
    vertex_text, vspecial = specialize(vertex_text, constants['vertex'], folder, 'vertex')
    fragment_text, fspecial = specialize(fragment_text, constants['fragment'], folder, 'fragment')
    vertex, va = parse_ir(vertex_text, vertex_name, 'vertex')
    fragment, fa = parse_ir(fragment_text, fragment_name, 'fragment')
    interface = link(vertex, fragment)
    vertex_glsl, fragment_glsl = Lower(vertex, va, interface).run(), Lower(fragment, fa, interface).run()
    require(len(vertex_glsl) + len(fragment_glsl) <= 1024 * 1024, 'LOWERING_OUTPUT_LIMIT')
    (folder / 'vertex.vert').write_text(vertex_glsl)
    (folder / 'fragment.frag').write_text(fragment_glsl)
    metadata = {'compiler': 'Independent Beer AIR compiler', 'semantics_version': 4,
                'reader': 'Beer metallib + LLVM-text reader; generic LLVM 21 bitcode disassembler',
                'metal2vulkan_used': False, 'full_metal2vulkan_lowering_used': False,
                'backend': 'Beer lowering -> GLSL 450 -> glslang -> SPIR-V',
                'vertex': vertex_name, 'fragment': fragment_name,
                'vertex_instructions': len(vertex.instructions), 'fragment_instructions': len(fragment.instructions),
                'varyings': len(interface), 'lowering_seconds': time.monotonic() - started,
                'specialization': {'vertex': vspecial, 'fragment': fspecial},
                'precision_notes': ['GPU-native float32 arithmetic/transcendentals; no bit-exact Apple math claim',
                    'half operations use float32 arithmetic with binary16 pack/unpack rounding at value boundaries and fragment input'],
                'ios_ui_rendered': False}
    (folder / 'metadata.json').write_text(json.dumps(metadata, indent=2))
    print('BEER_AIR_LOWERED', len(vertex.instructions), len(fragment.instructions))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, UnicodeError) as error:
        print('BEER_AIR_REFUSED', json.dumps({'error': str(error)}), file=sys.stderr)
        raise SystemExit(2)
