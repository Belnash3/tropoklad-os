. /run/test/lib.sh
say "--- тот же диск на старом BIOS, после отката из снимка"
no "загрузка без UEFI" test -d /sys/firmware/efi
sh_ok "корень снова @" 'findmnt -no FSROOT / | grep -qx /@'
no "порчи нет" test -e /etc/порча
sh_ok "упавших служб нет" '[[ -z $(systemctl --failed --no-legend) ]]'
shot login 2
finish
