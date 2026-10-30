#!/usr/bin/env python3
"""Run a command in the isolated Beer restore companion; SSH listens on loopback only."""
import subprocess
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
args=['ssh','-i',str(ROOT/'id_ed25519'),'-p','2294','-o','BatchMode=yes','-o','UserKnownHostsFile='+str(ROOT/'known_hosts'),'-o','ConnectTimeout=8','root@127.0.0.1']
if __name__=='__main__':
    raise SystemExit(subprocess.run(args+sys.argv[1:]).returncode)
