#!/bin/bash
set -euo pipefail
test -e /.dockerenv && mountpoint -q /fs && test -f /fs/etc/tropoklad/login.toml
# Start from the release package layout so policy, engine, desktop integration and hooks stay matched.
startdir=/tro/pkg
pkgdir=/tmp/payload
source /tro/pkg/PKGBUILD
pkgver=0.5.1.preview
sed -i 's/^VERSION_ID=.*/VERSION_ID="0.5.1-preview"/' /fs/etc/os-release
python(){ :; }
package
unset -f python
# No KDE session, KWin activation hooks, or second microphone service.
rm -f "$pkgdir"/usr/lib/systemd/user/graphical-session.target.wants/tropo-{voice.service,pet.path}
rm -f "$pkgdir"/usr/lib/systemd/user/tropo-{voice.service,pet.service,pet.path}
rm -f "$pkgdir"/usr/lib/systemd/system/tropo-{voice.service,pet.service,screen.service}
rm -f "$pkgdir"/etc/skel/.config/autostart/tropo-first-login.desktop
cp -aT /tmp/payload /fs
systemd-sysusers --root=/fs
mkdir -p /fs/usr/lib/tropoklad /fs/usr/share/tropoklad/{asr,themes,web} /fs/usr/share/licenses/{tropoklad,tinyasr,omarchy}
lib=/fs/usr/lib/tropoklad
share=/fs/usr/share/tropoklad
r=/project/runtime
install -m755 "$r"/{tropo-session,tropo-desk,tropo-tools,tropo-theme,tropo-manage} /fs/usr/bin/
install -m755 "$r/start" "$r/package" "$r/windows" "$lib/"
install -m644 "$r"/{shell.py,voice_input.py,style.css} "$lib/"
install -m644 "$r"/units/* /fs/usr/lib/systemd/user/
install -m644 "$r"/tropoklad-{settings,link}.desktop /fs/usr/share/applications/
(cd /project && bash build/visual.sh /fs)
install -Dm644 "$r"/tropoklad-desktop.desktop /fs/usr/share/wayland-sessions/tropoklad.desktop
install -m644 "$r"/{sway.conf,trial.sway} /fs/etc/tropoklad/
install -m644 "$r/scene.py" /fs/usr/lib/tropo/app/tropo/
install -m644 "$r/systemd-user.pam" /fs/etc/pam.d/systemd-user
install -m644 /project/build/port.py /fs/tmp/port.py
chroot /fs /usr/bin/python3 -IB /tmp/port.py
rm /fs/tmp/port.py
# Omarchy 4.6.3. Keep the compatible program configs intact, only the shell integration changes.
install -Dm644 /om/LICENSE /fs/usr/share/licenses/omarchy/LICENSE
for colors in /om/themes/*/colors.toml;do
    t=$(basename "$(dirname "$colors")")
    install -Dm644 "$colors" "$share/themes/$t/colors.toml"
done
install -Dm644 "$r/colors.toml" "$share/themes/tropoklad/colors.toml"
for utility in cmd-missing cmd-present pkg-missing pkg-present audio-output-sink audio-sink-availability battery-present;do
    install -m755 "/om/bin/omarchy-$utility" /fs/usr/bin/
done
sk=/fs/etc/skel
mkdir -p "$sk"/.config/{tropoklad,gtk-3.0,gtk-4.0}
for app in btop foot tmux lazygit; do cp -aT "/om/config/$app" "$sk/.config/$app";done
sed -i 's/^color_theme = .*/color_theme = "Default"/' "$sk/.config/btop/btop.conf"
sed -i 's/omarchy-menu-tmux-keybindings --print/tmux list-keys/' "$sk/.config/tmux/tmux.conf"
install -m644 /om/config/starship.toml "$sk/.config/"
install -m644 /om/default/bash/inputrc "$sk/.inputrc"
sed '/omarchy-agent/d' /om/default/bash/aliases >"$share/aliases"
cat >"$sk/.bashrc" <<'EOF'
[[ $- != *i* ]] && return
export EDITOR=nvim BROWSER=firefox TERMINAL=foot
source /usr/share/tropoklad/aliases
eval "$(zoxide init bash)"
eval "$(starship init bash)"
alias т='tropo'
alias тп='tropo-desk menu'
EOF
for g in 3 4; do
    cat >"$sk/.config/gtk-$g.0/settings.ini" <<'EOF'
[Settings]
gtk-application-prefer-dark-theme=1
gtk-icon-theme-name=Adwaita
gtk-font-name=Noto Sans 10
gtk-cursor-theme-name=Adwaita
EOF
done
cat >"$sk/.config/mimeapps.list" <<'EOF'
[Default Applications]
inode/directory=thunar.desktop
text/plain=org.xfce.mousepad.desktop
x-scheme-handler/http=firefox.desktop
x-scheme-handler/https=firefox.desktop
text/html=firefox.desktop
application/pdf=org.gnome.Evince.desktop
video/mp4=mpv.desktop
EOF
cp -aT "$sk" /fs/home/tropo
chown -R 1000:1000 /fs/home/tropo
chmod 700 /fs/home/tropo
install -Dm755 /files/tropo-asr /fs/usr/bin/tropo-asr
install -m644 /asr/{en-ru-uk.tzf,silero_vad.onnx} "$share/asr/"
install -m644 /tiny/{README.md,LICENSE} /fs/usr/share/licenses/tinyasr/
install -m644 /files/legal/* /fs/usr/share/licenses/tropoklad/
mkdir -p /fs/usr/src/tinyasr
cp -a /tiny/{src,include,Cargo.toml,Cargo.lock,LICENSE} /fs/usr/src/tinyasr/
install -m644 /project/asr/main.rs /fs/usr/src/tinyasr/src/main.rs
if [[ -f /project/remote/server.py ]];then bash /project/build/link.sh;fi
if [[ -f /project/install/tropo-install ]];then
    install -m755 /project/install/tropo-install /fs/usr/bin/
    install -m755 /project/install/tropo-install-desktop /fs/usr/bin/
    mkdir -p "$lib/install"
    install -m644 /project/install/*.py "$lib/install/"
    install -m644 /project/install/tropo-keyring.service /fs/usr/lib/systemd/system/
    install -m644 "$r"/greeter.{sway,css} /fs/etc/tropoklad/
    sed -i 's|^command = .*|command = "sway --unsupported-gpu -c /etc/tropoklad/greeter.sway"|' /fs/etc/tropoklad/login.toml
fi
if [[ -f /project/runtime/screen ]];then install -m755 /project/runtime/screen /fs/usr/lib/tropo/;fi
chroot /fs /usr/bin/python3 -I -m compileall -q /usr/lib/tropo/app /usr/lib/tropoklad
chroot /fs /usr/bin/tropo --version
chroot /fs /usr/bin/python3 -IB -c 'import gi, pam, aiohttp;gi.require_version("GtkLayerShell","0.1");from gi.repository import GtkLayerShell'
chroot /fs /usr/bin/tropo-asr ru </dev/null >/dev/null
test ! -e /fs/usr/bin/Hyprland && test ! -e /fs/usr/bin/ollama
chroot /fs /usr/bin/python3 -IB -m unittest discover -s /usr/lib/tropoklad/community
test -x /fs/usr/bin/tropo-community
test -e /fs/usr/lib/tropo/app/tropo/malysh/settings.json
printf 'STAGE READY\n'

