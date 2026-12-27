"""Дополняем только настройки, которые пакет устанавливает в /etc/tropo."""

import json
import re
import tomllib
from urllib.parse import urlsplit

from . import base

FILES = ("agent.toml", "channels.txt", "club.url")


def settings(old, new):
    current, defaults = tomllib.loads(old), tomllib.loads(new)
    if not defaults or not all(isinstance(v, dict) for v in (*current.values(), *defaults.values())):
        raise ValueError
    base.validate_config(defaults, base.ETC / "agent.toml.pacnew")
    lines = old.splitlines(keepends=True)
    for section, options in defaults.items():
        existing = current.setdefault(section, {})
        missing = {key: value for key, value in options.items() if key not in existing}
        if not missing:
            continue
        header = re.compile(rf"\s*\[\s*{re.escape(section)}\s*\]\s*(?:#.*)?")
        at = next((i + 1 for i, line in enumerate(lines) if header.fullmatch(line.rstrip())), None)
        if at is None:
            lines.append(f"\n[{section}]\n")
            at = len(lines)
        elif not lines[at - 1].endswith("\n"):
            lines[at - 1] += "\n"
        lines[at:at] = [f"{k} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in missing.items()]
        existing.update(missing)
    result = "".join(lines)
    if tomllib.loads(result) != current:
        raise ValueError
    base.validate_config(current, base.ETC / "agent.toml")
    return result


def sources(name, text):
    rows = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        url = line.partition("#")[0].strip()
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or any(c.isspace() for c in url):
            raise ValueError
        if name == "club.url" and rows:
            raise ValueError
        rows[name if name == "club.url" else url] = line
    return rows


def prepare(name):
    if name not in FILES:
        raise ValueError
    path = base.ETC / name
    extra = base.ETC / (name + ".pacnew")
    if any(p.is_symlink() or not p.is_file() for p in (path, extra)):
        raise ValueError
    old, new = (p.read_bytes().decode() for p in (path, extra))
    if name == "agent.toml":
        result = settings(old, new)
    else:
        existing = sources(name, old)
        # Источник под решёткой человек убрал сам: обновление его не возвращает.
        off = {word for line in old.splitlines() if line.lstrip().startswith("#")
               for word in line.lstrip(" \t#").split()}
        added = [line for key, line in sources(name, new).items() if key not in existing and key not in off]
        result = old + ("\n" + "\n".join(added) + "\n" if added else "")
    return path, extra, old, result


def merge():
    from . import engine

    for name in FILES:
        if not (base.ETC / (name + ".pacnew")).exists():
            continue
        try:
            prepare(name)
            done = engine.apply([("merge_defaults", {"file": name})], "Обновление настроек",
                                "Добавить новые настройки из пакета", "Тропо")
            if done.ok:
                continue
        except (base.TropoError, OSError, ValueError, TypeError, RecursionError):
            pass
        message = f"Не удалось обновить {name}. Проверь {name} и {name}.pacnew в /etc/tropo."
        print(message, flush=True)
        base.sh(str(base.LIB / "as-person"), str(base.LIB / "notify"), message)
