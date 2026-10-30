#!/usr/bin/env python3
"""Exercise Beer-owned AIR lowering, cache correctness, and steady-state GPU cost."""
import argparse
import ctypes as C
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from PIL import Image

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent
sys.path.insert(0, str(HERE))
from compiler import BeerAirCompiler, CompileError, build
sys.path.insert(0, str(ENGINE))
import build as native_build
sys.path.insert(0, str(ENGINE / 'guest'))
import host_bridge


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    if os.environ.get('BEER_AIR_VERIFY_EXEC') != '1':
        env = native_build.environment()
        env['BEER_AIR_VERIFY_EXEC'] = '1'
        os.execve(sys.executable, [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]], env)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frames', type=int, default=300)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--gpu', default=native_build.default_gpu())
    args = parser.parse_args()
    if not 60 <= args.frames <= 3600:
        raise ValueError('Use 60..3600 measured frames')
    root = build.ROOT
    out = args.output or root / 'run/beer-air' / datetime.now().strftime('%Y%m%d-%H%M%S')
    out.mkdir(parents=True, exist_ok=False)
    report = {'scope': 'Beer-owned AIR 2.3 lowering -> glslang SPIR-V -> hardware Vulkan, host-only subset',
              'ios_ui_rendered': False, 'full_metal2vulkan_lowering_used': False,
              'metal2vulkan_used': False, 'reader': 'Beer parser with generic LLVM bitcode disassembly',
              'checks': [], 'frames_measured': args.frames}
    llvm = root / 'toolchain/llvm21-root/usr/lib/llvm-21/bin/llvm-as'
    env = dict(os.environ)
    env['LD_LIBRARY_PATH'] = str(root / 'toolchain/llvm21-root/usr/lib/x86_64-linux-gnu') + ':' + env.get('LD_LIBRARY_PATH', '')
    fixture = (HERE / 'fixtures/rotating.ll').read_text()

    def assemble(source, name):
        path = out / (name + '.ll')
        path.write_text(source)
        target = out / (name + '.bc')
        subprocess.run([str(llvm), str(path), '-o', str(target)], env=env, check=True)
        return target.read_bytes()

    def check(name):
        report['checks'].append(name)
        print('PASS', name, flush=True)

    def pack_library(vertex, fragment):
        # A synthetic test container made only from our authored AIR functions.
        modules = [('beer_vertex', 0, vertex), ('beer_fragment', 1, fragment)]
        records, offset = [], 0
        def tag(name, data):
            return name + struct.pack('<H', len(data)) + data
        for i, (name, stage, module) in enumerate(modules):
            tags = tag(b'NAME', name.encode() + b'\0') + tag(b'TYPE', bytes([stage]))
            tags += tag(b'HASH', hashlib.sha256(module).digest()) + tag(b'MDSZ', struct.pack('<Q', len(module)))
            tags += tag(b'OFFT', struct.pack('<QQQ', i * 8, i * 8, offset)) + tag(b'VERS', struct.pack('<HHHH', 2, 3, 2, 3)) + b'ENDT'
            records.append(struct.pack('<I', len(tags) + 4) + tags)
            offset += len(module)
        table = b''.join(records)
        public = 88 + 4 + len(table) + 4
        private, code = public + 16, public + 32
        header = bytearray(88)
        header[:4] = b'MTLB'
        struct.pack_into('<HHHBBHH', header, 4, 1, 2, 3, 0, 2, 14, 0)
        struct.pack_into('<Q', header, 16, code + offset)
        struct.pack_into('<QQQQQQQQ', header, 24, 88, len(table), public, 16, private, 16, code, offset)
        metadata = (struct.pack('<I', 8) + b'ENDT') * 4
        return bytes(header) + struct.pack('<I', 2) + table + b'ENDT' + metadata + vertex + fragment

    data = assemble(fixture, 'owned-rotating')
    vertex_source = re.sub(r'^define <4 x float> @beer_fragment.*?^}\n', '', fixture, flags=re.M | re.S)
    vertex_source = re.sub(r'^!(?:air\.fragment|1[0-4]) =.*\n', '', vertex_source, flags=re.M)
    fragment_source = re.sub(r'^define <\{<4 x float>, <4 x float>}> @beer_vertex.*?^}\n', '', fixture, flags=re.M | re.S)
    fragment_source = re.sub(r'^!(?:air\.vertex|[0-6]) =.*\n', '', fragment_source, flags=re.M)
    library = pack_library(assemble(vertex_source, 'vertex-only'), assemble(fragment_source, 'fragment-only'))
    started = time.perf_counter()
    compiler = BeerAirCompiler(out / 'private-cache')
    artifact = compiler.compile(data, 'beer_vertex', 'beer_fragment')
    report['cold_initialization_compile_validate_ms'] = (time.perf_counter() - started) * 1000
    report['lowering'] = json.loads(artifact.metadata_json)
    check('owned AIR decoded, lowered by Beer, and SPIR-V independently validated')
    cold_count = compiler.stats['compilations']
    hits = []
    for _ in range(1000):
        started = time.perf_counter_ns()
        cached = compiler.compile(data, 'beer_vertex', 'beer_fragment')
        hits.append((time.perf_counter_ns() - started) / 1000)
        assert cached is artifact
    assert compiler.stats['compilations'] == cold_count and compiler.stats['memory_hits'] == 1000
    report['memory_cache_lookup_us'] = {'median': statistics.median(hits), 'p95': sorted(hits)[949]}
    check('1000 memory cache hits start zero compiler workers')
    second = BeerAirCompiler(out / 'private-cache')
    started = time.perf_counter()
    disk = second.compile(data, 'beer_vertex', 'beer_fragment')
    report['disk_cache_lookup_ms'] = (time.perf_counter() - started) * 1000
    assert disk.vertex_spirv == artifact.vertex_spirv and second.stats['disk_hits'] == 1 and second.stats['compilations'] == 0
    check('new compiler session reuses checksum-verified disk artifact')
    packed = compiler.compile(library, 'beer_vertex', 'beer_fragment')
    assert packed.vertex_spirv == artifact.vertex_spirv and packed.fragment_spirv == artifact.fragment_spirv
    check('Beer metallib parser extracts two hash-checked function modules into identical SPIR-V')

    api = host_bridge.backend(args.gpu)
    error = C.create_string_buffer(2048)
    vk = api.beer_vk_create(error, len(error))
    if not vk:
        raise RuntimeError(error.value.decode())
    report['gpu'] = api.beer_vk_name(vk).decode()
    report['requested_gpu'] = args.gpu
    report['vulkan_validation_enabled'] = True
    pixels = C.POINTER(C.c_uint8)()
    clear = (C.c_float * 4)(.025, .03, .04, 1)

    def pipeline(value, label):
        vertex, fragment = value.materialize(out / label)
        if not api.beer_vk_pipeline(vk, os.fsencode(vertex), os.fsencode(fragment), error, len(error)):
            raise RuntimeError(error.value.decode())

    def draw(angle):
        if not api.beer_vk_draw(vk, 512, 512, clear, angle, 0, 3, None, C.byref(pixels), error, len(error)):
            raise RuntimeError(error.value.decode())

    try:
        pipeline(artifact, 'baseline-pipeline')
        frames = []
        for frame in range(3):
            draw(frame * math.pi / 2)
            rgba = C.string_at(pixels, 512 * 512 * 4)
            image = Image.frombytes('RGBA', (512, 512), rgba)
            image.save(out / f'air-gpu-frame-{frame}.png')
            reference = root / f'run/verification/metal-rotations/frame-{frame}.ppm'
            if not reference.exists():
                raise RuntimeError('Native reference missing: run beer test-metal first')
            expected = Image.open(reference).convert('RGBA').tobytes()
            if rgba != expected:
                differences = sum(a != b for a, b in zip(rgba, expected))
                raise AssertionError(f'AIR vs independent MSL path differs in {differences} channel bytes')
            frames.append(digest(rgba))
        assert len(set(frames)) == 3
        report['reference_frame_sha256s'] = frames
        check('three rotated AIR GPU frames match every byte of the independent MSL path')

        counts_before_frames = dict(compiler.stats)
        for frame in range(20):
            draw(frame * .025)
        timings = []
        wall = time.perf_counter()
        for frame in range(args.frames):
            started = time.perf_counter_ns()
            draw(frame * .025)
            timings.append((time.perf_counter_ns() - started) / 1_000_000)
        wall = time.perf_counter() - wall
        assert compiler.stats == counts_before_frames
        report['steady_state'] = {'median_ms': statistics.median(timings),
                                 'p95_ms': sorted(timings)[math.ceil(len(timings) * .95) - 1],
                                 'max_ms': max(timings), 'wall_seconds': wall,
                                 'observed_fps': args.frames / wall, 'compiler_workers_started': 0,
                                 'includes': 'CPU submission + GPU draw + readback + fence; offscreen, no guest transport/presentation'}
        check('persistent Vulkan pipeline renders measured frames with zero translation work')

        renamed = assemble(fixture.replace('beer_vertex', 'different_vertex').replace('beer_fragment', 'different_fragment')
                           .replace('user(beer_color)', 'user(other_name)'), 'renamed')
        renamed_artifact = compiler.compile(renamed, 'different_vertex', 'different_fragment')
        pipeline(renamed_artifact, 'renamed-pipeline')
        for frame in range(3):
            draw(frame * math.pi / 2)
            assert digest(C.string_at(pixels, 512 * 512 * 4)) == frames[frame]
        check('renamed functions and varying keys preserve identical GPU results')

        changed = fixture.replace('  ret <4 x float> %varying',
            '  %black = fmul <4 x float> %varying, zeroinitializer\n'
            '  %magenta = fadd <4 x float> %black, <float 1.0, float 0.0, float 1.0, float 1.0>\n'
            '  ret <4 x float> %magenta')
        changed_artifact = compiler.compile(assemble(changed, 'changed-color'), 'beer_vertex', 'beer_fragment')
        pipeline(changed_artifact, 'changed-pipeline')
        draw(0)
        rgba = C.string_at(pixels, 512 * 512 * 4)
        center = (256 * 512 + 256) * 4
        assert rgba[center:center + 4] == bytes([255, 0, 255, 255]) and digest(rgba) != frames[0]
        Image.frombytes('RGBA', (512, 512), rgba).save(out / 'changed-air-color.png')
        check('changed AIR operations produce changed magenta GPU pixels')

        specialized = assemble((HERE / 'fixtures/specialized.ll').read_text(), 'specialized')
        def constants(mode, present):
            supplied = {'7': {'type': 'bool', 'value': mode}}
            if present:
                supplied['8'] = {'type': 'uchar', 'value': 0}
            return {'vertex': supplied, 'fragment': supplied}
        special_results = []
        for mode, present, expected in [(False, True, frames[0]), (True, False, frames[0]), (True, True, digest(rgba))]:
            artifact_special = compiler.compile(specialized, 'beer_vertex', 'beer_fragment', constants(mode, present))
            pipeline(artifact_special, f'specialized-{int(mode)}-{int(present)}')
            draw(0)
            actual = C.string_at(pixels, 512 * 512 * 4)
            assert digest(actual) == expected
            special_results.append(artifact_special)
        assert len({p.key for p in special_results}) == 3
        assert json.loads(special_results[-1].metadata_json)['specialization']['fragment']['inactive_abi_nodes'] == 1
        Image.frombytes('RGBA', (512, 512), actual).save(out / 'function-constant-color.png')
        check('typed function constants and generic static-initializer folding change hardware pixels')
        check('unset optional constant differs from a supplied zero through the AIR defined query')
        check('specialized ABI predicates remove inactive fragment inputs without reading undefined values')
        assert compiler.compile(specialized, 'beer_vertex', 'beer_fragment', constants(True, True)) is special_results[-1]
        isolated = BeerAirCompiler(compiler.cache)
        disk_special = isolated.compile(specialized, 'beer_vertex', 'beer_fragment', constants(True, True))
        assert disk_special.key == special_results[-1].key and disk_special.fragment_spirv == special_results[-1].fragment_spirv
        assert isolated.stats['disk_hits'] == 1 and isolated.stats['compilations'] == 0
        check('specialization values and defined state isolate memory and verified disk caches')
        named_constants = {stage: {'name:beer_mode': {'type': 'bool', 'value': True},
                                  'name:beer_optional': {'type': 'uchar', 'value': 0}}
                           for stage in ['vertex', 'fragment']}
        named_artifact = compiler.compile(specialized, 'beer_vertex', 'beer_fragment', named_constants)
        pipeline(named_artifact, 'named-constants')
        draw(0)
        assert C.string_at(pixels, 512 * 512 * 4) == actual
        assert all(item['binding'] == 'name' for item in json.loads(named_artifact.metadata_json)['specialization']['fragment']['bound'])
        check('named constants resolve through AIR metadata into identical hardware pixels')
        ambiguous = {stage: dict(values) for stage, values in named_constants.items()}
        ambiguous['fragment']['7'] = {'type': 'bool', 'value': False}
        try:
            compiler.compile(specialized, 'beer_vertex', 'beer_fragment', ambiguous)
        except CompileError as failure:
            assert 'AMBIGUOUS_FUNCTION_CONSTANT_BINDING' in str(failure), str(failure)
        else:
            raise AssertionError('Conflicting name and index were silently chosen')
        check('conflicting named and indexed bindings are refused explicitly')
        for supplied, reason in [({}, 'required function constant'),
                ({'fragment': {'7': {'type': 'uchar', 'value': 1}}, 'vertex': constants(True, True)['vertex']}, 'FUNCTION_CONSTANT_TYPE_MISMATCH')]:
            try:
                compiler.compile(specialized, 'beer_vertex', 'beer_fragment', supplied)
            except CompileError as failure:
                assert reason in str(failure), str(failure)
            else:
                raise AssertionError('Invalid function constants succeeded')
        check('missing required and mismatched function constants refuse pipeline creation')
        half_fixture = (HERE / 'fixtures/half.ll').read_text()
        half_artifact = compiler.compile(assemble(half_fixture, 'half-operations'), 'beer_vertex', 'beer_fragment')
        pipeline(half_artifact, 'half-operations')
        draw(0)
        def q(number):
            return struct.unpack('e', struct.pack('e', number))[0]
        expected_half = [round((q(q(1.0003) + q(.0003)) - 1) * 1000 * 255),
                         round(q(q(1 / 3) + q(1 / 3)) * 255),
                         round(q(q(q(1 / 3) * q(1 / 3)) / q(2)) * 255), 255]
        half_pixels = C.string_at(pixels, 512 * 512 * 4)
        assert half_pixels[center:center + 4] == bytes(expected_half), (half_pixels[center:center + 4], expected_half)
        Image.frombytes('RGBA', (512, 512), half_pixels).save(out / 'half-arithmetic.png')
        check('GPU half scalar/vector arithmetic and conversions match independent binary16 numeric expectations')
        half_output = half_fixture.replace('define <4 x float> @beer_fragment', 'define <4 x half> @beer_fragment')
        half_output = half_output.replace('  ret <4 x float> %o3', '  %out_half = fptrunc <4 x float> %o3 to <4 x half>\n  ret <4 x half> %out_half')
        pipeline(compiler.compile(assemble(half_output, 'half-output'), 'beer_vertex', 'beer_fragment'), 'half-output')
        draw(0)
        assert C.string_at(pixels, 512 * 512 * 4)[center:center + 4] == bytes(expected_half)
        check('half4 fragment outputs produce the expected hardware framebuffer values')
        half_input = (HERE / 'fixtures/half-input.ll').read_text()
        samples = []
        reference_input = half_input.replace('<4 x half>', '<4 x float>').replace('half 0xH3C00', 'float 1.0').replace('half 0xH0000', 'float 0.0')
        reference_input = reference_input.replace('%wide = fpext half %v to float', '%wide = fadd float %v, 0.0').replace('!"half4"', '!"float4"')
        for label, source in [('half-input', half_input), ('float-input-control', reference_input)]:
            pipeline(compiler.compile(assemble(source, label), 'beer_vertex', 'beer_fragment'), label)
            if not api.beer_vk_draw(vk, 510, 510, clear, 0, 0, 3, None, C.byref(pixels), error, len(error)):
                raise RuntimeError(error.value.decode())
            result = C.string_at(pixels, 510 * 510 * 4)
            point = (255 * 510 + 255) * 4
            samples.append(result[point])
        assert samples[0] == 0 and samples[1] > 20, samples
        check('half vertex varyings round after interpolation; float control exposes the amplified difference')
    finally:
        api.beer_vk_destroy(vk)

    for name, payload, reason in [
        ('unsupported-op', assemble(fixture.replace('%xx = fmul', '%xx = frem'), 'unsupported'), 'UNSUPPORTED_OPCODE'),
        ('undefined-position', assemble(fixture.replace('%p2, float 1.0, i32 3', '%p2, float 1.0, i32 2'), 'undefined'), 'UNDEFINED_VALUE_READ'),
        ('truncated-bitcode', data[:32], 'AIR_INPUT'),
        ('corrupt-metallib', library[:-1] + bytes([library[-1] ^ 1]), 'METALLIB_HASH_MISMATCH'),
    ]:
        key = compiler.key(payload, 'beer_vertex', 'beer_fragment')
        try:
            compiler.compile(payload, 'beer_vertex', 'beer_fragment')
        except CompileError as failure:
            assert failure.code == 'REFUSED' and reason in str(failure), str(failure)
        else:
            raise AssertionError('Unsupported input succeeded: ' + name)
        assert not (compiler.cache / key).exists()
        check(name + ' refused without publishing a shader artifact')

    corrupt = compiler.cache / artifact.key / 'vertex.spv'
    corrupt.write_bytes(b'broken')
    fresh = BeerAirCompiler(compiler.cache)
    recovered = fresh.compile(data, 'beer_vertex', 'beer_fragment')
    assert recovered.vertex_spirv == artifact.vertex_spirv
    assert fresh.stats['corrupt_entries'] == 1 and fresh.stats['compilations'] == 1
    check('corrupt disk cache is rejected and recompiled')
    report['compiler_stats'] = compiler.stats
    report['recovery_stats'] = fresh.stats
    report['compiler_source_fingerprint'] = build.fingerprint()
    report['passed'] = True
    (out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
