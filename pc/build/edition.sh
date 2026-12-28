#!/bin/bash
set -euo pipefail
test -e /.dockerenv && mountpoint -q /fs
case "$1" in
desktop|server) echo "$1" >/fs/etc/tropoklad/edition ;;
*) exit 2 ;;
esac
cp /fs/etc/tropoklad/login.toml /fs/etc/greetd/config.toml
cp /fs/etc/tropoklad/greetd.pam /fs/etc/pam.d/greetd
mkdir -p /fs/var/lib/systemd/linger
if [[ $1 == desktop ]];then
    rm -f /fs/etc/tropoklad/headless /fs/var/lib/systemd/linger/tropo
    systemctl --root=/fs --global disable tropoklad-server.service
    systemctl --root=/fs enable greetd.service
    cat >>/fs/etc/greetd/config.toml <<'EOF'
[initial_session]
command = "/usr/bin/tropo-session"
user = "tropo"
EOF
    sed -i '/^account[[:space:]]/c account    required    pam_permit.so' /fs/etc/pam.d/greetd
else
    touch /fs/etc/tropoklad/headless /fs/var/lib/systemd/linger/tropo
    systemctl --root=/fs disable greetd.service
    systemctl --root=/fs --global enable tropoklad-server.service
fi

