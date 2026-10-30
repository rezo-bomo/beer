#!/usr/bin/env python3
"""Render commands received from the iOS guest's Beer frontend over QEMU UART.

The guest reports completion only after this process submits to Vulkan, waits
for the GPU, verifies readback pixels and sends an acknowledgement.
"""
import argparse
import base64
import ctypes as C
import hashlib
import json
import math
import os
import re
import socket
import struct
import subprocess
import sys
import time
import zlib
from datetime import datetime,timezone
from pathlib import Path
from PIL import Image

ENGINE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ENGINE))
from build import ROOT,TOOLS,environment,source_fingerprint,default_gpu
sys.path.insert(0,str(ENGINE/'tools'))
from msl_to_spirv import compile_file

def backend(gpu=None):
    output=ROOT/'build/beer-metal/libbeer-vulkan.so'
    env=environment()
    compiler=TOOLS/'usr/lib/llvm-18/bin/clang'
    subprocess.run([str(compiler),'-shared','-fPIC','-O2','-g','-I'+str(TOOLS/'usr/include'),
                    str(ENGINE/'vulkan_backend.c'),'-l:libvulkan.so.1','-lSDL2','-o',str(output)],env=env,check=True)
    # Vulkan's layer loader reads these at instance creation; libvulkan is the host's loader.
    os.environ.update(BEER_GPU=gpu or default_gpu(),BEER_VK_VALIDATION='1',VK_LAYER_PATH=env['VK_LAYER_PATH'])
    os.environ.pop('BEER_ALLOW_SOFTWARE',None);os.environ.pop('BEER_WINDOW',None)
    api=C.CDLL(str(output));api.beer_vk_create.argtypes=[C.c_char_p,C.c_size_t];api.beer_vk_create.restype=C.c_void_p
    api.beer_vk_name.argtypes=[C.c_void_p];api.beer_vk_name.restype=C.c_char_p
    api.beer_vk_pipeline.argtypes=[C.c_void_p,C.c_char_p,C.c_char_p,C.c_char_p,C.c_size_t];api.beer_vk_pipeline.restype=C.c_int
    api.beer_vk_draw.argtypes=[C.c_void_p,C.c_uint32,C.c_uint32,C.POINTER(C.c_float),C.c_float,C.c_uint32,C.c_uint32,C.c_void_p,C.POINTER(C.POINTER(C.c_uint8)),C.c_char_p,C.c_size_t];api.beer_vk_draw.restype=C.c_int
    api.beer_vk_destroy.argtypes=[C.c_void_p]
    return api

