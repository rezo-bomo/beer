"""Original Beer binding of typed AIR function constants and conditional interfaces.

LLVM only performs generic, target-neutral constant propagation/static initialization.
The Metal indices, types, required flags, defined queries and ABI predicates are Beer.
"""
import json
import importlib.util
from pathlib import Path
import re
import subprocess
from reader import IDENT, require, split, unquote

_spec = importlib.util.spec_from_file_location('beer_specialize_build', Path(__file__).with_name('build.py'))
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

KINDS = {'bool': (8, 0, 1), 'uchar': (8, 0, 255), 'ushort': (16, 0, 65535),
         'uint': (32, 0, (1 << 32) - 1), 'int': (32, -(1 << 31), (1 << 31) - 1)}


def normalize(constants):
    constants = {} if constants is None else constants
    require(isinstance(constants, dict) and set(constants) <= {'vertex', 'fragment'}, 'INVALID_CONSTANT_STAGES')
    result = {}
    for stage in ['vertex', 'fragment']:
        supplied = constants.get(stage, {})
        require(isinstance(supplied, dict) and len(supplied) <= 256, 'FUNCTION_CONSTANT_LIMIT')
        values = {}
        for key, value in supplied.items():
            require(isinstance(key, str), 'INVALID_FUNCTION_CONSTANT_BINDING')
            if key.startswith('name:'):
                require(re.fullmatch(r'[A-Za-z_][A-Za-z_0-9.$]{0,254}', key[5:]) is not None,
                        'INVALID_FUNCTION_CONSTANT_NAME')
            else:
                require(re.fullmatch(r'0|[1-9][0-9]{0,4}', key) and int(key) <= 65535,
                        'INVALID_FUNCTION_CONSTANT_INDEX')
            require(isinstance(value, dict) and set(value) == {'type', 'value'} and isinstance(value['type'], str) and value['type'] in KINDS,
                    'UNSUPPORTED_FUNCTION_CONSTANT_TYPE')
            number = value['value']
            _, low, high = KINDS[value['type']]
            require(isinstance(number, (int, bool)) and low <= number <= high, 'FUNCTION_CONSTANT_VALUE_RANGE')
            require(not isinstance(number, bool) or value['type'] == 'bool', 'FUNCTION_CONSTANT_TYPE_MISMATCH')
            values[key] = {'type': value['type'], 'value': int(number)}
        result[stage] = dict(sorted(values.items()))
    return result


