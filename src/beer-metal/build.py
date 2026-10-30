#!/usr/bin/env python3
"""Build the Beer source-compatible Metal frontend and Vulkan backend locally."""
import os
import hashlib
import json
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
ENGINE=Path(__file__).resolve().parent
TOOLS=ROOT/'toolchain/root'
BUILD=ROOT/'build/beer-metal'

def default_gpu():
    """Use an explicit override or the installed Beer hardware preference."""
    if os.environ.get('BEER_GPU'):
        return os.environ['BEER_GPU']
    metadata=ROOT/'beer.json'
    settings=json.loads(metadata.read_text()) if metadata.is_file() else {}
    return settings.get('rendering',{}).get('gpu','AMD Radeon 530')

def source_fingerprint():
    digest=hashlib.sha256()
    paths=[p for p in ENGINE.rglob('*') if p.suffix in {'.c','.h','.m','.py'}]
    paths.append(ROOT/'metal-triangle/triangle.m')
    for path in sorted(paths):
        digest.update(str(path.relative_to(ROOT)).encode()+b'\0'+path.read_bytes())
    return digest.hexdigest()

def environment():
    env=dict(os.environ)
    env['BEER_GPU']=default_gpu()
    env['LD_LIBRARY_PATH']=f'{TOOLS}/usr/lib:{TOOLS}/usr/lib/x86_64-linux-gnu:'+env.get('LD_LIBRARY_PATH','')
    env['BEER_ENGINE']=str(ENGINE);env['BEER_TOOLCHAIN']=str(TOOLS)
    env['BEER_SHADER_CACHE']=str(ROOT/'cache/shaders')
    env['VK_LAYER_PATH']=str(TOOLS/'usr/share/vulkan/explicit_layer.d')
    (ROOT/'cache/shaders').mkdir(parents=True,exist_ok=True)
    return env

def build(fixture=None,output=None):
    BUILD.mkdir(parents=True,exist_ok=True)
    compiler=TOOLS/'usr/lib/llvm-18/bin/clang'
    flags=['-g','-O2','-Wall','-Wextra','-Werror=implicit-function-declaration',f'-I{ENGINE}/include',f'-I{TOOLS}/usr/include',f'-I{TOOLS}/usr/include/GNUstep',f'-I{TOOLS}/usr/lib/gcc/x86_64-linux-gnu/13/include','-pthread']
    objc=['-fobjc-runtime=gcc','-fconstant-string-class=NSConstantString','-fexceptions','-fobjc-exceptions','-DGNUSTEP','-DGNUSTEP_BASE_LIBRARY=1']
    env=environment()
    def run(args):subprocess.run(list(map(str,args)),check=True,env=env)
    run([compiler,*flags,'-c',ENGINE/'vulkan_backend.c','-o',BUILD/'vulkan_backend.o'])
    run([compiler,*flags,*objc,'-c',ENGINE/'metal_runtime.m','-o',BUILD/'metal_runtime.o'])
    target=Path(output) if output else BUILD/'beer-metal-triangle'
    run([compiler,*flags,*objc,fixture or ROOT/'metal-triangle/triangle.m',BUILD/'metal_runtime.o',BUILD/'vulkan_backend.o',
         '-o',target,f'-L{TOOLS}/usr/lib',f'-L{TOOLS}/usr/lib/x86_64-linux-gnu',f'-L{TOOLS}/usr/lib/gcc/x86_64-linux-gnu/13',
         '-lgnustep-base','-lobjc','-l:libvulkan.so.1','-lSDL2','-lm'])
    print('BUILT',target)
    if not output:
        (BUILD/'source-sha256').write_text(source_fingerprint()+'\n')
    return target

if __name__=='__main__':build()
