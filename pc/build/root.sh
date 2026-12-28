#!/bin/bash
# Runs inside the pinned Arch builder with no network. /fs is a disposable build directory.
set -euo pipefail
test -e /.dockerenv && test -f /db/core.db && test -d /fs
mkdir -p /fs/var/lib/pacman/sync /fs/var/cache/pacman/pkg /fs/etc/pacman.d /fs/dev /fs/proc /fs/run /fs/sys /fs/tmp
cp /db/*.db /fs/var/lib/pacman/sync/
# Kernel and initramfs for live boots come from the verified parent release.
# On the mounted target the installer makes new generic and host initramfs.
mkdir -p /fs/etc/pacman.d/hooks
for h in 90-mkinitcpio-install.hook 60-mkinitcpio-remove.hook 05-snap-pac-pre.hook zz-snap-pac-post.hook;do ln -sfn /dev/null /fs/etc/pacman.d/hooks/$h;done
sed -e 's@^Server = .*@Server = file:///cache@' /plan/pacman.conf >/tmp/local.conf
mkdir -p /tmp/offline
stub=/fs/usr/share/libalpm/hooks/05-snap-pac-pre.hook
if test -f "$stub"; then
    mv "$stub" /tmp/pre.hook
    trap 'mv /tmp/pre.hook "$stub"' EXIT
fi
pacman -r /fs --config /tmp/local.conf --gpgdir /etc/pacman.d/gnupg --cachedir /tmp/offline --dbpath /fs/var/lib/pacman -S --needed --noconfirm --noprogressbar $(cat /plan/wanted)
for h in 90-mkinitcpio-install.hook 60-mkinitcpio-remove.hook 05-snap-pac-pre.hook zz-snap-pac-post.hook;do unlink /fs/etc/pacman.d/hooks/$h;done
pacman -r /fs -Qq | wc -l
test -e /fs/usr/lib/modules/7.3.11-arch1-2/vmlinuz
test -x /fs/usr/bin/sway
test -x /fs/usr/bin/wayvnc
ls /fs/usr/bin/{parec,pactl,pacat,sway,pkexec,wpctl}

