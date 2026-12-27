. /run/test/lib.sh
wait_for 60 'systemctl is-active getty@tty1'
shot live 8
# Отвечаем как человек, с ошибками: чужой диск, плохое имя, разные пароли.
printf '%s\n' sr0 vda Боль kolya a b tropa-1 tropa-1 '' нет/такого Asia/Yekaterinburg '' '' vda > /tmp/keys
say "ставлю на диск, отвечаю на вопросы"
if TERM=linux tropo-install < /tmp/keys > /tmp/out 2>&1; then say "ок    установка"; else bad=1; say "FAIL  установка"; fi
head -45 /tmp/out; echo ...; tail -30 /tmp/out
finish
