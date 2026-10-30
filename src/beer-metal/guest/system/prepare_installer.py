#!/usr/bin/env python3
"""Build a signed file installer and a separate research restore ramdisk."""
import importlib.util,json,os,plistlib,struct,subprocess,hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[3]
def load(name,p):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
prep=load('prep',HERE.parent/'prepare_ramdisk.py');build=load('build_guest',HERE.parent/'build_guest.py')
macho=load('macho_support',HERE/'macho_support.py')
def trust(original,dest,binaries):
 tc,_=prep.decode(original.read_bytes());cache=bytes(tc[3]);assert struct.unpack_from('<I',cache)[0]==1
 count=struct.unpack_from('<I',cache,20)[0];assert len(cache)==24+22*count
 entries=[cache[24+i*22:46+i*22] for i in range(count)];hashes={str(p)+'#'+arch:h.hex() for p in binaries for arch,h in macho.cdhashes(p).items()}
 entries.extend(bytes.fromhex(h)+b'\x02\x00' for h in hashes.values());entries=sorted(set(entries),key=lambda x:x[:20])
 blob=struct.pack('<I',1)+hashlib.sha256(b'Beer system provider research test'+dest.name.encode()).digest()[:16]+struct.pack('<I',len(entries))+b''.join(entries)
 dest.write_bytes(prep.im4p(blob,str(tc[1]),'Beer provider test trust cache'));return hashes

