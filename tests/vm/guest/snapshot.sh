. /run/test/lib.sh
say "--- загрузились из снимка через меню"
findmnt /; cat /proc/cmdline
sh_ok "временный корень не перемонтируем, красной строки нет" '! systemctl is-failed systemd-remount-fs.service'
sh_ok "корень это снимок только для чтения с накладкой" 'findmnt -no FSTYPE / | grep -qx overlay && grep -q "@snapshots/" /proc/cmdline'
sh_ok "список снимков виден и отсюда" 'tropo snapshots | grep -w 1'
sh_ok "откат называет снимок словами" 'tropo rollback 1 </dev/null | grep -F "к снимку 1 (чистая установка)"'
ok "полный откат прямо из снимка" tropo rollback 1 --yes
finish
