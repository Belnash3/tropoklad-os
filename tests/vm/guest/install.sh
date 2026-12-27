. /run/test/lib.sh
wait_for 60 'systemctl is-active getty@tty1'
shot live 8
sh_ok "живая система видит себя как Arch" 'grep -q "^ID=arch" /etc/os-release'
cat > /tmp/answers <<END
disk=vda
user=kolya
password=tropa-1
host=tropo-test
tz=Asia/Yekaterinburg
desktop=no
mode=ask
END
no "чужой диск не принимается" bash -c 'sed s/vda/vdz/ /tmp/answers > /tmp/a2; tropo-install --answers /tmp/a2'
sh_ok "диск после отказа пустой" '[[ -z $(lsblk -no PARTTYPE /dev/vda | tr -d " \n") ]]'
say "ставлю на диск"
if tropo-install --answers /tmp/answers > /tmp/out 2>&1; then say "ок    установка"; else bad=1; say "FAIL  установка"; fi
tail -40 /tmp/out
finish
