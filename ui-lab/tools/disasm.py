import sys
from capstone import *
a=int(sys.argv[2],0);n=int(sys.argv[3],0)
with open(sys.argv[1],'rb') as f:f.seek(a);b=f.read(n)
c=Cs(CS_ARCH_ARM64,CS_MODE_LITTLE_ENDIAN)
for i in c.disasm(b,a+0x180000000):print(hex(i.address), i.bytes.hex(),i.mnemonic,i.op_str)
