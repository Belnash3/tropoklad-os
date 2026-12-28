export SYSTEMD_COLORS=0 NO_COLOR=1
echo @@INSTALLED
findmnt -rn -o SOURCE,FSTYPE,TARGET |grep -E 'btrfs|efi' |head -15
tropo --version
snapper --no-dbus list |head -5
test -e /run/archiso && echo @@STILL_LIVE
test -f /etc/tropoklad/headless && test -e /var/lib/systemd/linger/tropo && echo @@HEADLESS
for i in {1..70}; do 
    if test "$(cat /etc/tropoklad/edition)" = server; then 
        test -S /run/user/1000/tropo-shell.sock && break
    else
        pgrep -x gtkgreet >/dev/null && break
    fi
    sleep 1
done
sleep 5
for i in {1..185};do
    test -e /var/lib/tropoklad/keyring-ready && break
    systemctl is-failed --quiet tropo-keyring && break
    sleep 1
done
echo @@KEYRING "$(systemctl show tropo-keyring -p Result --value)" "$(test -e /var/lib/tropoklad/keyring-ready && echo ready || echo absent)"
echo @@ROOT "$(passwd -S root|awk '{print $2}')" "$(findmnt -rn -o FSTYPE /)"
echo @@TROPO "$(id -u tropo)"
echo @@SSH "$(test -s /etc/ssh/ssh_host_ed25519_key && echo ready || echo absent)"
echo @@SNAPPER "$(test -f /etc/snapper/configs/root && echo ready || echo absent)"
echo @@SERVICES
systemctl --failed --no-pager -l
systemctl is-active sshd greetd tropo-web
systemctl is-enabled tropo-daily.timer grub-btrfsd
journalctl -b --no-pager --output=cat -u greetd -u tropo-web -u tropo-keyring |tail -12
curl -ksS https://127.0.0.1:8443/ -o /dev/null -w 'link %{http_code}\n'
if [[ -f /etc/tropoklad/headless ]];then
    asuser systemctl --user is-active tropoklad-server tropo-shell tropo-display pipewire
    asuser swaymsg -r -t get_outputs | jq -c '.[]|[.name,.active,.rect]'
else
    pgrep -a -x gtkgreet
fi
if [[ ! -e /run/archiso ]] && systemctl is-active --quiet sshd && systemctl is-active --quiet tropo-web &&
   [[ $(findmnt -rn -o FSTYPE /) == btrfs ]] && [[ -f /etc/snapper/configs/root ]] &&
   [[ "$(id -u tropo)" == 1000 ]] && [[ "$(passwd -S root|awk '{print $2}')" == L ]] &&
   [[ -s /etc/ssh/ssh_host_ed25519_key ]] && [[ -e /var/lib/tropoklad/keyring-ready ]] &&
   [[ -x /usr/bin/tropo-asr && ! -e /usr/bin/Hyprland && ! -e /usr/bin/ollama ]]; then
    if [[ -f /etc/tropoklad/headless ]];then
        test -S /run/user/1000/tropo-shell.sock && test -S /run/user/1000/tropo-vnc.sock && echo @@INSTALLED_BOOT_OK
    else
        pgrep -x gtkgreet >/dev/null && echo @@INSTALLED_BOOT_OK
    fi
fi

