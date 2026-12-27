# Общее для сценариев внутри машины. Строки с @@ видит vm.py.
set -uo pipefail
exec 2>&1
export LC_ALL=C.UTF-8 HOME=/root
bad=0
say() { echo "@@$*"; }
shot() { sleep "${2:-1}"; say "shot $1"; sleep 1.5; }
ok() { # ok описание команда...
    local text=$1 out; shift
    if out=$("$@" 2>&1); then say "ок    $text"; else bad=1; say "FAIL  $text"; echo "    $*"; echo "$out" | tail -25; fi
}
no() { # no описание команда: команда обязана не получиться
    local text=$1 out; shift
    if out=$("$@" 2>&1); then bad=1; say "FAIL  $text"; echo "    $*"; echo "$out" | tail -25; else say "ок    $text: $(tail -1 <<<"$out" | cut -c1-150)"; fi
}
sh_ok() { ok "$1" bash -c "set -o pipefail; $2"; }
wait_for() { # wait_for секунд команда
    local n=$1; shift
    for ((i = 0; i < n; i++)); do bash -c "$*" >/dev/null 2>&1 && return 0; sleep 1; done
    return 1
}
finish() {
    if [[ $bad == 0 ]]; then say PASS; else say "FAIL  итог"; systemctl --failed --no-legend; journalctl -b -p warning --no-pager | tail -40; fi
    sync; sleep 1
    systemctl poweroff --force
}
