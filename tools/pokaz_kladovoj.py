"""Показ для записи экрана: ключ кончается посреди задачи, агент доводит её на следующем.

python3 tools/pokaz_kladovoj.py. Агент и кладовая настоящие. Сервисы и действия ненастоящие: оба сервиса живут в этом
же процессе, интернет не нужен, система не меняется.
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOLD, DIM, GREEN, YELLOW, END = "\033[1m", "\033[2m", "\033[92m", "\033[93m", "\033[0m"
NOTE = "Показ: сервисы ненастоящие, система не меняется"
UNIT = "alsa-restore.service"
PLAN = [                                       # что ответят сервисы. None: лимит кончился
    ("Сначала посмотрю, все ли службы работают.", "failed_units", {}),
    ("Одна упала. Прочту её журнал.", "unit_log", {"unit": UNIT}),
    None,
    ("Настройки звука не загрузились. Запущу службу ещё раз.", "restart_unit", {"unit": UNIT}),
    ("Готово.", "finish", {"summary": "Звука не было, потому что упала служба громкости. Запустил её снова, звук есть."}),
]
SEEN = {"failed_units": UNIT, "unit_log": "Failed to restore sound card state", "restart_unit": "active"}


class Service(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        time.sleep(2.5)
        step = PLAN.pop(0)
        self.send_response(200 if step else 402)
        self.end_headers()
        if step:
            text = json.dumps(dict(zip(("why", "action", "args"), step, strict=True)), ensure_ascii=False)
            self.wfile.write(json.dumps({"choices": [{"message": {"content": text}}]}).encode())


def say(text):
    strong = "Дальше работает" in text
    for line in text.replace(". Дальше", ".\n  Дальше").split("\n"):
        print(f"{BOLD + YELLOW if strong else ''}{line}{END}", flush=True)
        time.sleep(1.5 if strong else 0.4)
    print()
    time.sleep(1.5 if strong else 0.8)


def yes(text):
    print(f"{text.lstrip(chr(10))}\n  Делаем? [д/Н] ", end="", flush=True)
    time.sleep(2.5)
    print(f"{BOLD}д{END}\n", flush=True)
    return True


def show(folder):
    os.environ.update(TROPO_STATE=folder, TROPO_ETC=folder, TROPO_SHARE=str(ROOT / "src/share"))
    sys.path.insert(0, str(ROOT / "src"))
    from tropo import actions, agent, engine, pantry
    for name in SEEN:                          # действия только притворяются
        actions.ALL[name] = replace(actions.ALL[name], check=dict, run=lambda _, n=name: actions.Result(True, SEEN[n]))
    engine.apply = lambda steps, *_: engine.Outcome(1, True, SEEN[steps[0][0]])
    Path(folder, "agent.toml").write_text('[agent]\nmax_steps = 12\n')
    server = HTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in ("Первый", "Второй"):
        pantry.add(name, f"http://127.0.0.1:{server.server_port}/v1", "pokaz", "nenastoyaschij")

    goal = "Посмотри, почему не работает звук"
    print(f"\n{GREEN}>{END} {BOLD}{goal}{END}\n")
    time.sleep(2)
    say(f"  В кладовой два ключа. Работает {BOLD}Первый{END}.")
    report = agent.run(goal, agent.Screen(say, yes), "показ")
    print(f"{GREEN}{BOLD}{report.summary}{END}\n")
    time.sleep(2)
    for row in pantry.summary()["services"]:
        print(f"  {row['name']}: {row['state']}")
    print(f"\n{BOLD}Ключ кончился на третьем шаге. Задача дошла до конца.{END}\n")
    time.sleep(4)


def main():
    rows = shutil.get_terminal_size().lines
    if sys.stdout.isatty():                    # нижняя строка не уезжает вместе с текстом
        print(f"\033[2J\033[{rows};1H{DIM}{NOTE}{END}\033[1;{rows - 2}r\033[1;1H", end="")
    try:
        with tempfile.TemporaryDirectory(prefix="tropo-pokaz-") as folder:
            show(folder)
    finally:
        if sys.stdout.isatty():
            print(f"\033[r\033[{rows};1H")
        else:
            print(NOTE)


if __name__ == "__main__":
    main()
