. /run/test/lib.sh
say "--- готовлю загрузку из снимка"
echo "портим" > /etc/порча
sed -i 's/^GRUB_TIMEOUT=.*/GRUB_TIMEOUT=40/' /etc/default/grub
wait_for 30 'systemctl is-active grub-btrfsd'
snapper -c root create -d "before spoil"
ok "меню загрузки" grub-mkconfig -o /boot/grub/grub.cfg
ok "снимки в меню загрузки" test -s /boot/grub/grub-btrfs.cfg
sh_ok "запасной пункт со снимками на месте" 'grep -q "tropo: spare menu" /boot/grub/custom.cfg'
sh_ok "подписи в меню читаются" 'grep -q "clean install" /boot/grub/grub-btrfs.cfg && ! grep -q "&#x" /boot/grub/grub-btrfs.cfg'
finish
