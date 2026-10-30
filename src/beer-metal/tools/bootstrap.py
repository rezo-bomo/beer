#!/usr/bin/env python3
"""Stage Ubuntu build dependencies in Beer without sudo or changing system packages."""
import hashlib
import json
import os
import subprocess
from pathlib import Path

PREFIX=Path(os.environ.get('BEER_PREFIX',Path(__file__).resolve().parents[3])).resolve()
PACKAGES=['libvulkan-dev','glslang-tools','spirv-tools','vulkan-tools','clang-18','libclang-common-18-dev',
          'libclang-cpp18','libclang1-18','libobjc-13-dev','libobjc4','libgnustep-base-dev',
          'libgnustep-base1.29','gnustep-common','gnustep-base-common','libgc1','vulkan-validationlayers','lld-18','libllvm18']
def main():
    debs=PREFIX/'toolchain/debs';root=PREFIX/'toolchain/root'
    debs.mkdir(parents=True,exist_ok=True);root.mkdir(parents=True,exist_ok=True)
    subprocess.run(['apt-get','download',*PACKAGES],cwd=debs,check=True)
    manifest=[]
    for file in sorted(debs.glob('*.deb')):
        subprocess.run(['dpkg-deb','-x',str(file),str(root)],check=True)
        manifest.append({'file':file.name,'sha256':hashlib.sha256(file.read_bytes()).hexdigest()})
    (PREFIX/'toolchain/packages.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print('Local toolchain staged at',root)
if __name__=='__main__':main()
