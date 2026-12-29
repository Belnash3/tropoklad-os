#!/bin/bash
# Finish Arch package hooks omitted by the offline pacman root.
set -euo pipefail
test -e /.dockerenv && mountpoint -q /fs && test -e /fs/usr/bin/sway
chmod 1777 /fs/tmp
touch /fs/dev/null
systemd-sysusers --root=/fs
systemd-hwdb --root=/fs update
journalctl --root=/fs --update-catalog
sed -i -E 's/^#((ru_RU|uk_UA|en_US)\.UTF-8 UTF-8)/\1/' /fs/etc/locale.gen
chroot /fs /usr/bin/locale-gen
echo LANG=ru_RU.UTF-8 >/fs/etc/locale.conf
printf 'KEYMAP=us\nFONT=cyr-sun16\n' >/fs/etc/vconsole.conf
ln -sfn ../usr/share/zoneinfo/UTC /fs/etc/localtime
printf 'Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch\n' >/fs/etc/pacman.d/mirrorlist
sed -i 's/^#Color$/Color/;s/^#ParallelDownloads =.*/ParallelDownloads = 5/' /fs/etc/pacman.conf
sed -i 's/^hosts:.*$/hosts: files mymachines mdns4_minimal [NOTFOUND=return] resolve [!UNAVAIL=return] dns myhostname/' /fs/etc/nsswitch.conf
mkdir -p /fs/etc/{tropoklad,sudoers.d,ssh/sshd_config.d,NetworkManager/conf.d} /fs/etc/mkinitcpio.d
: >/fs/etc/machine-id
: >/fs/etc/resolv.conf
: >/fs/etc/fstab
cat >/fs/etc/mkinitcpio.d/linux.preset <<'EOF'
ALL_kver="/boot/vmlinuz-linux"
PRESETS=('default' 'fallback')
default_image="/boot/initramfs-linux.img"
fallback_image="/boot/initramfs-linux-fallback.img"
fallback_options="-S autodetect"
EOF
cp /fs/usr/lib/modules/*/vmlinuz /fs/boot/vmlinuz-linux
cat >/fs/etc/os-release <<'EOF'
NAME="Тропоклад OS"
PRETTY_NAME="Тропоклад OS 0.5 · Полярная ночь"
VERSION_ID="0.5.1-preview"
ID=tropoklad
ID_LIKE=arch
BUILD_ID=rolling
HOME_URL="https://github.com/tropoklad/tropoklad-os"
ANSI_COLOR="1;32"
LOGO=tropo
EOF
cat >/fs/etc/ssh/sshd_config.d/10-tropoklad.conf <<'EOF'
PermitRootLogin no
PasswordAuthentication yes
KbdInteractiveAuthentication no
PermitEmptyPasswords no
PubkeyAuthentication yes
AllowUsers tropo@127.0.0.1 tropo@::1 tropo@192.168.0.0/16 tropo@172.16.0.0/12 tropo@10.0.0.0/8 tropo@169.254.0.0/16 tropo@fc00::/7 tropo@fe80::/10
MaxAuthTries 3
LoginGraceTime 60
MaxStartups 4:50:12
EOF
printf '%%wheel ALL=(ALL:ALL) ALL\n' >/fs/etc/sudoers.d/10-tropoklad
chmod 0440 /fs/etc/sudoers.d/10-tropoklad
echo 'tropoklad' >/fs/etc/hostname
echo -e '127.0.0.1 localhost\n::1 localhost\n127.0.1.1 tropoklad.localdomain tropoklad' >/fs/etc/hosts
cat >/fs/etc/issue <<'EOF'

  Т Р О П О К Л А Д    /    PC   0.5
  Сеть    \4
  Link    https://\4:8443
  SSH     ssh tropo@\4

EOF
cat >/fs/etc/xdg/tropoklad-portals.conf <<'EOF'
[preferred]
default=gtk
org.freedesktop.impl.portal.Screenshot=wlr
org.freedesktop.impl.portal.ScreenCast=wlr
EOF
mkdir -p /fs/etc/xdg/xdg-desktop-portal
cp /fs/etc/xdg/tropoklad-portals.conf /fs/etc/xdg/xdg-desktop-portal/sway-portals.conf
cat >/fs/etc/greetd/config.toml <<'EOF'
[terminal]
vt = 1
[default_session]
command = "agreety --cmd /usr/bin/tropo-session"
user = "greeter"
EOF
cp /fs/etc/greetd/config.toml /fs/etc/tropoklad/login.toml
# The physical live session starts on tty1. Remote PAM and the installed system still check account expiration.
cp /fs/etc/pam.d/greetd /fs/etc/tropoklad/greetd.pam
test -e /fs/etc/skel/.bashrc
if ! grep -q '^tropo:' /fs/etc/passwd;then
    chroot /fs /usr/bin/useradd -m -U -u 1000 -G wheel -s /bin/bash -c 'Тропоклад' tropo
fi
# Factory password is intentionally temporary on the live image. The installer always asks for a new one.
hash=$(printf '%s\n' tropo | openssl passwd -6 -stdin)
chroot /fs /usr/bin/usermod -p "$hash" tropo
chroot /fs /usr/bin/chage -d 0 tropo
chroot /fs /usr/bin/usermod -L root
chroot /fs /usr/bin/visudo -c
systemctl --root=/fs enable NetworkManager.service sshd.service bluetooth.service avahi-daemon.service systemd-timesyncd.service
systemctl --root=/fs disable NetworkManager-wait-online.service
systemctl --root=/fs --global enable pipewire.socket pipewire-pulse.socket wireplumber.service
systemctl --root=/fs set-default graphical.target
: >/fs/var/log/pacman.log
: >/fs/dev/null
printf 'BASE READY\n'

