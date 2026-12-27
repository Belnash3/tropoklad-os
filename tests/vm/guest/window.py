"""Проверяем именно данные для окна, доступные без прав root."""

import json
import sys


def check(rows, task, state, expected):
    row, = [r for r in rows if r["id"] == task]
    paused = state == "пауза"
    assert row["paused"] == paused
    assert row["state"] == ("ждёт тебя" if paused else state)
    actions = row["actions"]
    assert len(actions) == len(expected)
    assert len({a["id"] for a in actions}) == len(actions)
    for action, title in zip(actions, expected, strict=True):
        assert action["offer"] == (state == "ждёт тебя")
        assert action["real"] and title in action["title"] + action["tech"]
    return [a["id"] for a in actions]


if __name__ == "__main__":
    print(*check(json.load(sys.stdin)["crew"], int(sys.argv[1]), sys.argv[2], sys.argv[3:]))
