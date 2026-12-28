"""Системные ключи Codex и клуба. Для окна снаружи оставляем только состояние подключения."""

import fcntl
import os
from contextlib import contextmanager
from pathlib import Path

from .base import ETC, STATE, write_atomic

HOME = STATE / "keys"
LOCAL = ".config/tropo/gate.key"
WARNING = ("Если ключ попал в старые снимки, он останется там до их удаления. "
           "Номера: tropo snapshots. Удалить сейчас: sudo snapper -c root delete НОМЕР.")


def secret(path: Path, text: str) -> None:
    """Даже временный файл с самого начала доступен только владельцу."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tropo")
    tmp.unlink(missing_ok=True)
    try:
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def _directory(path: Path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


def _status(path: Path) -> Path:
    return STATE / f"{path.name}.status"


def connected(path: Path) -> bool:
    if os.geteuid() == 0:
        return path.is_file()
    try:
        return _status(path).read_text() == "on"
    except FileNotFoundError:
        return False


def _commit(path: Path, directory: int) -> None:
    # Сначала закрепляем ключ, затем метку переноса, только потом убираем исходник.
    os.fsync(directory)
    with _directory(STATE) as state:
        write_atomic(_status(path), "on" if path.exists() else "off")
        os.fsync(state)
    (ETC / path.name).unlink(missing_ok=True)
    (ETC / f".{path.name}.tropo").unlink(missing_ok=True)


def save(path: Path, text: str | None) -> None:
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _directory(HOME) as directory:
        if text is None:
            path.unlink(missing_ok=True)
            path.with_name(f".{path.name}.tropo").unlink(missing_ok=True)
        else:
            secret(path, text)
        _commit(path, directory)


def migrate() -> None:
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    HOME.chmod(0o700)
    with _directory(HOME) as directory:
        for name in ("codex.env", "club.key"):
            old, path = ETC / name, HOME / name
            # Откат мог вернуть старый файл даже после отключения.
            if old.is_file() and not path.exists() and not _status(path).exists():
                secret(path, old.read_text())
            _commit(path, directory)
