#!/usr/bin/env python3
"""Boot only the disposable installed system, capture diagnostics and framebuffer.

This is an experiment runner. It never labels a framebuffer as translated UI.
"""
import argparse,fcntl,json,socket,subprocess,sys,time,shutil
from datetime import datetime
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[3]
sys.path.insert(0,str(HERE.parent));from run_guest import quit_qemu
from build import default_gpu

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--duration',type=int,default=240);p.add_argument('--headless',action='store_true');p.add_argument('--memory',default='2G',choices=['2G','3G','4G']);p.add_argument('--cpus',default='2',choices=['2','4']);p.add_argument('--file-backed-ram',action='store_true');p.add_argument('--gpu',default=default_gpu());a=p.parse_args()
 lab=ROOT/'ui-lab/system-metal-hook';manifest=json.loads((lab/'installation/manifest.json').read_text());assert manifest['status']=='verified';assert manifest['software_rendering_patches'] is False
 lock=(lab/'system-test.lock').open('a')
 try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:raise RuntimeError('Another system Metal test is already running')
 compatibility_path=lab/'baseband-loader-compatibility/manifest.json';compatibility=None
 if compatibility_path.exists():
  compatibility=json.loads(compatibility_path.read_text());assert compatibility['status']=='verified';assert compatibility['software_rendering_patches'] is False
 authenticated_path=lab/'ptrauth-hook-compatibility/manifest.json'
 if authenticated_path.exists():
  authenticated=json.loads(authenticated_path.read_text());assert authenticated['status']=='verified';assert authenticated['software_rendering_patches'] is False
 for name in ['system-metal-qmp.sock','system-installer-qmp.sock']:
  qmp_path=ROOT/'run'/name
  if qmp_path.exists():
   with socket.socket(socket.AF_UNIX) as probe:
    probe.settimeout(1)
    try:probe.connect(str(qmp_path))
    except (FileNotFoundError,ConnectionRefusedError):pass
    else:raise RuntimeError('A live system test or installer VM already owns '+str(qmp_path))
 subprocess.run([sys.executable,str(HERE/'verify_runtime.py')],check=True)
 out=lab/'attempts'/datetime.now().strftime('%Y%m%d-%H%M%S');out.mkdir(parents=True,exist_ok=False)
 for src,name in [(lab/'runtime-installation.json','installed-runtime-before-boot.json'),(ROOT/'build/beer-air/compiler.json','air-compiler-before-boot.json')]:
  if src.exists():shutil.copy2(src,out/name)
 original=ROOT/'ui-lab/full-boot-low-memory';argv=json.loads((original/'normal-boot-command.json').read_text());argv=[v.replace(str(original/'state'),str(lab/'state')).replace(str(ROOT/'firmware/Firmware/038-44337-083.dmg.trustcache'),str(lab/'beer-system.trustcache')) for v in argv]
 # Preserve crash diagnostics on this disposable copy. The clean restore is separate.
 argv=[v for v in argv if v!='-snapshot'];uart=ROOT/'run/system-metal-uart.sock';qmp=ROOT/'run/system-metal-qmp.sock'
 i=argv.index('-m');argv[i+1]=a.memory;i=argv.index('-smp');argv[i+1]=a.cpus
 ramfile=out/'guest-ram.bin'
 if a.file_backed_ram:
  i=argv.index('-M');argv[i+1]+=',memory-backend=beer_system_ram'
  argv+=['-object',f'memory-backend-file,id=beer_system_ram,size={a.memory},mem-path={ramfile},share=on,prealloc=off']
 i=argv.index('-serial');argv[i:i+2]=['-chardev',f'socket,id=beer_system_uart,path={uart},server=on,wait=off','-serial','chardev:beer_system_uart']
 i=argv.index('-qmp');argv[i+1]=f'unix:{qmp},server=on,wait=off';i=argv.index('-name');argv[i+1]='iOS 14 | experimental Beer system Metal hook'
 if a.headless:i=argv.index('-display');argv[i+1]='none'
 report={'output':str(out),'requested_gpu':a.gpu,'software_rendering_patches':False,'lockscreen_verified':False,'ui_frame_translated':False,'state_disposable':True,'memory':a.memory,'cpus':a.cpus,'file_backed_ram':a.file_backed_ram,'duration_requested_seconds':a.duration,'non_rendering_patches':compatibility.get('non_rendering_patches',[]) if compatibility else []}
 with (out/'qemu.log').open('w') as qlog,(out/'host-bridge.log').open('w') as blog:
  vm=subprocess.Popen(argv,stdout=qlog,stderr=subprocess.STDOUT)
  (out/'qemu-process.json').write_text(json.dumps({'pid':vm.pid,'args':argv},indent=2))
  command=[sys.executable,str(HERE/'system_bridge.py'),'--socket',str(uart),'--output',str(out),'--duration',str(a.duration),'--gpu',a.gpu]
  bridge=subprocess.Popen(command,stdout=blog,stderr=subprocess.STDOUT)
  print('SYSTEM_TEST',out,'QEMU_PID',vm.pid,flush=True)
  try:
   started=time.monotonic();deadline=started+a.duration
   while time.monotonic()<deadline and vm.poll() is None and bridge.poll() is None:
    if (out/'stop-requested').exists():report['operator_stop_requested']=True;break
    time.sleep(1)
   if vm.poll() is None:
    subprocess.run([sys.executable,str(ROOT/'src/inferno/scripts/linux-restore/qmp.py'),str(qmp),'screenshot','--output',str(out/'framebuffer.ppm')],check=True)
    from PIL import Image
    img=Image.open(out/'framebuffer.ppm');img.save(out/'framebuffer.png');report['framebuffer_extrema']=img.getextrema();report['framebuffer_black']=all(hi==0 for lo,hi in img.getextrema())
  finally:
   if vm.poll() is None:
    try:quit_qemu(qmp)
    except OSError:vm.terminate()
    try:vm.wait(timeout=10)
    except subprocess.TimeoutExpired:vm.kill();vm.wait()
   try:bridge.wait(timeout=10)
   except subprocess.TimeoutExpired:bridge.terminate();bridge.wait(timeout=10)
   raw=out/'boot-console.log';text=raw.read_text(errors='replace') if raw.exists() else ''
   report['metal_factory_called']='BEER_SYSTEM_HOOK MTLCreateSystemDefaultDevice' in text
   report['provider_loaded']='BEER_SYSTEM_PROVIDER pid=' in text
   report['provider_callers']=[line for line in text.splitlines() if 'BEER_SYSTEM_PROVIDER pid=' in line]
   report['unsupported_calls']=[line for line in text.splitlines() if 'BEER_SYSTEM_UNSUPPORTED' in line]
   report['hook_loader_errors']=[line for line in text.splitlines() if 'BEER_SYSTEM_HOOK dlerror=' in line]
   # Mobile/UI services cannot reliably write the UART. Read their own committed
   # logs only after the VM has exited, and preserve the snapshot's limitations.
   diagnostics=out/'guest-diagnostics'
   try:
    subprocess.run([sys.executable,str(HERE/'capture_diagnostics.py'),'--output',str(diagnostics)],check=True,stdout=subprocess.DEVNULL)
    snapshot=json.loads((diagnostics/'inspection.json').read_text())
    report['diagnostics_scope']=snapshot['scope']
    report['compiled_library_requests']=sorted({path for record in snapshot['files']for path in record['compiled_libraries_refused']})
    for record in snapshot['files']:
     report['provider_callers']+=record['providers'];report['unsupported_calls']+=record['unsupported']
    report['provider_callers']=sorted(set(report['provider_callers']));report['unsupported_calls']=sorted(set(report['unsupported_calls']))
    report['provider_loaded']=bool(report['provider_callers']);report['metal_factory_called']|=report['provider_loaded']
   except (OSError,ValueError,subprocess.SubprocessError) as error:report['diagnostics_capture_error']=str(error)
   report['render_probe_completed']='BEER_SYSTEM_RENDER_PROBE PASS; NOT_SYSTEM_UI' in text
   probe_logs={'console':text}
   mobile=diagnostics/'beer-mobile-probe.stdout.log'
   if mobile.exists():probe_logs['mobile_stdout_committed']=mobile.read_text(errors='replace')
   report['queue_probe_results']={name:{'render_completed':'BEER_SYSTEM_RENDER_PROBE PASS; NOT_SYSTEM_UI' in log,
    'submission_queue_passed':'BEER_SYSTEM_SUBMISSION_QUEUE PASS' in log,'completion_queue_passed':'BEER_SYSTEM_COMPLETION_QUEUE PASS' in log,
    'error_callback_passed':'BEER_SYSTEM_COMPLETION_ERROR PASS' in log,'disabled_depth_passed':'BEER_SYSTEM_DEPTH_STATE PASS' in log}for name,log in probe_logs.items()}
   report['render_probe_completed']=any(result['render_completed']for result in report['queue_probe_results'].values())
   bridge_report=out/'bridge-report.json'
   if bridge_report.is_file():
    graphics=json.loads(bridge_report.read_text())
    report['render_gpu']=graphics.get('gpu')
    report['gpu_frames']=len(graphics.get('frames',[]))
    report['broker_client_uids']=sorted({f['broker_uid'] for f in graphics.get('frames',[]) if f.get('broker_uid') is not None})
   panics=[line for line in text.splitlines() if 'panic(cpu ' in line]
   report['guest_panic']=bool(panics)
   report['panic_reason']=panics[0] if panics else None
   report['early_userspace_observed']='Early boot complete.' in text
   report['qemu_exit']=vm.returncode;report['bridge_exit']=bridge.returncode;report['duration_observed_seconds']=time.monotonic()-started
   if a.file_backed_ram:ramfile.unlink(missing_ok=True)
   (out/'status.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2),flush=True)
if __name__=='__main__':main()
