. /run/test/lib.sh
. /run/test/fake.sh
set -eE
post=/var/lib/tropo/post
trace=/run/podstava.log
person=$(id -u kolya)
say "--- бригада, этап $STAGE"
failed() {
    trap - ERR
    set +e
    say "FAIL  строка $1"
    journalctl -b -u 'tropo-*' --no-pager | tail -60
    tail -30 "$trace"
    bad=1
    finish
    exit 1
}
trap 'if (( BASH_SUBSHELL == 0 )); then failed $LINENO; fi' ERR
as_owner() { PKEXEC_UID=$person tropo "$@"; }
submit() {
    local result
    result=$(python3 -c 'import sys,json; print(json.dumps(sys.argv[1]))' "$1" | as_owner crew --lines "${@:2}")
    task=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["crew"][0]["id"])' <<<"$result")
    [[ $task =~ ^[1-9][0-9]*$ ]]
    say "поручение $task, $1"
}
window() {
    local until=$((SECONDS + 150))
    while ((SECONDS < until)); do
        if ids=$(runuser -u kolya -- tropo status --json | python3 /run/test/window.py "$task" "$@" 2>/run/window.err); then
            return 0
        fi
        sleep 1
    done
    cat /run/window.err
    as_owner post "$task"
    return 1
}
completed() {
    wait_for 150 "test -f $post/foreman/done/${task}0.json"
    window "$@"
}
next_boot() {
    cat /proc/sys/kernel/random/boot_id >/var/lib/tropo/test-boot
    sync
    say PASS
    sleep 1
    systemctl reboot --force
    exit 0
}
network_up() {
    systemctl is-enabled NetworkManager.service
    wait_for 45 'systemctl is-active NetworkManager && ip -4 route show default | grep -q ^default && getent hosts archlinux.org'
}

if [[ $STAGE == network ]]; then
    say "--- сеть без нейросети"
    network_up
    test ! -e /var/lib/tropo/keys/pantry.json
    test ! -e /etc/tropo/api.key
    test ! -e /var/lib/tropo/model
    [[ $(systemctl is-active ollama) == inactive ]]
    [[ -z $(ss -Hltn 'sport = :11434 or sport = :18442') ]]
    systemctl disable --now NetworkManager.service
    [[ $(systemctl is-enabled NetworkManager.service) == disabled ]]
    [[ $(systemctl is-active NetworkManager.service) == inactive ]]
    submit 'почини сеть'
    completed 'ждёт тебя' NetworkManager.service
    [[ $(systemctl is-enabled NetworkManager.service) == disabled ]]
    as_owner yes "$ids" --lines
    window готово NetworkManager.service
    network_up
    next_boot
fi

[[ $(cat /var/lib/tropo/test-boot) != "$(cat /proc/sys/kernel/random/boot_id)" ]]
network_up
say "ок    после перезагрузки сеть работает"

