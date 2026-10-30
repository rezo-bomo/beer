#!/usr/bin/env python3
"""Diagnostic system UART bridge with hardware Vulkan for supported source packets.

A captured frame is not automatically a UI frame. The caller and rendering scope
remain recorded separately. Missing GPU or unsupported commands produce ERROR.
"""
import argparse,base64,ctypes as C,hashlib,json,math,os,re,socket,struct,sys,time,zlib
from pathlib import Path
from PIL import Image
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE.parent));import host_bridge as b
from compiled_pipeline import CompiledPipelines

def main():
 if os.environ.get('BEER_BRIDGE_REEXEC')!='1':
  env=b.environment();env['BEER_BRIDGE_REEXEC']='1';os.execve(sys.executable,[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]],env)
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--socket',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--duration',type=int,default=240);p.add_argument('--gpu',default=b.default_gpu());a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
 api=b.backend(a.gpu);err=C.create_string_buffer(2048);vk=api.beer_vk_create(err,len(err))
 report={'scope':'experimental system Metal factory interception; source and independent compiled-AIR subsets','requested_gpu':a.gpu,'gpu':api.beer_vk_name(vk).decode() if vk else None,'gpu_error':None if vk else err.value.decode(),'software_fallback':False,'ios_ui_rendered':False,'frames':[],'compiled_pipelines':[],'errors':[],'transport_retries':0}
 compiled=CompiledPipelines(a.output)
 print('SYSTEM_BRIDGE_GPU',report['gpu'] or report['gpu_error'],flush=True)
 def save():
  report['air_compiler_stats']=dict(compiled.compiler.stats)
  (a.output/'bridge-report.json').write_text(json.dumps(report,indent=2)+'\n')
 save();raw=(a.output/'boot-console.log').open('wb',buffering=0)
 try:
  with socket.socket(socket.AF_UNIX) as s:
   deadline=time.monotonic()+a.duration
   while True:
    try:s.connect(str(a.socket));break
    except (FileNotFoundError,ConnectionRefusedError):
     if time.monotonic()>deadline:raise
     time.sleep(.2)
   pid,uid,gid=struct.unpack('3i',s.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12));cmd=Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0',b' ').decode();assert 'qemu-system-aarch64' in cmd
   report['qemu_peer']={'pid':pid,'uid':uid,'cmdline':cmd};save();s.settimeout(1);pending=b'';pipeline=None;broker_uid=None;broker_token=None
   def reply(packet,status,detail):
    message=f"BEER_REPLY:{packet['id']}:{status}:{detail}\n"
    if broker_token is not None:message=f'BEER_BROKER_REPLY:{broker_token}:'+message
    s.sendall(message.encode())
   while time.monotonic()<deadline:
    try:data=s.recv(65536)
    except socket.timeout:continue
    if not data:break
    raw.write(data);pending+=data
    if len(pending)>1<<20:pending=b'';report['errors'].append('oversized UART line discarded');save()
    while b'\n' in pending:
     line,pending=pending.split(b'\n',1)
     peer=re.search(rb'BEER_BROKER CLIENT uid=(\d+) token=(\d+)',line)
     if peer:broker_uid=int(peer[1]);broker_token=int(peer[2]);print('SYSTEM_BROKER_CLIENT_UID',broker_uid,flush=True)
     if b'BEER_SYSTEM' in line or b'BEER_GUEST_METAL_CALL' in line:print(line.decode(errors='replace'),flush=True)
     at=line.find(b'BEER_SUBMIT:')
     if at<0:continue
     packet=None
     try:
      _,length,crc,payload=line[at:].rstrip(b'\r').split(b':',3)
      if len(payload)!=int(length) or zlib.crc32(payload)!=int(crc,16):
       if broker_token is None:raise ValueError('bad CRC or length')
       report['transport_retries']+=1;save();s.sendall(f'BEER_BROKER_RETRY:{broker_token}\n'.encode());print('SYSTEM_TRANSPORT_RETRY CRC_OR_LENGTH',flush=True);continue
      packet=json.loads(payload);assert packet['protocol'] in (1,2)
      if packet['protocol']==2 and packet['op']=='compile':
       if not vk:raise RuntimeError('HARDWARE_VULKAN_GPU_UNAVAILABLE')
       vs,fs,record=compiled.prepare(packet)
       if not api.beer_vk_pipeline(vk,os.fsencode(vs),os.fsencode(fs),err,len(err)):raise RuntimeError(err.value.decode())
       pipeline=('compiled',record['key']);report['compiled_pipelines'].append({**record,'broker_uid':broker_uid,'broker_token':broker_token,'pipeline_prepared':True})
       reply(packet,'OK','pipeline-prepared');print('SYSTEM_COMPILED_PIPELINE_PREPARED',record['key'],flush=True);save();continue
      compiler_workers_before=compiled.compiler.stats['compilations']
      width,height=packet['width'],packet['height']
      assert type(width) is int and type(height) is int and 0<width<=4096 and 0<height<=4096 and packet['first']==0 and packet['count']==3
      assert math.isfinite(packet['angle']) and len(packet['clear'])==4 and all(math.isfinite(x) for x in packet['clear'])
      if not vk:raise RuntimeError('HARDWARE_VULKAN_GPU_UNAVAILABLE')
      folder=a.output/f"submission-{len(report['frames'])}";folder.mkdir(exist_ok=True);(folder/'command.json').write_bytes(payload)
      compiled_air=packet['protocol']==2
      if compiled_air:
       assert packet['op']=='draw'
       vs,fs,record=compiled.get(packet);sha=record['library_sha256'];key=('compiled',record['key'])
       if pipeline!=key:
        if not api.beer_vk_pipeline(vk,os.fsencode(vs),os.fsencode(fs),err,len(err)):raise RuntimeError(err.value.decode())
        pipeline=key
      else:
       source=base64.b64decode(packet['source_b64'],validate=True);assert len(source)<=8192
       sha=hashlib.sha256(source).hexdigest();(folder/'source.metal').write_bytes(source);key=(sha,packet['vertex'],packet['fragment'])
       if pipeline!=key:
        m=b.compile_file(folder/'source.metal',folder,b.TOOLS/'usr/bin/glslangValidator',b.TOOLS/'usr/bin/spirv-val');vs=m['entries'][packet['vertex']]['spirv'];fs=m['entries'][packet['fragment']]['spirv']
        if not api.beer_vk_pipeline(vk,vs.encode(),fs.encode(),err,len(err)):raise RuntimeError(err.value.decode())
        pipeline=key
      pixels=C.POINTER(C.c_uint8)();clear=(C.c_float*4)(*packet['clear'])
      if not api.beer_vk_draw(vk,width,height,clear,packet['angle'],0,3,None,C.byref(pixels),err,len(err)):raise RuntimeError(err.value.decode())
      rgba=C.string_at(pixels,width*height*4);h=hashlib.sha256(rgba).hexdigest();png=folder/'gpu-readback.png';Image.frombytes('RGBA',(width,height),rgba).save(png)
      assert compiled.compiler.stats['compilations']==compiler_workers_before
      report['frames'].append({'packet_id':packet['id'],'source_sha256':sha,'compiled_air':compiled_air,'guest_pid':packet.get('guest_pid'),'guest_process':packet.get('guest_process'),'compiler_workers_during_draw':0,'rgba_sha256':h,'png':str(png),'broker_uid':broker_uid,'broker_token':broker_token,'ui_proven':False})
      reply(packet,'OK',h);print('SYSTEM_GPU_SUBMISSION_COMPLETE',len(report['frames']),flush=True);save()
     except (ValueError,KeyError,AssertionError,RuntimeError,TypeError) as e:
      report['errors'].append(str(e) or type(e).__name__);save();print('SYSTEM_SUBMISSION_REJECTED',str(e),flush=True)
      if isinstance(packet,dict) and isinstance(packet.get('id'),int):reply(packet,'ERROR','unsupported-or-unavailable')
 finally:
  raw.close();save()
  if vk:api.beer_vk_destroy(vk)
if __name__=='__main__':main()
