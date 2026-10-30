#!/usr/bin/env python3
"""Build the experimental system provider, without installing it into a disk."""
import argparse,hashlib,importlib.util,json,os,shutil,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('guest_build',HERE.parent/'build_guest.py');g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--universal',action='store_true',help='Build real ARM64 and ARM64e slices with Clang 21 and cctools');args=parser.parse_args()
 g.main()
 out=g.ROOT/'build/beer-system';out.mkdir(parents=True,exist_ok=True)
 sdk=g.GUEST/'sdk';compiler=g.TOOLS/'usr/lib/llvm-18/bin/clang';linker=g.TOOLS/'usr/lib/llvm-18/bin/ld64.lld'
 env=dict(os.environ);env['LD_LIBRARY_PATH']=str(g.TOOLS/'usr/lib/x86_64-linux-gnu')+':'+str(g.TOOLS/'usr/lib')
 resource=subprocess.check_output([str(compiler),'-print-resource-dir'],env=env,text=True).strip()
 def run(args):subprocess.run(list(map(str,args))+(['-fblocks'] if '-c' in args else []),env=env,check=True)
 run([compiler,'-target','arm64-apple-ios14.0','-nostdinc','-isystem',resource+'/include','-I'+str(g.GUEST/'include'),'-I'+str(g.ENGINE/'include'),'-Wall','-Wextra','-O1','-fno-objc-arc','-fno-stack-protector','-c',HERE/'system_provider.m','-o',out/'provider.o'])
 run([linker,'-arch','arm64','-platform_version','ios','14.0','14.0','-syslibroot',sdk,'-L'+str(sdk/'usr/lib'),'-F'+str(sdk/'System/Library/Frameworks'),'-lSystem','-lobjc','-framework','CoreFoundation','-undefined','dynamic_lookup','-adhoc_codesign','-dylib','-install_name','/usr/lib/libBeerSystem.dylib','-o',out/'libBeerSystem.dylib',out/'provider.o'])
 if args.universal:
  spec=importlib.util.spec_from_file_location('macho_support',HERE/'macho_support.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
  cc=g.ROOT/'toolchain/llvm21-root/usr/lib/llvm-21/bin/clang';ct=g.ROOT/'toolchain/cctools';ld=ct/'bin/arm64-apple-darwin20-ld';lipo=ct/'bin/arm64-apple-darwin20-lipo';nm=ct/'bin/arm64-apple-darwin20-nm'
  for tool in [cc,ld,lipo,nm]:
   if not tool.is_file():raise RuntimeError('ARM64e toolchain missing: '+str(tool))
  env['LD_LIBRARY_PATH']=':'.join(map(str,[ct/'lib',g.ROOT/'toolchain/llvm21-root/usr/lib/x86_64-linux-gnu',g.TOOLS/'usr/lib/x86_64-linux-gnu']))
  resource=subprocess.check_output([str(cc),'-print-resource-dir'],env=env,text=True).strip();sdk_e=out/'arm64e-sdk'
  run([cc,'-target','arm64e-apple-ios14.0','-nostdinc','-isystem',resource+'/include','-I'+str(g.GUEST/'include'),'-I'+str(g.ENGINE/'include'),'-Wall','-Wextra','-Werror','-O1','-fno-objc-arc','-fno-stack-protector','-c',HERE/'system_provider.m','-o',out/'provider.arm64e.o'])
  # Empty Mach-O SDK stubs export known API names; only our dylib is installed.
  symbols=subprocess.check_output([str(nm),'-uj',str(out/'provider.arm64e.o')],env=env,text=True).splitlines();groups={'system':['dyld_stub_binder'],'objc':[],'cf':[]}
  for symbol in symbols:
   key='cf' if symbol.startswith(('_CF','_kCF')) else 'objc' if symbol.lstrip('_').startswith(('OBJC','objc','sel_')) else 'system';groups[key].append(symbol)
  for path,install,key in [('usr/lib/libSystem.dylib','/usr/lib/libSystem.B.dylib','system'),('usr/lib/libobjc.dylib','/usr/lib/libobjc.A.dylib','objc'),('System/Library/Frameworks/CoreFoundation.framework/CoreFoundation','/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation','cf')]:m.link_stub(sdk_e/path,install,groups[key])
  run([ld,'-arch','arm64e','-platform_version','ios','14.0','14.0','-syslibroot',sdk_e,'-L'+str(sdk_e/'usr/lib'),'-F'+str(sdk_e/'System/Library/Frameworks'),'-lSystem','-lobjc','-framework','CoreFoundation','-undefined','error','-adhoc_codesign','-dylib','-install_name','/usr/lib/libBeerSystem.dylib','-o',out/'libBeerSystem.arm64e.dylib',out/'provider.arm64e.o'])
  shutil.copyfile(out/'libBeerSystem.dylib',out/'libBeerSystem.arm64.dylib')
  run([lipo,'-create',out/'libBeerSystem.arm64.dylib',out/'libBeerSystem.arm64e.dylib','-output',out/'libBeerSystem.dylib'])
  hashes=m.cdhashes(out/'libBeerSystem.dylib');assert set(hashes)=={'arm64','arm64e'}
  for arch,h in hashes.items():assert m.cdhashes(out/('libBeerSystem.'+arch+'.dylib'))[arch]==h
  (out/'provider-manifest.json').write_text(json.dumps({'architectures':list(hashes),'slice_cdhashes':{k:v.hex()for k,v in hashes.items()},'sha256':hashlib.sha256((out/'libBeerSystem.dylib').read_bytes()).hexdigest(),'arm64e_compiler':str(cc),'arm64e_linker':str(ld),'sdk_stubs_installed':False},indent=2)+'\n')
 print(out/'libBeerSystem.dylib')
if __name__=='__main__':main()
