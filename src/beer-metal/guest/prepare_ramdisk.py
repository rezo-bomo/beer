#!/usr/bin/env python3
"""Create a separate iOS test ramdisk with Beer guest code and an augmented trust cache.

Original firmware and the restored system disks are not modified.
Run with the existing Beer venv (pyasn1 is required).
"""
import hashlib
import json
import plistlib
import struct
import subprocess
from pathlib import Path
from pyasn1.codec.der.decoder import decode
from pyasn1.codec.der.encoder import encode
from pyasn1.type import univ,char

ROOT=Path(__file__).resolve().parents[3]
BUILD=ROOT/'build/beer-guest'
LAB=ROOT/'guest-lab'

def im4p(payload,kind,description):
    s=univ.Sequence();s.setComponentByPosition(0,char.IA5String('IM4P'))
    s.setComponentByPosition(1,char.IA5String(kind));s.setComponentByPosition(2,char.IA5String(description))
    s.setComponentByPosition(3,univ.OctetString(payload));return encode(s)

def cdhash(path):
    data=path.read_bytes();assert data[:4]==b'\xcf\xfa\xed\xfe'
    commands=struct.unpack_from('<I',data,16)[0];offset=32
    for _ in range(commands):
        command,size=struct.unpack_from('<II',data,offset)
        if command==0x1d:
            start,length=struct.unpack_from('<II',data,offset+8);signature=data[start:start+length]
            assert struct.unpack_from('>I',signature)[0]==0xfade0cc0
            count=struct.unpack_from('>I',signature,8)[0]
            for i in range(count):
                slot,at=struct.unpack_from('>II',signature,12+i*8)
                if slot==0:
                    magic,n=struct.unpack_from('>II',signature,at);assert magic==0xfade0c02
                    cd=signature[at:at+n];kind=cd[37];assert kind==2,kind
                    return hashlib.sha256(cd).digest()[:20]
        offset+=size
    raise RuntimeError('Missing CodeDirectory: '+str(path))

def main():
    LAB.mkdir(exist_ok=True)
    original,_=decode((ROOT/'firmware/038-44135-124.dmg').read_bytes())
    raw=LAB/'restore-metal.hfs';raw.write_bytes(bytes(original[3]))
    daemon={'Label':'dev.beer.metal-guest','ProgramArguments':['/usr/bin/beer-metal-guest'],'RunAtLoad':True,
            'KeepAlive':False,'StandardInPath':'/dev/console','StandardOutPath':'/dev/console','StandardErrorPath':'/dev/console'}
    plist=LAB/'dev.beer.metal-guest.plist';plist.write_bytes(plistlib.dumps(daemon))
    def hfs(*args):subprocess.run([str(ROOT/'bin/hfsplus'),str(raw),*map(str,args)],check=True)
    for local,remote in [(BUILD/'beer-metal-guest','/usr/bin/beer-metal-guest'),(BUILD/'libBeerMetal.dylib','/usr/lib/libBeerMetal.dylib'),(plist,'/System/Library/LaunchDaemons/dev.beer.metal-guest.plist')]:
        hfs('add',local,remote);hfs('chmod','755' if remote.endswith(('guest','.dylib')) else '644',remote)
    ramdisk=LAB/'restore-metal.im4p';ramdisk.write_bytes(im4p(raw.read_bytes(),'rdsk','Beer Metal guest test'))
    original,_=decode((ROOT/'firmware/Firmware/038-44135-124.dmg.trustcache').read_bytes())
    cache=bytes(original[3]);assert struct.unpack_from('<I',cache)[0]==1
    count=struct.unpack_from('<I',cache,20)[0];assert len(cache)==24+count*22
    entries=[cache[24+i*22:24+(i+1)*22] for i in range(count)]
    hashes={name:cdhash(BUILD/name).hex() for name in ['beer-metal-guest','libBeerMetal.dylib']}
    entries.extend(bytes.fromhex(h)+b'\x02\x00' for h in hashes.values());entries=sorted(set(entries),key=lambda e:e[:20])
    cache=struct.pack('<I',1)+hashlib.sha256(b'Beer guest Metal trust cache').digest()[:16]+struct.pack('<I',len(entries))+b''.join(entries)
    trust=LAB/'restore-metal.trustcache';trust.write_bytes(im4p(cache,'rtsc','Beer guest test trust cache'))
    report={'original_firmware_unchanged':True,'guest_build':json.loads((BUILD/'manifest.json').read_text()),'cdhashes':hashes,
            'ramdisk':{'path':str(ramdisk),'sha256':hashlib.sha256(ramdisk.read_bytes()).hexdigest()},
            'trustcache':{'path':str(trust),'sha256':hashlib.sha256(trust.read_bytes()).hexdigest(),'entries':len(entries)}}
    (LAB/'manifest.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
