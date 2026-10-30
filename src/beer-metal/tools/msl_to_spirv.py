#!/usr/bin/env python3
"""Beer MSL subset compiler. Translates source expressions, never substitutes a demo shader.

Supported: one vertex and fragment entry, float/vector varyings, vertex_id,
one float buffer(0), fixed-size local vector arrays, scalar/vector arithmetic.
This is a source compiler for this subset, not a metallib/AIR decoder.
Unsupported declarations/attributes are rejected. GLSL and validated SPIR-V are retained.
"""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

TYPES = {'float': 'float', 'float2': 'vec2', 'float3': 'vec3', 'float4': 'vec4', 'uint': 'uint', 'int': 'int'}

def balanced(text, start, left='{', right='}'):
    depth = 0
    for i in range(start, len(text)):
        if text[i] == left: depth += 1
        elif text[i] == right:
            depth -= 1
            if not depth: return text[start+1:i], i+1
    raise ValueError('Unclosed ' + left)

def translate(source):
    source = re.sub(r'/\*.*?\*/|//[^\n]*', '', source, flags=re.S)
    source = re.sub(r'^\s*#include\s*<metal_stdlib>\s*$', '', source, flags=re.M)
    source = re.sub(r'\busing\s+namespace\s+metal\s*;', '', source)
    structs, functions = {}, {}
    remaining = source
    while remaining.strip():
        remaining = remaining.lstrip()
        m = re.match(r'struct\s+(\w+)\s*\{', remaining)
        if m:
            body, end = balanced(remaining, m.end()-1)
            fields = []
            for field in body.split(';'):
                if not field.strip(): continue
                f = re.fullmatch(r'\s*(float[234]?)\s+(\w+)\s*(\[\[position\]\])?\s*', field)
                if not f: raise ValueError('Unsupported varying field: ' + field)
                fields.append((f[1], f[2], bool(f[3])))
            if not re.match(r'\s*;', remaining[end:]): raise ValueError('Missing struct semicolon')
            structs[m[1]] = fields
            remaining = re.sub(r'^\s*;', '', remaining[end:], count=1)
            continue
        m = re.match(r'(vertex|fragment)\s+(\w+)\s+(\w+)\s*\(', remaining)
        if not m: raise ValueError('Unsupported MSL declaration: ' + remaining[:100])
        params, end = balanced(remaining, m.end()-1, '(', ')')
        tail = remaining[end:].lstrip()
        if not tail.startswith('{'): raise ValueError('Missing function body')
        body, end = balanced(tail, 0)
        if m[1] in functions: raise ValueError('Only one entry per stage is supported')
        functions[m[1]] = (m[2], m[3], params, body)
        remaining = tail[end:]
    if set(functions) != {'vertex', 'fragment'}: raise ValueError('Need one vertex and one fragment entry')
    vt, vn, vp, vb = functions['vertex']
    ft, fn, fp, fb = functions['fragment']
    if vt not in structs or ft != 'float4': raise ValueError('Unsupported entry return types')
    fields = structs[vt]
    positions = [f for f in fields if f[2]]
    if len(positions) != 1 or positions[0][0] != 'float4': raise ValueError('Need exactly one float4 [[position]]')
    attr = re.fullmatch(r'\s*uint\s+(\w+)\s*\[\[vertex_id\]\]\s*,\s*constant\s+float\s*&\s*(\w+)\s*\[\[buffer\(0\)\]\]\s*', vp)
    frag = re.fullmatch(r'\s*'+re.escape(vt)+r'\s+(\w+)\s*\[\[stage_in\]\]\s*', fp)
    if not attr or not frag: raise ValueError('Unsupported entry parameters/buffer binding')
    if re.search(r'\[\[|\]\]|\b(texture\w*|sampler|device|threadgroup|discard_fragment|atomic\w*)\b', vb+fb):
        raise ValueError('Unsupported shader feature')
    def body_glsl(body):
        for a,b in TYPES.items(): body = re.sub(r'\b'+a+r'\b', b, body)
        # Local MSL arrays use C initializers; GLSL needs a typed array constructor.
        pattern = r'\b(vec[234]|float|uint|int)\s+(\w+)\s*\[\s*(\d+)\s*\]\s*=\s*\{([^{}]*)\}'
        body = re.sub(pattern, lambda m:f'{m[1]} {m[2]}[{m[3]}] = {m[1]}[{m[3]}]({m[4]})', body)
        return body
    struct = 'struct '+vt+' { '+''.join(TYPES[t]+' '+n+'; ' for t,n,_ in fields)+'};\n'
    varyings = [f for f in fields if not f[2]]
    prefix = '#version 450\n'+struct
    vi = ''.join(f'layout(location={i}) out {TYPES[t]} beer_{n};\n' for i,(t,n,_) in enumerate(varyings))
    fi = ''.join(f'layout(location={i}) in {TYPES[t]} beer_{n};\n' for i,(t,n,_) in enumerate(varyings))
    # 'in' is a valid MSL parameter name, but a GLSL keyword.
    fragparam = 'beer_stage_input'
    fb = re.sub(r'\b'+re.escape(frag[1])+r'\b', fragparam, fb)
    vertex = prefix+vi+'layout(push_constant) uniform BeerConstants { float beer_angle; };\n'
    vertex += f'{vt} {vn}(uint {attr[1]}, float {attr[2]}) {{\n{body_glsl(vb)}\n}}\n'
    vertex += f'void main() {{ {vt} result={vn}(uint(gl_VertexIndex),beer_angle); gl_Position=result.{positions[0][1]}; gl_Position.y=-gl_Position.y; '
    vertex += ''.join(f'beer_{n}=result.{n}; ' for _,n,_ in varyings)+'}\n'
    fragment = prefix+fi+'layout(location=0) out vec4 beer_fragment_output;\n'
    fragment += f'vec4 {fn}({vt} {fragparam}) {{\n{body_glsl(fb)}\n}}\n'
    fragment += f'void main() {{ {vt} data; data.{positions[0][1]}=gl_FragCoord; '
    fragment += ''.join(f'data.{n}=beer_{n}; ' for _,n,_ in varyings)
    fragment += f'beer_fragment_output={fn}(data); }}\n'
    # Position in fragment stage needs a separate coordinate-system implementation.
    if re.search(r'\b'+fragparam+r'\s*\.\s*'+positions[0][1]+r'\b', fb):
        raise ValueError('Fragment position reads are not supported yet')
    return {vn: ('vert', vertex), fn: ('frag', fragment)}

def compile_file(source, output, glslang, validator):
    text = source.read_text()
    entries = translate(text)
    output.mkdir(parents=True, exist_ok=True)
    manifest = {'source_sha256':hashlib.sha256(text.encode()).hexdigest(), 'entries':{}}
    for name,(stage,glsl) in entries.items():
        path=output/(name+'.'+stage)
        binary=output/(name+'.spv')
        path.write_text(glsl)
        subprocess.run([str(glslang),'-V','--target-env','vulkan1.0','-S',stage,'-o',str(binary),str(path)], check=True)
        subprocess.run([str(validator),'--target-env','vulkan1.0',str(binary)], check=True)
        manifest['entries'][name]={'stage':stage,'spirv':str(binary.resolve()),'sha256':hashlib.sha256(binary.read_bytes()).hexdigest()}
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    return manifest

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path); p.add_argument('output',type=Path)
    p.add_argument('--glslang',default='glslangValidator'); p.add_argument('--validator',default='spirv-val')
    a=p.parse_args()
    try: compile_file(a.source,a.output,a.glslang,a.validator)
    except (ValueError,OSError,subprocess.CalledProcessError) as e:
        p.exit(1,'BEER_SHADER_ERROR: '+str(e)+'\n')
