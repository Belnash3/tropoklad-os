. /run/test/lib.sh
say "--- после полного отката"
sh_ok "корень снова @" 'findmnt -no FSROOT / | grep -qx /@'
no "файла после снимка нет" test -e /etc/после-снимка
no "пакета после снимка нет" pacman -Q figlet
no "чужих служб нет" test -e /etc/systemd/system/victim.service
ok "база пакетов цела" pacman -Dk
sh_ok "ядро и модули совпали" 'test -d /usr/lib/modules/$(uname -r)'
sh_ok "домашняя папка осталась" 'grep -q "мои файлы" /home/kolya/заметка'
sh_ok "нейросеть осталась" 'test -s /var/lib/tropo/model'
sh_ok "журнал агента остался" 'tropo changes -n 100 | grep -q "отменено"'
sh_ok "упавших служб нет" '[[ -z $(systemctl --failed --no-legend) ]]'
finish