def main():
 lab=ROOT/'ui-lab/system-metal-hook';out=ROOT/'build/beer-system';provider=out/'libBeerSystem.dylib';data=provider.read_bytes()
 owned=load('owned_library',HERE/'make_owned_library.py').package(out/'owned-rotating.metallib')
 half=load('owned_half_library',HERE/'make_owned_library.py').package(out/'owned-half.metallib','half.ll')
 sdk=out/'installer-sdk';symbols=['_opendir','_readdir','_closedir','_open','_close','_mkdir','_fsync','_unmount','_chmod','_read','_write','_snprintf','_posix_spawn','_waitpid','___error','_sleep','_sync','_socket','_connect','_bind','_listen','_accept','_getpeereid','_poll','_setsockopt','_unlink','_chown','_strlen','_memset','_memcpy','_memcmp','_malloc','_free','_strcmp','_strtoul','_clock_gettime','dyld_stub_binder']
 build.tbd(sdk/'usr/lib/libSystem.tbd','/usr/lib/libSystem.B.dylib',symbols)
 tools=ROOT/'toolchain/root';env=dict(os.environ);env['LD_LIBRARY_PATH']=str(tools/'usr/lib/x86_64-linux-gnu')
 compiler=tools/'usr/lib/llvm-18/bin/clang';linker=tools/'usr/lib/llvm-18/bin/ld64.lld';resource=subprocess.check_output([str(compiler),'-print-resource-dir'],env=env,text=True).strip()
 def run(args):subprocess.run(list(map(str,args))+(['-fblocks'] if '-c' in args else []),env=env,check=True)
 exe=out/'beer-system-installer'
 # A root broker owns the UART; mobile render callers use one Unix-socket RPC per submit.
 broker=out/'beer-metal-broker'
 run([compiler,'-target','arm64-apple-ios14.0','-nostdinc','-isystem',resource+'/include','-O1','-Wall','-Wextra','-Werror','-fno-stack-protector','-c',HERE/'metal_broker.c','-o',out/'broker.o'])
 run([linker,'-arch','arm64','-platform_version','ios','14.0','14.0','-syslibroot',sdk,'-L'+str(sdk/'usr/lib'),'-lSystem','-adhoc_codesign','-o',broker,out/'broker.o'])
 # A separate probe imports Apple's actual Metal.framework export.
 metal=sdk/'System/Library/Frameworks/Metal.framework/Metal.tbd'
 build.tbd(metal,'/System/Library/Frameworks/Metal.framework/Metal',['_MTLCreateSystemDefaultDevice'],['MTLCompileOptions','MTLRenderPipelineDescriptor','MTLTextureDescriptor','MTLRenderPassDescriptor','MTLDepthStencilDescriptor','MTLFunctionConstantValues'])
 run([compiler,'-target','arm64-apple-ios14.0','-nostdinc','-isystem',resource+'/include','-I'+str(HERE.parent/'include'),'-I'+str(HERE.parents[1]/'include'),'-I'+str(ROOT/'build/beer-guest'),'-O1','-fno-objc-arc','-fno-stack-protector','-c',HERE/'system_probe.m','-o',out/'probe.o'])
 build.tbd(sdk/'usr/lib/libproc.tbd','/usr/lib/libproc.dylib',['_proc_listallpids','_proc_name'])
 probe=out/'beer-system-probe'
 run([linker,'-arch','arm64','-platform_version','ios','14.0','14.0','-syslibroot',build.GUEST/'sdk','-L'+str(build.GUEST/'sdk/usr/lib'),'-F'+str(sdk/'System/Library/Frameworks'),'-F'+str(build.GUEST/'sdk/System/Library/Frameworks'),'-lSystem','-lobjc','-framework','CoreFoundation','-framework','Metal',sdk/'usr/lib/libproc.tbd','-undefined','dynamic_lookup','-adhoc_codesign','-o',probe,out/'probe.o'])
 daemon=plistlib.dumps({'Label':'dev.beer.system-probe','ProgramArguments':['/usr/bin/beer-system-probe'],'RunAtLoad':True,'KeepAlive':False,'StandardInPath':'/dev/console','StandardOutPath':'/dev/console','StandardErrorPath':'/dev/console'})
 cache=plistlib.loads((lab/'launchd.original.plist').read_bytes())
 cache['LaunchDaemons']['/System/Library/LaunchDaemons/dev.beer.system-probe.plist']=plistlib.loads(daemon)
 broker_daemon={'Label':'dev.beer.metal-broker','ProgramArguments':['/usr/libexec/beer-metal-broker'],'RunAtLoad':True,'KeepAlive':True,'StandardOutPath':'/dev/console','StandardErrorPath':'/dev/console'}
 cache['LaunchDaemons']['/System/Library/LaunchDaemons/dev.beer.metal-broker.plist']=broker_daemon
 mobile_daemon=dict(plistlib.loads(daemon));mobile_daemon.update(Label='dev.beer.mobile-probe',UserName='mobile',StandardInPath='/dev/null',StandardOutPath='/private/var/tmp/beer-mobile-probe.stdout.log',StandardErrorPath='/private/var/tmp/beer-mobile-probe.stderr.log')
 cache['LaunchDaemons']['/System/Library/LaunchDaemons/dev.beer.mobile-probe.plist']=mobile_daemon
 for name in ['com.apple.backboardd','com.apple.SpringBoard']:
  service=cache['LaunchDaemons']['/System/Library/LaunchDaemons/'+name+'.plist']
  service['StandardOutPath']='/private/var/tmp/beer-'+name+'.stdout.log';service['StandardErrorPath']='/private/var/tmp/beer-'+name+'.stderr.log'
 launchd_cache=plistlib.dumps(cache,fmt=plistlib.FMT_BINARY,sort_keys=False)
 # The installer embeds exact signed files and the probe LaunchDaemon.
 arrays=[]
 for name,payload in [('provider_bytes',data),('probe_bytes',probe.read_bytes()),('broker_bytes',broker.read_bytes()),('owned_air_bytes',owned.read_bytes()),('owned_half_bytes',half.read_bytes()),('daemon_bytes',daemon),('launchd_cache_bytes',launchd_cache)]:
  arrays.append('static const unsigned char '+name+'[]={'+','.join(hex(x) for x in payload)+'};\n')
 (out/'provider_bytes.h').write_text(''.join(arrays))
 # Rebuild after generating all embedded files.
 run([compiler,'-target','arm64-apple-ios14.0','-nostdinc','-isystem',resource+'/include','-I'+str(out),'-O1','-Wall','-Wextra','-fno-stack-protector','-c',HERE/'installer.c','-o',out/'installer.o'])
 run([linker,'-arch','arm64','-platform_version','ios','14.0','14.0','-syslibroot',sdk,'-L'+str(sdk/'usr/lib'),'-lSystem','-adhoc_codesign','-o',exe,out/'installer.o'])
 run([ROOT/'bin/ldid','-Hsha256','-P','-S'+str(HERE/'installer-entitlements.plist'),exe])
 raw=lab/'installer.hfs';raw.write_bytes((ROOT/'guest-lab/restore-original.hfs').read_bytes())
 plist=lab/'installer.plist';plist.write_bytes(plistlib.dumps({'Label':'dev.beer.system-installer','ProgramArguments':['/usr/bin/beer-system-installer'],'RunAtLoad':True,'KeepAlive':False,'StandardInPath':'/dev/console','StandardOutPath':'/dev/console','StandardErrorPath':'/dev/console'}))
 for local,remote,mode in [(exe,'/usr/bin/beer-system-installer','755'),(plist,'/System/Library/LaunchDaemons/dev.beer.system-installer.plist','644')]:
  run([ROOT/'bin/hfsplus',raw,'add',local,remote]);run([ROOT/'bin/hfsplus',raw,'chmod',mode,remote])
 (lab/'installer.im4p').write_bytes(prep.im4p(raw.read_bytes(),'rdsk','Beer system provider installer'))
 h=trust(ROOT/'firmware/Firmware/038-44135-124.dmg.trustcache',lab/'installer.trustcache',[exe]);h.update(trust(ROOT/'firmware/Firmware/038-44337-083.dmg.trustcache',lab/'beer-system.trustcache',[provider,probe,broker]))
 (lab/'installer-manifest.json').write_text(json.dumps({'hashes':h,'provider_sha256':hashlib.sha256(data).hexdigest(),'runtime_sha256s':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in [provider,probe,broker]},'assets':{'/usr/share/beer-rotating.metallib':hashlib.sha256(owned.read_bytes()).hexdigest(),'/usr/share/beer-half.metallib':hashlib.sha256(half.read_bytes()).hexdigest()},'system_trustcache_sha256':hashlib.sha256((lab/'beer-system.trustcache').read_bytes()).hexdigest(),'target_path':'/usr/lib/libBeerSystem.dylib','software_rendering_patches':False},indent=2)+'\n')
 print('Installer ramdisk and separate trust caches ready.')
if __name__=='__main__':main()
