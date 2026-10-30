#!/usr/bin/env python3
"""Run the existing ramdisk installer on the disposable Beer image only."""
from pathlib import Path
import fcntl,importlib.util,json,socket,subprocess,sys,time
root=Path('/home/rezo_bomo/beer');lab=root/'ui-lab/system-metal-hook'
lock=(lab/'system-test.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
for name in ['system-metal-qmp.sock','system-installer-qmp.sock']:
    with socket.socket(socket.AF_UNIX) as s:
        try:s.connect(str(root/'run'/name))
        except (FileNotFoundError,ConnectionRefusedError):pass
        else:raise RuntimeError('Live VM owns '+name)
args=json.loads((lab/'installer-process.json').read_text())['args']
for i,arg in enumerate(args):
    if arg=='-drive':assert args[i+1].startswith('file='+str(lab/'state')+'/')
assert '-snapshot' not in args
out=lab/'installer-attempts'/time.strftime('%Y%m%d-%H%M%S');out.mkdir(parents=True,exist_ok=False)
args[args.index('-serial')+1]='file:'+str(out/'console.log')
args[args.index('-display')+1]='none'
spec=importlib.util.spec_from_file_location('guest_runner',root/'src/beer-metal/guest/run_guest.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
with (out/'qemu.log').open('w') as log:
    vm=subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT)
    (out/'process.json').write_text(json.dumps({'pid':vm.pid,'args':args},indent=2))
    print('INSTALLER_STARTED',out,vm.pid,flush=True)
    success=False
    try:
        deadline=time.monotonic()+180
        while time.monotonic()<deadline and vm.poll() is None:
            text=(out/'console.log').read_text(errors='replace') if (out/'console.log').exists() else ''
            if 'BEER_INSTALL PASS' in text:success=True;break
            if 'BEER_INSTALL INSTALL_FAILED' in text or 'panic(cpu' in text:break
            time.sleep(1)
    finally:
        module.quit_qemu(root/'run/system-installer-qmp.sock');vm.wait(timeout=20)
    assert success,'Installer did not verify payload; inspect '+str(out)
subprocess.run([sys.executable,str(root/'src/beer-metal/guest/system/verify_runtime.py')],check=True)
print('INSTALLER_VERIFIED',out,flush=True)
