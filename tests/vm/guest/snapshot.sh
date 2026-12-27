. /run/test/lib.sh
say "--- загрузились из снимка через меню"
findmnt /; cat /proc/cmdline
sh_ok "корень это снимок только для чтения с накладкой" 'findmnt -no FSTYPE / | grep -qx overlay && grep -q "@snapshots/" /proc/cmdline'
ok "команда tropo работает" tropo snapshots
ok "полный откат прямо из снимка" tropo rollback 1 --yes
finish
