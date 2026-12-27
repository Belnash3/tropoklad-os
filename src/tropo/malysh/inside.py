"""Глаза внутри коробки: запускает программу и по просьбе перечисляет, что на ней видно. Говорит строками JSON.

Работает рядом с программой, в своей маленькой системе без сети и без домашней папки человека, поэтому из tropo ничего не берёт.
При загрузке модуля ничего не делает: обновление Тропо проверяет новую версию тем, что загружает все модули подряд.
"""
import json
import subprocess
import sys
import time


def look(atspi) -> list[dict]:
    show, on, can, focus = (getattr(atspi.StateType, s) for s in ("SHOWING", "CHECKED", "ENABLED", "FOCUSED"))
    rows = []

    def walk(node, deep: int) -> None:
        try:
            state = node.get_state_set()
            if deep > 1 and not state.contains(show):
                return                             # спрятанное не читаем и вглубь не идём
            part = node.get_component_iface()
            if part:
                e = part.get_extents(atspi.CoordType.WINDOW)
                text = node.get_text_iface()
                role = node.get_role_name()
                rows.append({"role": role, "name": (node.get_name() or "")[:80], "box": [e.x, e.y, e.width, e.height],
                             "text": "" if role == "password text" or not text else atspi.Text.get_text(text, 0, 300),
                             "on": state.contains(on), "can": state.contains(can), "focus": state.contains(focus)})
            if deep < 30 and len(rows) < 600:
                for i in range(min(node.get_child_count(), 150)):
                    if child := node.get_child_at_index(i):
                        walk(child, deep + 1)
        except Exception:                          # элемент исчез, пока читали
            return

    top = atspi.get_desktop(0)
    for i in range(top.get_child_count()):
        if app := top.get_child_at_index(i):
            walk(app, 0)
    return rows


def main() -> None:
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    subprocess.run(["busctl", "--user", "call", "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress"], timeout=10,
                   check=False, **quiet)
    subprocess.Popen(["/usr/lib/at-spi2-registryd"], **quiet)
    time.sleep(0.2)
    app = subprocess.Popen(sys.argv[1:], **quiet)
    Atspi.init()
    for _ in sys.stdin:
        print(json.dumps({"rows": look(Atspi), "gone": app.poll()}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
