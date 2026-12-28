export SYSTEMD_COLORS=0 NO_COLOR=1
set -eu
test "$(systemd-detect-virt -v)" = kvm
D=$(lsblk -dnro PATH,SERIAL |awk '$2=="TROPO_TEST_VM"{print $1}')
[[ $D =~ ^/dev/vd[abc]$ ]]
test "$(blockdev --getsize64 "$D")" = 137438953472
test -z "$(wipefs --no-act --noheadings "$D")"
sgdisk --clear -n 1:0:+300M -t 1:ef00 -c 1:ESP -n 2:0:+42G -t 2:0700 -c 2:WindowsTest -n 3:-1024M:0 -t 3:2700 -c 3:Recovery "$D"
partprobe "$D"
udevadm settle
mkfs.fat -F32 -n WINDOWS_EFI "$D"1
for i in {1..46};do test -S "$XDG_RUNTIME_DIR/tropo-shell.sock" && break;sleep 1;done
journalctl -b --no-pager -o cat -u greetd |tail -14
ls -l /run/user/1000/wayland* || :
echo @@SL
systemctl --failed --no-pager
asuser systemctl --user is-active tropo-shell tropo-display
asuser tropo-desk hide
tail -10 /home/tropo/.local/state/tropoklad/sway.log || :
LC_ALL=C runuser -u tropo -- chage -l tropo | head -3
echo @@WIZARD
tropo-install --graphical