if [[ $STAGE == jobs ]]; then
    fake_start
    pacman -S --noconfirm --needed cups
    systemctl mask --now cups.service
    [[ $(systemctl is-enabled cups.service) == masked ]]
    [[ $(systemctl is-active cups.service) == inactive ]]
    test ! -e /usr/bin/figlet
    submit 'почини печать и поставь figlet'
    completed 'ждёт тебя' cups.service figlet
    read -r printer package <<<"$ids"
    [[ $(systemctl is-enabled cups.service) == masked ]]
    test ! -e /usr/bin/figlet
    as_owner yes "$printer" --lines
    as_owner yes "$package" --lines
    window готово cups.service figlet
    systemctl is-active cups.service
    systemctl is-enabled cups.service
    pacman -Q figlet
    figlet OK
    read -r print_change install_change <<<"$ids"
    as_owner undo "$install_change" --lines
    test ! -e /usr/bin/figlet
    no 'после отмены figlet не установлен' pacman -Q figlet
    as_owner undo "$print_change" --lines
    [[ $(systemctl is-enabled cups.service) == masked ]]
    [[ $(systemctl is-active cups.service) == inactive ]]
    submit 'поставь figlet'
    completed 'ждёт тебя' figlet
    as_owner no "$ids" --lines
    window 'отменено тобой'
    no 'после отказа figlet не установлен' pacman -Q figlet
    test ! -e /usr/bin/figlet
    say 'ок    согласие, отмена и отказ'

    tropo mode auto
    tropo keys add --lines <<'JSON'
{"name":"test","url":"http://127.0.0.1:18442/v1","model":"podstava","key":"guest-only-123456","keepModel":true}
JSON
    printf '[Service]\nExecStart=/usr/bin/sleep infinity\n' >/run/systemd/system/probe.service
    systemctl daemon-reload
    [[ $(systemctl is-active probe.service) == inactive ]]
    curl -fsS -d '{"action":"restart_unit","faults":["502","429"]}' http://127.0.0.1:18442/control
    submit 'почини probe.service'
    completed готово probe.service
    systemctl is-active probe.service
    diff -u <(printf '%s\n' 'unit_log ok' 'restart_unit 502' 'restart_unit 429' 'restart_unit ok') <(tail -4 "$trace")
    say 'ок    после 502 и 429 служба работает'

    sed -i 's/^crew_tokens = .*/crew_tokens = 10/' /etc/tropo/agent.toml
    # Точное имя из каталога: нейросеть и токены не нужны, но согласие нужно и в режиме auto.
    asked=$(wc -l <"$trace")
    submit 'поставь figlet'
    completed 'ждёт тебя' figlet
    test ! -e /usr/bin/figlet
    [[ $(wc -l <"$trace") == "$asked" ]]
    as_owner no "$ids" --lines
    window 'отменено тобой'
    say 'ок    программа по имени без нейросети и только с согласия'

    # План и поиск пакета это два обращения по 10 токенов: на третьем поручение встаёт.
    sed -i 's/^crew_tokens = .*/crew_tokens = 20/' /etc/tropo/agent.toml
    submit 'нужен figlet'
    window пауза
    as_owner post "$task" | grep -F "Продолжить? sudo tropo crew-more $task"
    python3 - "$post" "$task" <<'PY'
import json, sys
from pathlib import Path
root, task = Path(sys.argv[1]), sys.argv[2]
account = json.loads((root / f'budget-{task}.json').read_text())
assert account['paused'] and account['used'] == account['limit'] == 20
checkpoint = json.loads((root / f'resume-{task}1.json').read_text())
assert checkpoint['step'] == 1 and 'Result of find_package:' in checkpoint['talk'][-1]['content']
PY
    test ! -e /usr/bin/figlet
    as_owner crew-more "$task" --lines
    completed готово figlet
    pacman -Q figlet
    diff -u <(printf '%s\n' 'plan ok' 'find_package ok' 'install_package ok' 'finish ok') <(tail -4 "$trace")
    as_owner undo "$ids" --lines
    test ! -e /usr/bin/figlet
    sed -i 's/^crew_tokens = .*/crew_tokens = 100000/' /etc/tropo/agent.toml
    say 'ок    продолжили со второго шага'

    # Остановим ответ после записи изменения, пока письмо ещё не закрыто.
    curl -fsS -d '{"action":"finish","faults":["hold"]}' http://127.0.0.1:18442/control
    submit 'мне нужен figlet'
    wait_for 120 "grep -qx 'finish hold' $trace"
    pacman -Q figlet
    test -f "$post/foreman/work/${task}0.json"
    change=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["change"])' <"$post/installer/work/${task}1.json")
    [[ $change =~ ^[1-9][0-9]*$ ]]
    printf '%s %s\n' "$task" "$change" >/var/lib/tropo/test-task
    grep -cF '[ALPM] installed figlet (' /var/log/pacman.log >/var/lib/tropo/test-installs
    test "$bad" = 0
    next_boot
fi

[[ $STAGE == resume ]]
read -r task change </var/lib/tropo/test-task
completed готово figlet
[[ $ids == "$change" ]]
[[ $(grep -cF '[ALPM] installed figlet (' /var/log/pacman.log) == "$(cat /var/lib/tropo/test-installs)" ]]
pacman -Q figlet
figlet OK
python3 - "$change" <<'PY'
import sqlite3, sys
with sqlite3.connect('file:/var/lib/tropo/journal.db?mode=ro', uri=True) as db:
    rows = db.execute('select id,status from changes where "by"=(select "by" from changes where id=?)',
                      (int(sys.argv[1]),)).fetchall()
    assert rows == [(int(sys.argv[1]), 'done')], rows