def specialize(text, supplied, folder, stage):
    named = re.search(r'^!air.function_constants = !\{(.*)\}$', text, re.M)
    if not named:
        return text, {'applied': False, 'bound': [], 'inactive_abi_nodes': 0}
    nodes = {int(m[1]): m[2] for m in re.finditer(r'^!(\d+) = !\{(.*)\}$', text, re.M)}
    records, defined, bound, names = {}, set(), [], set()
    for item in split(named[1]):
        require(re.fullmatch(r'!\d+', item) is not None and int(item[1:]) in nodes, 'INVALID_CONSTANT_METADATA')
        fields = split(nodes[int(item[1:])])
        require(len(fields) == 5, 'UNSUPPORTED_CONSTANT_METADATA')
        pointer = re.fullmatch(r'ptr addrspace\(2\) @(' + IDENT + ')', fields[0])
        require(pointer is not None and fields[1].startswith('!"') and fields[2].startswith('!"'), 'INVALID_CONSTANT_DECLARATION')
        symbol, kind, name = pointer[1], unquote(fields[1][1:]), unquote(fields[2][1:])
        require(kind in KINDS and re.fullmatch(r'i32 \d+', fields[3]) and fields[4] in {'i1 true', 'i1 false'},
                'UNSUPPORTED_CONSTANT_DECLARATION')
        index = str(int(fields[3][4:]))
        require(index not in records and symbol not in records.values() and name not in names and 0 <= int(index) <= 65535, 'DUPLICATE_OR_INVALID_CONSTANT_INDEX')
        records[index] = symbol
        names.add(name)
        indexed, named_value = supplied.get(index), supplied.get('name:' + name)
        require(indexed is None or named_value is None or indexed == named_value,
                'AMBIGUOUS_FUNCTION_CONSTANT_BINDING: ' + name)
        value = indexed if indexed is not None else named_value
        require(value is not None or fields[4] != 'i1 true', 'NEEDS_INPUT: required function constant ' + index + ' (' + name + ')')
        if value is None:
            continue
        require(value['type'] == kind, 'FUNCTION_CONSTANT_TYPE_MISMATCH: ' + index)
        bits = KINDS[kind][0]
        declaration = re.compile(r'^(@' + re.escape(symbol) + r' = [^\n]*?)externally_initialized constant i' + str(bits) + r' (?:undef|poison)(,.*)$', re.M)
        text, count = declaration.subn(lambda m: m[1] + 'constant i' + str(bits) + ' ' + str(value['value']) + m[2], text)
        require(count == 1, 'UNSUPPORTED_CONSTANT_GLOBAL: ' + index)
        defined.add(symbol)
        bound.append({'index': int(index), 'name': name, 'binding': 'index' if indexed is not None else 'name', **value})

    # The defined query is a Metal operation, resolved from the actual supplied map.
    query = re.compile(r'^(\s*%' + IDENT + r') = (?:tail )?call i1 @air\.is_function_constant_defined\(ptr addrspace\(2\)(?: [a-z]+\([^)]*\))* @(' + IDENT + r')\)(?: #\d+)?(?:, ![^\n]+)?$', re.M)
    def defined_query(match):
        require(match[2] in records.values(), 'DEFINED_QUERY_NOT_A_FUNCTION_CONSTANT')
        return match[1] + ' = icmp eq i1 ' + ('true' if match[2] in defined else 'false') + ', true'
    text = query.sub(defined_query, text)
    require(not re.search(r'\bcall i1 @air\.is_function_constant_defined', text), 'UNSUPPORTED_DEFINED_QUERY')

    # Keep predicate globals alive so LLVM cannot erase their metadata-only values.
    predicates = set()
    for line in text.splitlines():
        condition = re.search(r'!"air.function_constant", !(\d+)', line)
        if condition:
            record = nodes.get(int(condition[1]), '')
            pointer = re.match(r'ptr addrspace\(2\) @(' + IDENT + r'), !"bool", ', record)
            require(pointer is not None, 'UNSUPPORTED_ABI_PREDICATE')
            predicates.add(pointer[1])
    # compiler.used is only a retention hint. Extend it without replacing any code.
    retention = sorted(predicates)
    text = re.sub(r'^@llvm.compiler.used =[^\n]*\n', '', text, flags=re.M)
    if retention:
        used = ', '.join('ptr addrspacecast (ptr addrspace(2) @' + symbol + ' to ptr)' for symbol in retention)
        text += '\n@llvm.compiler.used = appending global [' + str(len(retention)) + ' x ptr] [' + used + '], section "llvm.metadata"\n'
    source, output = Path(folder) / (stage + '-specialize.ll'), Path(folder) / (stage + '-specialized.ll')
    source.write_text(text)
    result = subprocess.run([str(build.LLVM_OPT), '-mtriple=spir64-unknown-unknown',
        '-passes=globalopt,ipsccp,instcombine,simplifycfg,dce,globalopt,instcombine,simplifycfg', '-S', str(source), '-o', str(output)],
        env=build.environment(), capture_output=True)
    require(result.returncode == 0, 'SPECIALIZATION_LLVM_REFUSED: ' + result.stderr.decode(errors='replace')[:500])
    require(output.stat().st_size <= 4 * 1024 * 1024, 'SPECIALIZATION_OUTPUT_LIMIT')
    text = output.read_text()
    require(not re.search(r'^define .*section "air.static_init"', text, re.M),
            'NEEDS_INPUT: static initializer did not resolve with supplied function constants')
    predicate_values = {}
    for symbol in retention:
        match = re.search(r'^@' + re.escape(symbol) + r' = [^\n]*\b(?:global|constant) i8 ([01]),', text, re.M)
        require(match is not None, 'UNRESOLVED_ABI_PREDICATE')
        predicate_values[symbol] = match[1] == '1'
    # LLVM may renumber metadata. Read predicate references from the optimized IR.
    optimized_nodes = {int(m[1]): m[2] for m in re.finditer(r'^!(\d+) = (?:distinct )?!\{(.*)\}$', text, re.M)}
    inactive = 0
    def predicate(match):
        nonlocal inactive
        node = optimized_nodes.get(int(match[1]), '')
        pointer = re.match(r'ptr addrspace\(2\) @(' + IDENT + r'), !"bool", ', node)
        require(pointer is not None and pointer[1] in predicate_values, 'SPECIALIZED_ABI_PREDICATE_MISSING')
        if predicate_values[pointer[1]]:
            return ''
        inactive += 1
        return '!"beer.inactive", '
    text = re.sub(r'!"air.function_constant", !(\d+), ', predicate, text)
    text = re.sub(r'^!air.function_constants =[^\n]*\n', '', text, flags=re.M)
    # Restore the input's ABI identity; no host machine code is generated.
    triple = re.search(r'^target triple = .*$', source.read_text(), re.M)
    if triple:
        text = re.sub(r'^target triple = .*$', lambda _: triple[0], text, flags=re.M)
    return text, {'applied': True, 'bound': bound, 'inactive_abi_nodes': inactive,
                  'predicate_values': {unquote(key): value for key, value in predicate_values.items()},
                  'optimizer': 'generic LLVM passes, no Metal translator or host machine code'}
