#!/usr/bin/env bash
set -euo pipefail
export PKG_CONFIG_PATH=/usr/local/lib/pkgconfig
export LD_LIBRARY_PATH=/usr/local/lib
while pgrep -x apt-get >/dev/null || pgrep -x dpkg >/dev/null; do sleep 2; done
chown -R root:root /root/beer-src
cd /root/beer-src
for project in libimobiledevice-glue libirecovery usbmuxd idevicerestore; do
    cd "/root/beer-src/$project"
    ./autogen.sh --prefix=/usr/local
    make -j2
    make install
    ldconfig
done
/usr/local/bin/idevicerestore --version
systemctl stop usbmuxd || true
pkill usbmuxd || true
nohup /usr/local/sbin/usbmuxd -f -v > /root/beer-usbmuxd.log 2>&1 < /dev/null &
