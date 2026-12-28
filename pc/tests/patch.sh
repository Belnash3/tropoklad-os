#!/bin/bash
# This test input is mounted only by build/vm.py. The release ISO never runs it.
set -eu
cd /run/patch
r=runtime
install -m644 "$r"/systemd-user.pam /etc/pam.d/systemd-user
install -m644 "$r"/{shell.py,voice_input.py,style.css} /usr/lib/tropoklad/
install -m755 "$r"/{tropo-session,tropo-desk,tropo-tools,tropo-theme,tropo-manage} /usr/bin/
install -m755 "$r/start" /usr/lib/tropoklad/
install -m644 "$r"/units/* /usr/lib/systemd/user/
install -m644 "$r"/sway.conf /etc/tropoklad/
install -m644 runtime/tropoklad-{chat,system,install,settings,link}.desktop /usr/share/applications/
install -Dm644 runtime/link.svg /usr/share/icons/hicolor/scalable/apps/tropoklad-link.svg
if [[ -f remote/server.py ]];then
    install -m755 remote/tropo-web /usr/bin/
    install -m644 remote/{server.py,auth.py} /usr/lib/tropoklad/
    install -m644 remote/tropo-web.pam /etc/pam.d/tropo-web
    install -m644 remote/system/* /usr/lib/systemd/system/
    cp -aT remote/web /usr/share/tropoklad/web
    cp -aT web /usr/share/tropoklad/web
fi
if [[ -e install/tropo-install ]];then
    install -m755 install/tropo-install install/tropo-install-desktop /usr/bin/
    mkdir -p /usr/lib/tropoklad/install
    install -m644 install/*.py /usr/lib/tropoklad/install/
fi
if [[ -e runtime/screen ]];then install -m755 runtime/screen /usr/lib/tropo/;fi
systemctl daemon-reload
echo @@PAM;grep '^account' /etc/pam.d/systemd-user
systemctl reset-failed user@1000.service || :
systemctl start --no-block user@1000.service
if [[ -f remote/server.py ]];then systemctl restart --no-block tropo-web;fi

