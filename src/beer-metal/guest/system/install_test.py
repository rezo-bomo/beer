#!/usr/bin/env python3
"""Install a pinned experimental provider into a disposable offline restored disk.

The clean restore must remain separate. Reuses the audited same-size APFS patch
helper (AGPL-3.0-or-later, linux-restore-reference) for preflight, undo and verify.
Never applies its software-rendering patches.
"""
import hashlib,importlib.util,json,os,struct,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def modified_digest(path,diff):
 records=[]
 with diff.open('rb') as f:
  while h:=f.read(12):
   off,n=struct.unpack('<QI',h);records.append((off,f.read(n)))
 digest=hashlib.sha256();at=0
 with path.open('rb') as f:
  for off,data in records:
   while at<off:
    b=f.read(min(1<<20,off-at));assert b;digest.update(b);at+=len(b)
   f.seek(len(data),1);digest.update(data);at+=len(data)
  while b:=f.read(1<<20):digest.update(b)
 return digest.hexdigest()

def main():
 lab=Path(sys.argv[1]).resolve();image=lab/'state/nvme.1.raw';original=ROOT/'ui-lab/full-boot-low-memory/dyld_shared_cache_arm64e';work=lab/'installation'
 assert lab.name=='system-metal-hook' and image.resolve()!=ROOT/'ui-lab/full-boot-low-memory/state/nvme.1.raw'
 patch=load('apfs_patch',ROOT/'src/linux-restore-reference/scripts/linux-apfs/patch-filesystem.py')
 patch.require_offline(image);work.mkdir(exist_ok=False)
 provider=ROOT/'build/beer-system/libBeerSystem.dylib'
 # The ramdisk installer uses the guest APFS driver to allocate the new file.
 log=(lab/'installer-console.log').read_text(errors='replace')
 assert 'BEER_INSTALL PASS' in log, 'guest installation did not finish successfully'
 extracted=work/'provider.verified.dylib'
 ep=[str(ROOT/'bin/extent-probe'),'-img',str(image),'-base','24576','-vol','role:system']
 patch.run(*ep,'-extract','/usr/lib/libBeerSystem.dylib='+str(extracted))
 assert patch.digest(extracted)==patch.digest(provider), 'provider bytes differ from build'
 files=[]
 for suffix in ['diff','undo']:(work/('cache.'+suffix)).write_bytes((lab/'hook'/('cache.'+suffix)).read_bytes())
 print('Computing exact cache hashes...',flush=True)
 files.append({'name':'cache','path':patch.DSC,'size':original.stat().st_size,'before_sha256':patch.digest(original),'after_sha256':modified_digest(original,work/'cache.diff'),'records':2})
 manifest={'image':str(image),'base':24576,'volume':'role:system','status':'prepared','software_rendering_patches':False,'files':files}
 patch.atomic_save_manifest(work,manifest)
 print('Applying factory hook with full-file verification...',flush=True)
 ep=[str(ROOT/'bin/extent-probe'),'-img',str(image),'-base','24576','-vol','role:system'];patch.apply_patches(ep,work,manifest)
 prep=load('ramdisk_prep',ROOT/'src/beer-metal/guest/prepare_ramdisk.py')
 tcpath=ROOT/'firmware/Firmware/038-44337-083.dmg.trustcache';container,_=prep.decode(tcpath.read_bytes());cache=bytes(container[3]);assert struct.unpack_from('<I',cache)[0]==1
 count=struct.unpack_from('<I',cache,20)[0];assert len(cache)==24+22*count
 macho=load('macho_support',Path(__file__).with_name('macho_support.py'));hashes=macho.cdhashes(provider)
 entries=[cache[24+i*22:46+i*22] for i in range(count)];entries.extend(h+b'\x02\x00' for h in hashes.values());entries=sorted(set(entries),key=lambda x:x[:20])
 blob=struct.pack('<I',1)+hashlib.sha256(b'Beer system provider test').digest()[:16]+struct.pack('<I',len(entries))+b''.join(entries)
 trust=lab/'beer-system.trustcache';trust.write_bytes(prep.im4p(blob,str(container[1]),'Beer experimental system provider'))
 manifest['provider_cdhashes']={arch:h.hex()for arch,h in hashes.items()};manifest['trustcache']=str(trust);patch.atomic_save_manifest(work,manifest)
 print('Verified installation and separate augmented trust cache.',flush=True)
if __name__=='__main__':main()
