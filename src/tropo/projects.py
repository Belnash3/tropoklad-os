"""Проекты канала: tropo get имя скачивает исходники и собирает у тебя в домашней папке.

Рецепты лежат в src/share/projects и содержат команды, поэтому их пишут и проверяют люди.
Агенту эта команда недоступна.
"""

from __future__ import annotations

import os
import re
import subprocess
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .base import SHARE, TropoError, sh

HOME_DIR = "tropoklad"


@dataclass(frozen=True)
class Project:
    name: str
    title: str
    why: str
    repo: str
    packages: tuple[str, ...]
    build: tuple[str, ...]
    next: str

    @property
    def path(self) -> Path:
        return Path.home() / HOME_DIR / self.name


def parse(path: Path) -> Project:
    d = tomllib.loads(path.read_text())
    if missing := {"title", "why", "repo", "packages", "build", "next"} - set(d):
        raise TropoError(f"{path.name}: нет {', '.join(sorted(missing))}")
    if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+", d["repo"]):
        raise TropoError(f"{path.name}: repo должен быть адресом https://github.com/…")
    return Project(path.stem, d["title"], d["why"], d["repo"], tuple(d["packages"]), tuple(d["build"]), d["next"].strip())


def load() -> list[Project]:
    return [parse(p) for p in sorted((SHARE / "projects").glob("*.toml"))]


def find(name: str) -> Project:
    for p in load():
        if p.name == name:
            return p
    raise TropoError(f"Проекта {name} нет. Список: tropo get")


def plan(p: Project) -> list[list[str]]:
    """Команды по порядку. Второй запуск обновляет то, что уже стоит."""
    need = [x for x in p.packages if not sh("pacman", "-Q", x).ok]
    steps = [["sudo", "pacman", "-S", "--needed", *need]] if need else []
    if (p.path / ".git").is_dir():
        steps.append(["git", "-C", str(p.path), "pull", "--ff-only"])
    elif p.path.exists():
        raise TropoError(f"Папка {p.path} уже занята чем-то другим.")
    else:
        steps.append(["git", "clone", "--depth", "1", p.repo, str(p.path)])
    return steps + [["bash", "-c", line] for line in p.build]


def install(p: Project, tell: Callable[[str], None]) -> None:
    if os.geteuid() == 0:
        raise TropoError("Проекты ставятся в твою домашнюю папку, поэтому без sudo.")
    p.path.parent.mkdir(exist_ok=True)
    for cmd in plan(p):
        tell(f"$ {cmd[2] if cmd[0] == 'bash' else ' '.join(cmd)}")
        where = p.path if p.path.is_dir() else p.path.parent
        if subprocess.run(cmd, cwd=where, check=False).returncode != 0:
            raise TropoError("Не вышло, остановился на этой команде. Запусти ещё раз, продолжу с неё.")
