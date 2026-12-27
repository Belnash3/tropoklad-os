#!/bin/bash
set -euo pipefail
# В новом пространстве сети включаем только петлю. Сбрасываем права до запуска Python.
sudo unshare --net bash -eu -c '
    ip link set lo up
    ip -br link
    test "$(ip -o link show | wc -l)" -eq 1
    if ip route get 1.1.1.1; then exit 1; fi
    echo "Внешнего маршрута нет. Доступна только петля."
    exec setpriv --reuid="$1" --regid="$2" --clear-groups --no-new-privs \
        env GITHUB_STEP_SUMMARY="$3" UBATCH="$6" bash run.sh "$4" "$5" "$7"
' bash "$(id -u)" "$(id -g)" "${GITHUB_STEP_SUMMARY:-summary.md}" "$1" "$2" "${UBATCH:-64}" "${3:-}"