def main():
    if os.environ.get('BEER_BRIDGE_REEXEC')!='1':
        env=environment();env['BEER_BRIDGE_REEXEC']='1'
        os.execve(sys.executable,[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]],env)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--socket',type=Path,default=ROOT/'run/metal-guest-uart.sock')
    p.add_argument('--output',type=Path,required=True);p.add_argument('--timeout',type=int,default=180)
    p.add_argument('--window',action='store_true',help='Show the pixels rendered from guest commands')
    p.add_argument('--gpu',default=default_gpu(),help='Vulkan hardware device name substring')
    args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    guest=json.loads((ROOT/'guest-lab/manifest.json').read_text());api=backend(args.gpu);error=C.create_string_buffer(2048)
    vk=api.beer_vk_create(error,len(error))
    if not vk:raise RuntimeError(error.value.decode())
    if args.window:os.environ['BEER_WINDOW']='1'
    gpu=api.beer_vk_name(vk).decode();print('HOST_GPU',gpu,flush=True)
    report={'started':datetime.now(timezone.utc).isoformat(),'gpu':gpu,'guest_build':guest,'frames':[],
            'engine_source_fingerprint':source_fingerprint(),
            'scope':'iOS 14 guest Beer source API frontend -> QEMU UART -> MSL source -> SPIR-V -> Vulkan -> hardware GPU',
            'requested_gpu':args.gpu,
            'apple_metal_framework_used':False,'ios_ui_rendered':False,'guest_completion_acknowledged':False}
    rawlog=open(args.output/'ios-guest-uart.log','wb',buffering=0)
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            deadline=time.monotonic()+args.timeout
            while True:
                try:connection.connect(str(args.socket));break
                except (FileNotFoundError,ConnectionRefusedError):
                    if time.monotonic()>deadline:raise
                    time.sleep(0.2)
            pid,uid,gid=struct.unpack('3i',connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            report['qemu_peer']={'pid':pid,'uid':uid,'gid':gid,'cmdline':Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0',b' ').decode()}
            assert 'qemu-system-aarch64' in report['qemu_peer']['cmdline']
            connection.settimeout(5);pending=b'';started=False;pipeline_sha=None
            while time.monotonic()<deadline:
                try:data=connection.recv(65536)
                except socket.timeout:continue
                if not data:raise RuntimeError('QEMU serial connection closed')
                rawlog.write(data);pending+=data
                while b'\n' in pending:
                    line,pending=pending.split(b'\n',1)
                    if b'BEER_GUEST_' in line or b'BEER_GUEST_METAL_CALL' in line:print(line.decode(errors='replace'),flush=True)
                    if b'BEER_GUEST_STARTED' in line and b'Darwin=20.' in line:
                        started=True;report['darwin_marker']=line.decode(errors='replace')
                    if b'BEER_GUEST_METAL_PASS:' in line:
                        if len(report['frames'])==3:
                            report['guest_completion_acknowledged']=True
                            report['completed']=datetime.now(timezone.utc).isoformat()
                            (args.output/'ios-metal-vulkan-proof.json').write_text(json.dumps(report,indent=2)+'\n')
                            print('IOS_GUEST_METAL_VULKAN_PASS',flush=True);return
                    at=line.find(b'BEER_SUBMIT:')
                    if at<0:continue
                    if not started:raise RuntimeError('Frame arrived without iOS 14 Darwin execution marker')
                    parts=line[at:].rstrip(b'\r').split(b':',3)
                    if len(parts)!=4:continue
                    _,length,checksum,payload=parts
                    if len(payload)!=int(length) or zlib.crc32(payload)!=int(checksum,16):
                        print('REJECT_CORRUPTED_GUEST_PACKET',flush=True);continue
                    packet=json.loads(payload);frame=packet['id']
                    assert frame==len(report['frames'])+1 and frame<=3
                    assert packet['protocol']==1 and packet['width']==512 and packet['height']==512 and packet['first']==0 and packet['count']==3
                    assert math.isfinite(packet['angle']) and len(packet['clear'])==4 and all(math.isfinite(x) for x in packet['clear'])
                    source=base64.b64decode(packet['source_b64'],validate=True);sha=hashlib.sha256(source).hexdigest()
                    assert sha==guest['guest_build']['shader_sha256']
                    folder=args.output/f'guest-frame-{frame-1}';folder.mkdir(exist_ok=True)
                    (folder/'command.json').write_bytes(payload);(folder/'source.metal').write_bytes(source)
                    if pipeline_sha!=sha:
                        manifest=compile_file(folder/'source.metal',folder,TOOLS/'usr/bin/glslangValidator',TOOLS/'usr/bin/spirv-val')
                        vertex=manifest['entries'][packet['vertex']]['spirv'];fragment=manifest['entries'][packet['fragment']]['spirv']
                        if not api.beer_vk_pipeline(vk,vertex.encode(),fragment.encode(),error,len(error)):raise RuntimeError(error.value.decode())
                        pipeline_sha=sha
                    pixels=C.POINTER(C.c_uint8)();clear=(C.c_float*4)(*packet['clear'])
                    if not api.beer_vk_draw(vk,512,512,clear,C.c_float(packet['angle']),0,3,None,C.byref(pixels),error,len(error)):raise RuntimeError(error.value.decode())
                    rgba=C.string_at(pixels,512*512*4);image=Image.frombytes('RGBA',(512,512),rgba)
                    center=image.getpixel((256,256));corner=image.getpixel((0,0))
                    assert all(abs(a-b)<=5 for a,b in zip(center,(74,74,106,255))),center
                    assert all(abs(a-b)<=2 for a,b in zip(corner,(6,8,10,255))),corner
                    png=args.output/f'ios-metal-vulkan-frame-{frame-1}.png';image.save(png)
                    pixel_hash=hashlib.sha256(rgba).hexdigest()
                    assert all(f['rgba_sha256']!=pixel_hash for f in report['frames'])
                    report['frames'].append({'id':frame,'angle':packet['angle'],'source_sha256':sha,'rgba_sha256':pixel_hash,
                        'png':str(png),'center':center,'corner':corner,'command':str(folder/'command.json')})
                    connection.sendall(f'BEER_REPLY:{frame}:OK:{pixel_hash}\n'.encode())
                    print('GPU_FRAME_VERIFIED_AND_ACKNOWLEDGED',frame,pixel_hash,flush=True)
                    (args.output/'ios-metal-vulkan-proof.pending.json').write_text(json.dumps(report,indent=2)+'\n')
            raise TimeoutError('No completed iOS guest Metal round trip before deadline')
    finally:rawlog.close();api.beer_vk_destroy(vk)

if __name__=='__main__':main()
