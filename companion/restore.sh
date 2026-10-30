#!/usr/bin/env bash
set -euo pipefail
until lsusb | grep -q '05ac:12a8'; do sleep 2; done
cd /root
exec /usr/local/bin/idevicerestore --erase --restore-mode --no-input --plain-progress \
    -i 0x1122334455667788 --variant 'Research Developer Erase Install (IPSW)' \
    /mnt/beer/downloads/iPhone11,8,iPhone12,1_14.0_18A5351d_Restore.ipsw \
    -T /mnt/beer/payload/root_ticket.der -C /root/restore-cache
