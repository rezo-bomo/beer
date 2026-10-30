#!/usr/bin/env python3
"""Generate a guarded ARM64 cache hook; this does not modify a disk.

Addresses are pinned to the user's iOS 14 18A5351d cache. Refuse other caches.
The hook loads the real Beer subset and returns nil if loading fails.
"""
import hashlib,json,os,struct,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
CAVE=0x16ff83c0
ENTRY=0x170505d0
BASE=0x180000000

def main():
 original=Path(sys.argv[1]);out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=True)
 with original.open('rb') as f:
  f.seek(88);assert f.read(16).hex()=='11ad39c9e3c93067a3377287744fdcb5','unsupported cache UUID'
  f.seek(ENTRY);entry=f.read(4);assert entry==bytes.fromhex('7f2303d5'),'unexpected entry instruction'
  f.seek(CAVE);assert f.read(0x800)==b'\0'*0x800,'cache header slack is occupied'
 asm='''.text
.globl _beer_hook
_beer_hook:
 pacibsp
 stp x29,x30,[sp,#-64]!
 stp x20,x19,[sp,#16]
 stp x22,x21,[sp,#32]
 mov x29,sp
 adr x0,console_path
 mov x1,#1
 movk x1,#2,lsl #16
 mov x2,#0
 mov x16,#5
 svc #0x80
 b.cs open_failed
 mov x19,x0
 mov x0,x19
 adr x1,message
 mov x2,#46
 mov x16,#4
 svc #0x80
 b load_provider
open_failed:
 mov x19,#-1
load_provider:
 adr x0,library_path
 mov x1,#2
 .long 0xfeed0001
 .long 0xfeed0002
 blr x16
 cbz x0,failed
 adr x1,symbol_name
 .long 0xfeed0003
 .long 0xfeed0004
 blr x16
 cbz x0,failed
 // dlsym signs code pointers when the calling process enables arm64e PAC.
 blraaz x0
 mov x20,x0
 b finish
failed:
 mov x20,#0
 .long 0xfeed0005
 .long 0xfeed0006
 blr x16
 mov x21,x0
 mov x0,x19
 adr x1,failure
 mov x2,#50
 mov x16,#4
 svc #0x80
 mov x0,x19
 adr x1,pid_message
 mov x2,#(pid_message_end-pid_message)
 mov x16,#4
 svc #0x80
 mov x16,#20
 svc #0x80
 mov w9,w0
 add x1,sp,#48
 mov w10,#28
 mov x13,#0
 adr x11,hex_digits
pid_hex_loop:
 lsrv w12,w9,w10
 and w12,w12,#15
 ldrb w12,[x11,x12]
 strb w12,[x1,x13]
 add x13,x13,#1
 subs w10,w10,#4
 b.ge pid_hex_loop
 mov w12,#10
 strb w12,[x1,#8]
 mov x0,x19
 mov x2,#9
 mov x16,#4
 svc #0x80
 cbz x21,finish
 mov x0,x19
 adr x1,error_message
 mov x2,#(error_message_end-error_message)
 mov x16,#4
 svc #0x80
 mov x2,#0
error_length:
 ldrb w8,[x21,x2]
 cbz w8,error_write
 add x2,x2,#1
 cmp x2,#1024
 b.lo error_length
error_write:
 mov x0,x19
 mov x1,x21
 mov x16,#4
 svc #0x80
 mov x0,x19
 adr x1,newline
 mov x2,#1
 mov x16,#4
 svc #0x80
finish:
 mov x0,x19
 mov x16,#6
 svc #0x80
 mov x0,x20
 ldp x20,x19,[sp,#16]
 ldp x22,x21,[sp,#32]
 ldp x29,x30,[sp],#64
 retab
console_path: .asciz "/dev/console"
library_path: .asciz "/usr/lib/libBeerSystem.dylib"
symbol_name: .asciz "BeerCreateSystemDefaultDevice"
message: .ascii "BEER_SYSTEM_HOOK MTLCreateSystemDefaultDevice\\n"
message_end:
failure: .ascii "BEER_SYSTEM_HOOK provider load failed; device=nil\\n"
failure_end:
pid_message: .ascii "BEER_SYSTEM_HOOK caller_pid_hex="
pid_message_end:
error_message: .ascii "BEER_SYSTEM_HOOK dlerror="
error_message_end:
hex_digits: .ascii "0123456789abcdef"
newline: .ascii "\\n"
'''
 asm=asm.replace('#(pid_message_end-pid_message)','#'+str(len('BEER_SYSTEM_HOOK caller_pid_hex=')))
 asm=asm.replace('#(error_message_end-error_message)','#'+str(len('BEER_SYSTEM_HOOK dlerror=')))
 (out/'hook.S').write_text(asm)
 tools=ROOT/'toolchain/root';env=dict(os.environ);env['LD_LIBRARY_PATH']=str(tools/'usr/lib/x86_64-linux-gnu')
 subprocess.run([str(tools/'usr/lib/llvm-18/bin/clang'),'-target','arm64e-apple-ios14.0','-c',str(out/'hook.S'),'-o',str(out/'hook.o')],env=env,check=True)
 obj=(out/'hook.o').read_bytes();n=struct.unpack_from('<I',obj,16)[0];pos=32;code=None
 for _ in range(n):
  cmd,size=struct.unpack_from('<II',obj,pos)
  if cmd==0x19:
   ns=struct.unpack_from('<I',obj,pos+64)[0]
   for j in range(ns):
    at=pos+72+j*80;name=obj[at:at+16].split(b'\0')[0]
    if name==b'__text':
     length,off=struct.unpack_from('<QI',obj,at+40);reloc=struct.unpack_from('<I',obj,at+60)[0];assert reloc==0, 'unresolved assembly relocations';code=bytearray(obj[off:off+length])
  pos+=size
 assert code is not None and len(code)<=0x800
 for marker,target in [(0xfeed0001,0x180284300),(0xfeed0003,0x1802844e0),(0xfeed0005,0x1802841a0)]:
  at=code.index(struct.pack('<I',marker));pc=BASE+CAVE+at
  imm=((target&~4095)-(pc&~4095))>>12;assert -(1<<20)<=imm<(1<<20)
  adrp=0x90000010|((imm&3)<<29)|(((imm>>2)&0x7ffff)<<5)
  add=0x91000210|((target&4095)<<10)
  struct.pack_into('<II',code,at,adrp,add)
 branch=struct.pack('<I',0x14000000|(((CAVE-ENTRY)//4)&0x3ffffff))
 edits=sorted([(CAVE,bytes(code)),(ENTRY,branch)])
 with (out/'cache.diff').open('wb') as f,(out/'cache.undo').open('wb') as u,original.open('rb') as src:
  for off,data in edits:
   f.write(struct.pack('<QI',off,len(data))+data);src.seek(off);u.write(struct.pack('<QI',off,len(data))+src.read(len(data)))
 (out/'hook.bin').write_bytes(code)
 (out/'hook-manifest.json').write_text(json.dumps({'entry':hex(BASE+ENTRY),'cave':hex(BASE+CAVE),'hook_bytes':len(code),'hook_sha256':hashlib.sha256(code).hexdigest(),'software_rendering_patches':False,'provider':'experimental Beer source API subset; incomplete for system UI'},indent=2)+'\n')
 print(out/'hook-manifest.json')
if __name__=='__main__':main()
