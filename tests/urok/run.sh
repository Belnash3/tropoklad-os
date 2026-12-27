#!/bin/bash
set -euo pipefail
model=model.gguf
if [[ ${3:-} == tiny ]]; then
    model=tiny.gguf
    echo 'Проверка на Qwen3-0.6B'
else
    echo 'Опыт на Qwen3.5-4B'
fi
export LD_LIBRARY_PATH=$PWD/runtime/llama-b9000
"$LD_LIBRARY_PATH/llama-server" -m "runtime/$model" --alias tropo --host 127.0.0.1 \
    -t 4 -tb 4 -np 4 -c 8192 -ub "${UBATCH:-64}" --cache-ram 0 --reasoning off --chat-template-kwargs '{"enable_thinking":false}' \
    >server.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for i in {1..120}; do
    kill -0 "$pid" || { tail server.log; exit 1; }
    if curl --noproxy '*' -fs http://127.0.0.1:8080/health >/dev/null; then break; fi
    sleep 1
done
kill -0 "$pid"
curl --noproxy "*" -fsS http://127.0.0.1:8080/health >/dev/null
if [[ $1 == bad ]]; then
    python3 bad.py
    exit 0
fi
mkdir -p lessons results
for subject in slova papki; do
    base=("$subject" --owner "$2")
    lesson="lessons/$subject.txt"
    if [[ $1 == teach ]]; then
        python3 urok.py generate "${base[@]}" --rows "results/$subject.rows"
        python3 urok.py teach "${base[@]}" --rows "results/$subject.rows" --lesson "$lesson" --out "results/$subject.json"
    elif [[ $1 == accept ]]; then
        python3 urok.py accept "${base[@]}" --lesson "$lesson" --out "results/$subject.json" --keep "results/$subject.kept"
    else exit 2; fi
done
python3 report.py "$1" "$2" >> "${GITHUB_STEP_SUMMARY:-summary.md}"
