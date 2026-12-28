"""Что за компьютер и что на нём заработает. Показывают tropo pc и окно знакомства.

Чего узнать не удалось, про то так и говорим, без догадок.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from . import model
from .base import sh

CPUINFO = Path("/proc/cpuinfo")
UNKNOWN = "не удалось узнать"
MAKERS = {"10de": "NVIDIA", "1002": "AMD", "8086": "Intel"}
VIRTUAL = {"1af4", "1b36", "1234", "15ad", "80ee", "1414"}      # QEMU, VMware, VirtualBox, Hyper-V


def _gb(size: float) -> str:
    """Байты в гигабайтах, как их пишут на памяти и видеокартах."""
    return f"{size / 2**30:.1f}".replace(".", ",").removesuffix(",0") + " ГБ"


def _count(n: int, one: str, few: str, many: str) -> str:
    form = many if n % 100 in range(11, 15) else one if n % 10 == 1 else few if n % 10 in (2, 3, 4) else many
    return f"{n} {form}"


def _cpu() -> tuple[str, str]:
    try:
        text = CPUINFO.read_text(errors="replace")
    except OSError:
        return UNKNOWN, ""
    found = re.search(r"^model name[ \t]*:(.*)$", text, re.MULTILINE)
    # От «11th Gen Intel(R) Core(TM) i5-1135G7 @ 2.40GHz» человеку нужна только середина.
    name = re.sub(r"\((R|TM)\)|\d+th Gen|\d+-Core Processor|\bCPU(?= @)|@.*|w(ith|/) Radeon.*", " ", found[1] if found else "")
    name = " ".join(name.split())[:80]
    threads = len(re.findall(r"^processor\s*:", text, re.MULTILINE))
    cores = len(set(re.findall(r"^physical id\s*: (\d+)$.*?^core id\s*: (\d+)$", text, re.MULTILINE | re.DOTALL)))
    size = [_count(cores, "ядро", "ядра", "ядер")] if cores else []
    if threads != cores:
        size += [_count(threads, "поток", "потока", "потоков")] if threads else []
    return name if name.lower() not in ("", "unknown") else UNKNOWN, ", ".join(size)


def _gpu(vram: float) -> tuple[str, str]:
    r = sh("lspci", "-mm", "-nn", errors=False)
    if not r.ok:
        return UNKNOWN, ""
    cards = re.findall(r'^(\S+) "[^"]*\[03..\]" "([^"]*) \[(\w{4})\]" "([^"]*) \[\w{4}\]"', r.out, re.MULTILINE)
    if not cards:
        return "нет", ""
    if all(maker in VIRTUAL for _, _, maker, _ in cards):
        return "ненастоящая", "это виртуальная машина"
    names = []
    for _, firm, maker, chip in cards:
        inner = re.search(r"\[(.+)\]$", chip)       # «AD103 [GeForce RTX 4080]»: в скобках имя с коробки
        names.append(f"{MAKERS.get(maker, firm)} {'неизвестной модели' if chip == 'Device' else inner[1] if inner else chip}")
    if vram:
        more = f"своя память {_gb(vram * 1e9)}" + (" у самой большой" if len(cards) > 1 else "")
    elif all(maker == "8086" and slot.endswith("00:02.0") for slot, _, maker, _ in cards):
        more = "встроенная, своей памяти нет"
    else:
        more = f"сколько у неё памяти, {UNKNOWN}"
    return ", ".join(names), more


def _disk() -> tuple[str, str]:
    try:
        d = shutil.disk_usage("/")
    except OSError:
        return UNKNOWN, ""
    return f"{d.total / 1e9:.0f} ГБ", f"свободно {d.free / 1e9:.0f} ГБ"


def about() -> dict[str, list[dict]]:
    """parts: из чего собран компьютер, able: что на нём заработает."""
    ram, vram = model.memory_gb()
    memory = (_gb(ram * 1e6 * 1024), "столько видит система") if ram else (UNKNOWN, "")     # ram это килобайты / 1e6
    parts = [("cpu", "Процессор", *_cpu()), ("ram", "Память", *memory),
             ("gpu", "Видеокарта", *_gpu(vram)), ("disk", "Диск", *_disk())]
    best = model.pick(ram, vram)
    local = [f"Подойдёт {best['name']}, думает на {'видеокарте' if 'vram' in best else 'процессоре, поэтому не быстро'}."]
    good = best.get("repair", True)
    local.append("Годится и для разговора, и для починки." if good else "Хватит только на разговор, чинить поручи Codex.")
    offer = model.offer(best)
    if offer:
        local.append(f"Скачать нужно {offer}. Сама не скачается, только по твоему слову.")
    elif model.waiting():
        local.append("Она ещё скачивается, ждать не нужно.")
    return {"parts": [{"id": i, "name": name, "said": said, "more": more} for i, name, said, more in parts],
            "able": [{"id": "local", "name": "Местная нейросеть", "said": " ".join(local), "good": good, "offer": offer},
                     {"id": "codex", "name": "Codex по ключу", "good": True,
                      "said": "Работает на любом компьютере, где есть интернет. Умнее местной нейросети."}]}