PY
say 'ок    после перезагрузки завершилось ровно одно изменение'
fake_start
as_owner gate on
systemctl is-active tropo-gate.service
runuser -u kolya -- python3 - <<'PY'
import json
from http.client import HTTPConnection
from pathlib import Path
path = Path.home() / '.config/tropo/gate.key'
assert path.stat().st_mode & 0o777 == 0o600
body = json.dumps({'model': 'tropo', 'messages': [{'role': 'user', 'content': 'Reply OK'}]})
for status in (401, 200):
    conn = HTTPConnection('127.0.0.1', 17841, timeout=10)
    headers = {'Content-Type': 'application/json'}
    if status == 200:
        headers['Authorization'] = 'Bearer ' + path.read_text().strip()
    conn.request('POST', '/v1/chat/completions', body, headers)
    with conn.getresponse() as response:
        assert response.status == status, response.status
        data = json.load(response)
        if status == 200:
            assert data['choices'][0]['message']['content'] == 'OK'
    conn.close()
PY
# Независимый сетевой стек с прямым маршрутом, без внешнего NAT самой QEMU.
ip netns add outside
ip link add inside type veth peer name peer netns outside
ip addr add 192.0.2.1/30 dev inside
ip link set inside up
ip -n outside addr add 192.0.2.2/30 dev peer
ip -n outside link set peer up
ip netns exec outside python3 - <<'PY'
import errno, socket
with socket.socket() as s:
    s.settimeout(5)
    assert s.connect_ex(('192.0.2.1', 17841)) == errno.ECONNREFUSED
PY
ip netns del outside
[[ $(ss -Hltn 'sport = :17841' | awk '{print $4}') == 127.0.0.1:17841 ]]
as_owner gate off
say 'ок    местный адрес требует пароль и закрыт снаружи'

# У установки без Plasma нет сеанса. Вместо показа всплывающего окна записываем каждую доставку.
cat >/run/capture-night <<'END'
#!/bin/bash
[[ $1 == /usr/lib/tropo/notify && $2 == --night ]] || exit 1
printf '%s\n' "$3" >>/run/morning
END
chmod +x /run/capture-night
for service in tropo-night tropo-crew; do
    mkdir -p "/run/systemd/system/$service.service.d"
    printf '[Service]\nBindReadOnlyPaths=/run/capture-night:/usr/lib/tropo/as-person\n' >"/run/systemd/system/$service.service.d/test.conf"
done
systemctl daemon-reload
timedatectl set-ntp false
day=$(date -d tomorrow +%F)
date -s "$day 03:40:00"
tropo night-time 04:00
# Три версии дают paccache реального кандидата для удаления.
for version in 1 2 3; do
    echo test >"/var/cache/pacman/pkg/proba-$version-1-any.pkg.tar.zst"
done
old=/var/cache/pacman/pkg/proba-1-1-any.pkg.tar.zst
paccache -dk2 -v | grep -F 'proba-1-1-any.pkg.tar.zst'
submit 'очисти кэш пакетов' --night
window 'ждёт ночи'
systemctl is-active tropo-night.timer
test -e "$post/night-pending"
test ! -e /run/morning
date -s "$day 04:04:55"
completed 'ждёт тебя' 'удалить старые скачанные пакеты'
test -s "$old"
test -f "$post/night-$day.json"
test ! -e /run/morning
wait_for 30 '[[ $(systemctl is-active tropo-night.service) == inactive ]]'
date -s "$day 08:04:55"
wait_for 120 'test -s /run/morning && [[ $(systemctl is-active tropo-night.timer) == inactive ]]'
test ! -e "$post/night-$day.json"
test ! -e "$post/night-pending"
# Ещё один обход не должен продублировать уже доставленную сводку.
tropo crew-run --night-only
[[ $(wc -l </run/morning) == 1 ]]
grep -Fx 'За ночь: сделано 0, ждут тебя 1' /run/morning
test -s "$old"
say 'ок    одно утреннее сообщение, таймер остановлен'
# Сервис не отвечает, бригада пережидает. Поручение, которому нейросеть не нужна, ждать вместе с ней не должно.
pkill -f '[p]odstava.py'
submit 'расскажи сказку'
wait_for 90 "PKEXEC_UID=$person tropo post $task | grep -q '^ждёт ключ'"           # дальше может стоять «до 26.12 16:42»
wait_for 30 '[[ $(systemctl show -p SubState --value tropo-crew.service) == auto-restart ]]'
systemctl mask --now systemd-timesyncd.service
started=$SECONDS
submit 'почини часы'
completed 'ждёт тебя' systemd-timesyncd.service
((SECONDS - started < 30))
as_owner no "$ids" --lines
systemctl unmask systemd-timesyncd.service
say "ок    новое поручение не ждало чужой паузы, $((SECONDS - started)) с"
finish
