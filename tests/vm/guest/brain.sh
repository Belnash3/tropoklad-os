. /run/test/lib.sh
say "--- нейросеть"
tropo model auto --background
if wait_for 420 'test -e /var/lib/tropo/model'; then say "ок    скачалась $(cat /var/lib/tropo/model)"; else bad=1; say "FAIL  модель не скачалась"; journalctl -u tropo-setup --no-pager | tail; fi
systemctl reset-failed
printf '[Service]\nExecStart=/usr/local/bin/shop\n[Install]\nWantedBy=multi-user.target\n' > /etc/systemd/system/shop.service
# Без слов вроде «error in config»: такую поломку агент узнаёт сам, а тут должна думать нейросеть.
cat > /usr/local/bin/shop <<'END'
#!/bin/bash
[[ $(cat /etc/shop.conf) == port=8080 ]] || { echo "cannot start, /etc/shop.conf: port must be a number, got: $(cat /etc/shop.conf)"; exit 1; }
exec sleep infinity
END
chmod +x /usr/local/bin/shop; echo port=8080 > /etc/shop.conf
systemctl daemon-reload; systemctl enable --now shop.service
snapper -c root create -d "рабочая настройка"
echo port=eighty > /etc/shop.conf; systemctl restart shop.service; sleep 2
sh_ok "служба сломана" 'systemctl is-failed shop.service'
tropo mode auto
for m in $(cat /var/lib/tropo/model) qwen3.5:2b; do
    [[ $(cat /var/lib/tropo/model) == "$m" ]] || tropo model "$m" | tail -1
    echo port=eighty > /etc/shop.conf; systemctl restart shop.service; sleep 2
    t=$SECONDS; say "чинит $m"
    timeout 420 tropo daily 2>&1 | sed 's/^/@@   /'
    if systemctl -q is-active shop.service && grep -qx port=8080 /etc/shop.conf; then say "ок    $m починила за $((SECONDS - t)) с"; else say "нет   $m не починила за $((SECONDS - t)) с"; fi
done
sh_ok "агент без присмотра починил службу хоть одной моделью" 'systemctl is-active shop.service && grep -qx port=8080 /etc/shop.conf'
tropo changes; tropo

say "--- только предлагает"
tropo mode ask
echo port=eighty > /etc/shop.conf; systemctl restart shop.service; sleep 2
timeout 420 tropo daily 2>&1 | sed 's/^/@@   /'
sh_ok "в режиме ask служба осталась как была" 'systemctl is-failed shop.service'
id=$(tropo | awk '/Ждут твоего/{f=1; next} f{print $1+0; exit}')
if [[ $id -gt 0 ]]; then tropo yes "$id"; sleep 2; say "после согласия: $(systemctl is-active shop.service)"; else say "предложения нет"; fi
echo port=8080 > /etc/shop.conf; systemctl reset-failed shop.service; systemctl restart shop.service

say "--- разговор"
t=$SECONDS
ok "tropo ask отвечает и ничего не меняет" timeout 300 tropo ask сколько места занято на диске
say "ответ за $((SECONDS - t)) с"
sh_ok "после вопроса новых изменений нет" '! tropo changes -n 1 | grep -q человек'
printf 'д\n' | timeout 400 tropo "do" установи пакет figlet 2>&1 | sed 's/^/@@   /'
sh_ok "tropo do поставил пакет после согласия" 'pacman -Q figlet'
finish
