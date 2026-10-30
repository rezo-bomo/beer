#!/usr/bin/env python3
"""Exercise real Metal commands and shaders against Vulkan, including failure paths."""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime,timezone
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from build import ROOT,BUILD,build,environment,source_fingerprint,default_gpu

def verify(gpu=None):
    gpu=gpu or default_gpu()
    directory=ROOT/'run/verification';directory.mkdir(parents=True,exist_ok=True)
    env=environment();env['BEER_GPU']=gpu;env['BEER_VK_VALIDATION']='1'
    for key in ['BEER_WINDOW','BEER_TRIANGLE_LIVE','BEER_FRAMES','BEER_ALLOW_SOFTWARE']:env.pop(key,None)
    fixture=(ROOT/'metal-triangle/triangle.m').read_text()
    build()
    results=[]
    def case(name,binary,extra=None,expected=0):
        out=directory/name;out.mkdir(exist_ok=True)
        e=dict(env);e.update(extra or {})
        process=subprocess.run([str(binary),str(out)],env=e,capture_output=True,text=True,timeout=40)
        log=process.stdout+process.stderr;(out/'log.txt').write_text(log)
        if process.returncode!=expected:raise RuntimeError(f'{name}: expected {expected}, got {process.returncode}\n{log}')
        if expected==0 and ('BEER_METAL_TRIANGLE_PASS' not in log or 'BEER_VULKAN_VALIDATION:' in log):
            raise RuntimeError(name+': missing success or validation warnings/errors\n'+log)
        hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.glob('frame-*.ppm'))}
        results.append({'test':name,'passed':True,'exit':process.returncode,'frames':hashes,'log':str(out/'log.txt')})
        print('PASS',name,flush=True)
        return log,hashes
    baseline,hashes=case('metal-rotations',BUILD/'beer-metal-triangle')
    if len(set(hashes.values()))!=3:raise RuntimeError('Rotated frame images are identical')
    case('continuous-180-frames',BUILD/'beer-metal-triangle',{'BEER_TRIANGLE_LIVE':'1','BEER_FRAMES':'180'})
    binding='[encoder setVertexBytes:&angle length:sizeof(angle) atIndex:0];'
    for method in ['bytes','length']:
        allocation=('[device newBufferWithBytes:initial length:sizeof(initial) options:MTLResourceStorageModeShared]'
                    if method=='bytes' else '[device newBufferWithLength:sizeof(initial) options:MTLResourceStorageModeShared]')
        replacement='''float initial[2] = {999.0f, angle+1.0f};
            id<MTLBuffer> buffer = ALLOCATION;
            memcpy(buffer.contents,initial,sizeof(initial));
            [encoder setVertexBuffer:buffer offset:sizeof(float) atIndex:0];
            // Shared buffer edits after encoding must be observed at command submission.
            memcpy((char *)buffer.contents+sizeof(float),&angle,sizeof(angle));
            [buffer release];'''.replace('ALLOCATION',allocation)
        variant=directory/('buffer-'+method+'.m')
        variant.write_text('#include <string.h>\n'+fixture.replace(binding,replacement))
        binary=build(variant,BUILD/('verify-buffer-'+method))
        _,buffer_hashes=case('shared-buffer-'+method,binary)
        if buffer_hashes!=hashes:raise RuntimeError('Shared vertex buffer differs from setVertexBytes')
    for name,command in [('viewport','[encoder setViewport:(MTLViewport){128,128,256,256,0,1}];'),
                         ('scissor','[encoder setScissorRect:(MTLScissorRect){200,200,112,112}];')]:
        variant=directory/(name+'.m');variant.write_text(fixture.replace(binding,binding+'\n'+command))
        binary=build(variant,BUILD/('verify-'+name))
        _,raster_hashes=case(name,binary)
        if raster_hashes['frame-0.ppm']==hashes['frame-0.ppm']:raise RuntimeError(name+' did not affect GPU output')
        pixels=(directory/name/'frame-0.ppm').read_bytes().split(b'\n',3)[3]
        background=pixels[:3]
        bounds=(128,128,384,384) if name=='viewport' else (200,200,312,312)
        for y in range(512):
            for x in range(512):
                if not (bounds[0]<=x<bounds[2] and bounds[1]<=y<bounds[3]):
                    if pixels[(y*512+x)*3:(y*512+x)*3+3]!=background:raise RuntimeError(name+' leaked pixels outside bounds')
    variant=directory/'bad-scissor.m'
    variant.write_text(fixture.replace(binding,binding+'\n[encoder setScissorRect:(MTLScissorRect){500,500,100,100}];'))
    binary=build(variant,BUILD/'verify-bad-scissor')
    log,_=case('reject-out-of-bounds-scissor',binary,expected=1)
    if 'Scissor rectangle exceeds' not in log:raise RuntimeError('Scissor failed for wrong reason')
    variant=directory/'magenta.m'
    variant.write_text(fixture.replace('return in.color;', 'return float4(1,0,1,1);')
        .replace('center[0]-74','center[0]-255').replace('center[1]-74','center[1]-0').replace('center[2]-106','center[2]-255'))
    binary=build(variant,BUILD/'verify-magenta')
    _,changed=case('changed-msl-color',binary)
    if hashes['frame-0.ppm']==changed['frame-0.ppm']:raise RuntimeError('Changing MSL did not change GPU pixels')
    variant=directory/'unsupported.m';variant.write_text(fixture.replace('[[buffer(0)]]','[[buffer(1)]]'))
    binary=build(variant,BUILD/'verify-unsupported')
    log,_=case('reject-unsupported-shader',binary,expected=1)
    if 'BEER_SHADER_ERROR' not in log:raise RuntimeError('Unsupported shader failed for the wrong reason')
    variant=directory/'bad-draw.m';variant.write_text(fixture.replace('vertexCount:3','vertexCount:6'))
    binary=build(variant,BUILD/'verify-bad-draw')
    log,_=case('reject-unsupported-draw',binary,expected=1)
    if 'three-vertex triangle' not in log:raise RuntimeError('Unsupported draw failed for the wrong reason')
    case('reject-missing-gpu',BUILD/'beer-metal-triangle',{'BEER_GPU':'BEER_NONEXISTENT_GPU'},expected=77)
    case('reject-software-device',BUILD/'beer-metal-triangle',{'BEER_GPU':'llvmpipe'},expected=77)
    report={'timestamp':datetime.now(timezone.utc).isoformat(),'scope':'native Linux Metal source API subset -> translated MSL -> SPIR-V -> Vulkan -> hardware GPU',
            'gpu':gpu,'vulkan_validation':True,'ios_guest_rendering_verified':False,'qemu_graphics_bridge_implemented':False,
            'fixture_sha256':hashlib.sha256(fixture.encode()).hexdigest(),'source_fingerprint':source_fingerprint(),'tests':results,'baseline_log':baseline}
    (ROOT/'logs/metal-verification.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ALL',len(results),'TESTS PASSED')
    return report

if __name__=='__main__':verify()
