#!/usr/bin/env python3
"""Cross-compile a small iOS Metal frontend and test using self-written API stubs.

The real Apple Objective-C/CoreFoundation/libSystem implementations come from
the user's iOS ramdisk. The rendering implementation comes from Beer.
"""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

GUEST=Path(__file__).resolve().parent
ENGINE=GUEST.parent
ROOT=ENGINE.parents[1]
BUILD=ROOT/'build/beer-guest'
TOOLS=ROOT/'toolchain/root'

def tbd(path,install,symbols,classes=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    text='--- !tapi-tbd-v3\narchs: [ arm64 ]\nplatform: ios\ninstall-name: '+install+'\nexports:\n  - archs: [ arm64 ]\n    symbols: [ '+', '.join(symbols)+' ]\n'
    if classes:text+='    objc-classes: [ '+', '.join(classes)+' ]\n'
    path.write_text(text+'...\n')

def main():
    BUILD.mkdir(parents=True,exist_ok=True)
    sdk=GUEST/'sdk'
    tbd(sdk/'usr/lib/libSystem.tbd','/usr/lib/libSystem.B.dylib',['_write','_read','_open','_close','_sleep','_usleep','_malloc','_free','_memcpy','_memset','_strlen','_strcmp','_strstr','_snprintf','_printf','_puts','_exit','_getpid','_sysctlbyname','_tcgetattr','_tcsetattr','_cfmakeraw','_sigaction','dyld_stub_binder'])
    tbd(sdk/'usr/lib/libobjc.tbd','/usr/lib/libobjc.A.dylib',['_objc_msgSend','_objc_msgSendSuper2','_objc_getProperty','_objc_setProperty_atomic','_objc_setProperty_nonatomic','__objc_empty_cache'],['NSObject'])
    tbd(sdk/'System/Library/Frameworks/CoreFoundation.framework/CoreFoundation.tbd','/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation',['_CFStringCreateWithCString','_CFStringGetCString','_CFRelease'])
    source=(ROOT/'metal-triangle/triangle.m').read_text()
    block=source[source.index('static NSString *const shader'):source.index('int main(')]
    literals=re.findall(r'@?"((?:\\.|[^"\\])*)"',block)
    shader=''.join(json.loads('"'+part+'"') for part in literals)
    (BUILD/'shader_source.h').write_text('static const char *beer_shader_source='+json.dumps(shader)+';\n')
    compiler=TOOLS/'usr/lib/llvm-18/bin/clang'
    linker=TOOLS/'usr/lib/llvm-18/bin/ld64.lld'
    env=dict(os.environ);env['LD_LIBRARY_PATH']=str(TOOLS/'usr/lib/x86_64-linux-gnu')+':'+str(TOOLS/'usr/lib')
    resource=subprocess.check_output([str(compiler),'-print-resource-dir'],env=env,text=True).strip()
    compileflags=['-target','arm64-apple-ios14.0','-nostdinc','-isystem',resource+'/include','-I'+str(GUEST/'include'),'-I'+str(ENGINE/'include'),'-I'+str(BUILD),'-Wall','-Wextra','-O1','-fno-objc-arc','-fno-stack-protector']
    def run(args):subprocess.run(list(map(str,args)),env=env,check=True)
    for name in ['guest_metal','triangle_guest']:
        run([compiler,*compileflags,'-c',GUEST/(name+'.m'),'-o',BUILD/(name+'.o')])
    linkflags=['-arch','arm64','-platform_version','ios','14.0','14.0','-syslibroot',str(sdk),'-L'+str(sdk/'usr/lib'),'-F'+str(sdk/'System/Library/Frameworks'),'-lSystem','-lobjc','-framework','CoreFoundation','-undefined','dynamic_lookup','-adhoc_codesign']
    run([linker,*linkflags,'-dylib','-install_name','/usr/lib/libBeerMetal.dylib','-o',BUILD/'libBeerMetal.dylib',BUILD/'guest_metal.o'])
    run([linker,*linkflags,'-L'+str(BUILD),'-lBeerMetal','-o',BUILD/'beer-metal-guest',BUILD/'triangle_guest.o'])
    manifest={'shader_sha256':hashlib.sha256(shader.encode()).hexdigest(),'target':'arm64-apple-ios14.0',
              'implementation':'Beer source-compatible Metal guest frontend; Apple ObjC/CoreFoundation runtime; not Apple Metal.framework',
              'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [BUILD/'beer-metal-guest',BUILD/'libBeerMetal.dylib']}}
    (BUILD/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps(manifest,indent=2))
if __name__=='__main__':main()
