for i in {1..38};do test -S "$XDG_RUNTIME_DIR/tropo-shell.sock" && test -S "$XDG_RUNTIME_DIR/tropo-vnc.sock" && break;sleep 1;done
sleep 3
echo @@SYSTEM
systemctl --failed --no-pager -l
systemctl is-active sshd greetd tropo-web
id tropo
asuser systemctl --user is-active tropoklad-server tropo-shell tropo-display pipewire pipewire-pulse wireplumber
ls -l /run/user/1000/ | head -23
echo @@SHELL
asuser swaymsg -r -t get_outputs | jq -c '.[]|[.name,.active,.rect]'
asuser pactl list short sinks
asuser pactl list short sources
asuser tropo --version
asuser tropo voice
asuser /usr/lib/tropo/malysh --json ask 'открой терминал'
sleep 1
asuser swaymsg -r -t get_tree | jq -r '..|objects|select(.app_id)|[.app_id,.name]|@tsv' |head
asuser swaymsg '[app_id="foot"] kill'
asuser tropo-desk menu
sleep 2
echo @@LOGS
tail -24 /home/tropo/.local/state/tropoklad/sway.log
journalctl -b --no-pager --output=cat -u greetd -u tropo-web -u 'user@1000.service' | grep -E 'failed|[Ee]rror|[Ww]arn|tropo|Gtk|Traceback|^  ' | tail -32
journalctl -b --no-pager --output=cat _SYSTEMD_USER_UNIT=tropo-shell.service | tail -24
journalctl -b --no-pager --output=cat _SYSTEMD_USER_UNIT=tropo-display.service | tail -10
echo @@PROBE

