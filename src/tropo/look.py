"""Вид рабочего стола человека: тема, значки, обои.

Эти настройки лежат в домашней папке, а она в снимки не входит. Поэтому перед работой Codex
откладываем их отдельно и при отмене возвращаем. Ходим туда от имени самого человека.
"""

from __future__ import annotations

import pwd
import subprocess

from .base import LIB, STATE, TropoError, sh

SAVED = STATE / "looks"
FILES = ("kdeglobals", "kdedefaults", "plasmarc", "kcminputrc", "kwinrc", "ksplashrc", "gtkrc", "gtkrc-2.0", "xsettingsd",
         "gtk-3.0/settings.ini", "gtk-4.0/settings.ini", "plasma-org.kde.plasma.desktop-appletsrc")


def _tar(person: str, *args: str, data: bytes | None = None) -> bytes:
    conf = f"{pwd.getpwnam(person).pw_dir}/.config"
    p = subprocess.run(["runuser", "-u", person, "--", "tar", "-C", conf, *args], input=data, capture_output=True,
                       timeout=60, check=False)
    if p.returncode:
        action = "сохранить" if data is None else "вернуть"
        raise TropoError(f"Не удалось {action} настройки рабочего стола.")
    return p.stdout


def save(cid: int, person: str) -> None:
    if not person:
        return
    SAVED.mkdir(mode=0o700, parents=True, exist_ok=True)
    (SAVED / f"{cid}.tar").write_bytes(_tar(person, "--ignore-failed-read", "-cf", "-", *FILES))
    (SAVED / f"{cid}.who").write_text(person)


def restore(cid: int) -> None:
    """Вернуть вид, каким он был до изменения cid. Не откладывали, значит нечего и возвращать."""
    tar, who = SAVED / f"{cid}.tar", SAVED / f"{cid}.who"
    if not who.exists():
        return
    person = who.read_text()
    _tar(person, "-xf", "-", data=tar.read_bytes())
    for args in (("/KIconLoader", "org.kde.KIconLoader", "iconChanged", "i", "0"),
                 ("/KGlobalSettings", "org.kde.KGlobalSettings", "notifyChange", "ii", "0", "0")):
        sh(str(LIB / "as-person"), "busctl", "--user", "emit", *args, env={"TROPO_PERSON": person})
