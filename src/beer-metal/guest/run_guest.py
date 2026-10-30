#!/usr/bin/env python3
"""Repeat the iOS 14 guest Metal-to-Vulkan round trip on isolated snapshot disks."""
import argparse
import json
import os
import runpy
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
GUEST=Path(__file__).resolve().parent
sys.path.insert(0,str(GUEST.parent))
from build import default_gpu

def quit_qemu(path):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(5);s.connect(str(path))
        with s.makefile('rwb') as stream:
            stream.readline()
            for name in ['qmp_capabilities','quit']:
                stream.write((json.dumps({'execute':name})+'\n').encode());stream.flush()
                while True:
                    reply=stream.readline()
                    if not reply:return
                    if 'return' in json.loads(reply):break

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path)
    p.add_argument('--headless',action='store_true');p.add_argument('--gpu',default=default_gpu())
    p.add_argument('--memory',choices=['2G','3G','4G'],default='4G');p.add_argument('--cpus',choices=['2','4'],default='4');a=p.parse_args()
    name=datetime.now().strftime('%Y%m%d-%H%M%S')
    output=a.output.expanduser().resolve() if a.output else ROOT/'run/ios-metal-proof'/name
    output.mkdir(parents=True,exist_ok=False)
    required=[ROOT/'bin/hfsplus',ROOT/'build/inferno/qemu-system-aarch64',ROOT/'backups/pre-full-restore-2026-10-29']
    if not all(p.exists() for p in required):raise RuntimeError('Guest test prerequisites missing; see the Beer guide')
    subprocess.run([sys.executable,str(GUEST/'build_guest.py')],check=True)
    subprocess.run([str(ROOT/'venv/bin/python3'),str(GUEST/'prepare_ramdisk.py')],check=True)
    state=output/'snapshot-base';shutil.copytree(ROOT/'backups/pre-full-restore-2026-10-29',state)
    loader=runpy.run_path(str(ROOT/'bin/beer'));argv,_=loader['command'](persistent=False,headless=True,boot=False)
    argv=[v.replace(str(ROOT/'state'),str(state)).replace(str(ROOT/'firmware/Firmware/038-44135-124.dmg.trustcache'),str(ROOT/'guest-lab/restore-metal.trustcache')).replace(str(ROOT/'firmware/038-44135-124.dmg'),str(ROOT/'guest-lab/restore-metal.im4p')) for v in argv]
    i=argv.index('-m');argv[i+1]=a.memory;i=argv.index('-smp');argv[i+1]=a.cpus
    uart=ROOT/'run/metal-guest-uart.sock';qmp=ROOT/'run/ios-metal-test-qmp.sock'
    for path in [uart,qmp]:
        if path.exists():
            with socket.socket(socket.AF_UNIX) as probe:
                probe.settimeout(1)
                try:probe.connect(str(path))
                except (ConnectionRefusedError,FileNotFoundError):pass
                else:raise RuntimeError('Another test owns '+str(path))
    i=argv.index('-serial');argv[i:i+2]=['-chardev','socket,id=beer_uart,path='+str(uart)+',server=on,wait=off','-serial','chardev:beer_uart']
    argv+=['-qmp','unix:'+str(qmp)+',server=on,wait=off']
    with (output/'qemu.log').open('w') as log:
        process=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
        (output/'qemu-process.json').write_text(json.dumps({'pid':process.pid,'args':argv},indent=2)+'\n')
        try:
            command=[sys.executable,str(GUEST/'host_bridge.py'),'--socket',str(uart),'--output',str(output),'--timeout','180','--gpu',a.gpu]
            if not a.headless:command.append('--window')
            with (output/'host-vulkan.log').open('w') as hostlog:
                result=subprocess.run(command,stdout=hostlog,stderr=subprocess.STDOUT,timeout=210)
            if result.returncode:raise RuntimeError('Guest rendering test failed; inspect '+str(output/'host-vulkan.log'))
            report=json.loads((output/'ios-metal-vulkan-proof.json').read_text())
            if not report.get('guest_completion_acknowledged'):raise RuntimeError('Guest did not acknowledge GPU completion')
            shutil.copy2(output/'ios-metal-vulkan-proof.json',ROOT/'logs/ios-metal-vulkan-proof.json')
            (output/'ios-metal-vulkan-proof.pending.json').unlink(missing_ok=True)
            print('PASS: 3 iOS 14 guest Metal submissions rendered by',report['gpu']+'. Captures:',output)
        finally:
            if process.poll() is None:
                try:quit_qemu(qmp)
                except OSError:process.terminate()
                try:process.wait(timeout=10)
                except subprocess.TimeoutExpired:process.kill();process.wait()
            # All guest writes used QEMU snapshots; the copied base files were never restored or patched.
            shutil.rmtree(state)

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:
        print('BEER GUEST TEST ERROR:',e,file=sys.stderr);raise SystemExit(1)
