"""Приколюшки: готовые улучшения системы из файлов .toml.

Агент по одной в день предлагает или ставит их сам. Каждая проходит тот же путь, что и любое
изменение: снимок, проверка, откат. Новую приколюшку может прислать любой подписчик.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import engine, journal
from .actions import ALL, UPDATE, Refused, describe
from .base import ETC, SHARE, TropoError, sh

# Приколюшку читают и принимают люди, поэтому ей можно больше, чем нейросети, но не команды.
ALLOWED = {"install_package", "enable_unit", "write_config"}


@dataclass(frozen=True)
class Tweak:
    name: str
    title: str
    why: str
    author: str
    order: int
    steps: tuple[engine.Step, ...]

    def present(self) -> bool:
        """Уже стоит, хоть бы и без нашей помощи."""
        for name, args in self.steps:
            if name == "install_package" and not sh("pacman", "-Q", args["package"]).ok:
                return False
            if name == "enable_unit" and not sh("systemctl", "is-enabled", args["unit"]).ok:
                return False
            if name == "write_config":
                p = Path(args["path"])
                if not p.is_file() or p.read_text(errors="replace").strip() != args["content"].strip():
                    return False
        return True


def parse(path: Path) -> Tweak:
    """Прочитать и проверить файл. Ошибка говорит, что исправить."""
    try:
        d = tomllib.loads(path.read_text())
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise TropoError(f"{path.name}: {e}") from e
    for key in ("title", "why", "step"):
        if not d.get(key):
            raise TropoError(f"{path.name}: нет {key}")
    if extra := set(d) - {"title", "why", "author", "order", "step"}:
        raise TropoError(f"{path.name}: лишнее {', '.join(sorted(extra))}")
    steps = []
    for i, s in enumerate(d["step"], 1):
        s = dict(s)
        act = str(s.pop("action", ""))
        if act and act not in ALL:
            raise TropoError(f"{path.name}: шаг {i}. {UPDATE}")
        if act not in ALLOWED:
            raise TropoError(f"{path.name}: шаг {i}: action бывает {', '.join(sorted(ALLOWED))}")
        need = {p for p in ALL[act].params if not (act == "write_config" and p == "unit")}
        if need - set(s) or set(s) - set(ALL[act].params):
            raise TropoError(f"{path.name}: шаг {i}: для {act} нужны {', '.join(ALL[act].params)}")
        steps.append((act, {k: str(v) for k, v in s.items()}))
    return Tweak(path.stem, str(d["title"]), str(d["why"]), str(d.get("author", "")), int(d.get("order", 100)), tuple(steps))


def load() -> list[Tweak]:
    files = {p.stem: p for base in (SHARE, ETC) for p in sorted((base / "tweaks").glob("*.toml"))}
    return [parse(files[k]) for k in sorted(files)]


def find(name: str) -> Tweak:
    for t in load():
        if t.name == name:
            return t
    raise TropoError(f"Приколюшки {name} нет. Список: tropo tweaks")


def apply(t: Tweak, by: str) -> engine.Outcome:
    """Все шаги разом, с одним откатом на всех."""
    try:
        done = engine.apply(list(t.steps), f"приколюшка: {t.title}", t.why, by)
    except Refused as e:
        raise TropoError(f"{t.name}: {e}") from e
    journal.set_tweak(t.name, "done" if done.ok else "failed", done.id)
    return done


def pending() -> list[Tweak]:
    """Что ещё не стоит и от чего человек не отказался, нужное вперёд."""
    known = journal.tweak_status()
    return sorted((t for t in load() if t.name not in known and not t.present()), key=lambda t: (t.order, t.name))


def text(t: Tweak) -> str:
    return "; ".join(describe(n, a) for n, a in t.steps)
