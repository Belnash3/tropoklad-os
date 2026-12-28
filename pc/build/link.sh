#!/bin/bash
set -euo pipefail
test -e /.dockerenv && mountpoint -q /fs
src=/project/remote
install -m755 "$src/tropo-web" /fs/usr/bin/
install -m644 "$src"/{server.py,auth.py} /fs/usr/lib/tropoklad/
install -m644 "$src/tropo-web.pam" /fs/etc/pam.d/tropo-web
install -m644 "$src"/system/* /fs/usr/lib/systemd/system/
cp -aT /files/web /fs/usr/share/tropoklad/web
cp -aT "$src/web" /fs/usr/share/tropoklad/web
systemctl --root=/fs enable tropo-web.service

