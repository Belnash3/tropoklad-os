"""Снимки системы: snapper для отдельных изменений, подмена подтома для полного отката.

Разметка диска (её делает tropo-install):

    @            /                система, её и снимаем
    @snapshots   /.snapshots      сами снимки
    @home, @log, @pkg, @models, @tropo   не откатываются: файлы человека, журналы,
                                  кэш пакетов, нейросети и память агента
"""

from __future__ import annotations

import ctypes
import os
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from .base import TropoError, sh, write_atomic

SNAPSHOTS = Path("/.snapshots")
SETTINGS = "/etc/"
REBUILT = {"/etc/ld.so.cache", "/etc/.updated", "/etc/adjtime"}     # система пишет их сама при каждом случае
TOP = Path("/run/tropo/top")
GRUB = Path("/boot/grub")
WAY = re.compile(r"# tropo: way back\n.*?# tropo: end\n", re.S)       # наш кусок в custom.cfg, остальное там человека
NEEDED = ("boot/grub/grub.cfg", "boot/vmlinuz-linux", "boot/initramfs-linux.img", "etc/fstab")   # без этого не загрузиться


def ready() -> bool:
    """Есть ли на чём делать снимки."""
    return sh("snapper", "-c", "root", "get-config").ok


def _create(*args: str, text: str) -> int:
    r = sh("snapper", "-c", "root", "create", "--print-number", "--cleanup-algorithm", "number",
           "--description", text[:100], *args, timeout=120)
    if not r.ok or not r.out.strip().isdigit():
        raise TropoError(f"Снимок не сделан, поэтому ничего не меняю. snapper ответил: {r.out.strip()}")
    return int(r.out)


def single(text: str) -> int:
    return _create("--type", "single", text=text)


def pre(text: str) -> int:
    return _create("--type", "pre", text=text)


def post(before: int, text: str) -> int:
    return _create("--type", "post", "--pre-number", str(before), text=text)


def exists(num: int) -> bool:
    return (SNAPSHOTS / str(num) / "snapshot").is_dir()


def following(num: int) -> int:
    """Первый снимок после num. Нет такого: 0, у snapper это система как она есть сейчас."""
    return min((n for s in listing() if (n := int(s["num"])) > num), default=0)


def settings_changed(before: int, after: int) -> set[str]:
    """Какие файлы в /etc изменились между снимками."""
    r = sh("snapper", "-c", "root", "status", f"{before}..{after}", timeout=600, errors=False)
    if not r.ok:
        raise TropoError(f"Не удалось сравнить снимки {before} и {after}. Отмену остановил, чтобы сохранить поздние правки.")
    paths = (line.partition(" ")[2].strip() for line in r.out.splitlines())
    return {p for p in paths if p.startswith(SETTINGS)} - REBUILT


def require_pair(before: int, after: int) -> None:
    for num in (before, after or before):
        if not exists(num):
            raise TropoError(f"Снимок {num} уже удалён по сроку. Поможет полный откат: tropo rollback")


def revert(before: int, after: int) -> None:
    """Вернуть файлы, изменённые между снимками. Действует сразу, без перезагрузки. after=0: всё, что изменилось до сих пор."""
    require_pair(before, after)
    r = sh("snapper", "-c", "root", "undochange", f"{before}..{after}", timeout=600)
    if not r.ok:
        raise TropoError(f"snapper не смог вернуть файлы: {r.out.strip()[-400:]}")


def listing() -> list[dict[str, str]]:
    r = sh("snapper", "-c", "root", "--csvout", "list", "--columns", "number,type,date,description")
    if not r.ok:
        return _notes()
    rows = []
    for line in r.out.splitlines()[1:]:
        part = line.split(",", 3)
        if len(part) == 4 and part[0].isdigit() and part[0] != "0":
            rows.append(dict(zip(("num", "type", "date", "text"), part, strict=True)))
    return rows


def _notes() -> list[dict[str, str]]:
    """Тот же список из записей рядом со снимками. Вошли в снимок из меню загрузки: корень там временный, snapper молчит."""
    rows = []
    with suppress(OSError):                     # не root: в /.snapshots не пустят
        for path in SNAPSHOTS.glob("[0-9]*/info.xml"):
            with suppress(OSError, ElementTree.ParseError, ValueError):     # один испорченный снимок остальных не прячет
                note = ElementTree.parse(path)
                at = datetime.fromisoformat(note.findtext("date", "")).replace(tzinfo=UTC).astimezone()
                rows.append({"num": str(int(path.parent.name)), "type": note.findtext("type", ""),
                             "date": f"{at:%Y-%m-%d %H:%M:%S}", "text": note.findtext("description", "")})
    return sorted(rows, key=lambda row: int(row["num"]))


def find_file(path: str) -> tuple[int, Path] | None:
    """Самый свежий снимок, где файл был другим. Так агент чинит испорченные настройки."""
    now = Path(path)
    current = now.read_bytes() if now.is_file() else None
    nums = sorted((int(p.name) for p in SNAPSHOTS.iterdir() if p.name.isdigit()), reverse=True)
    for num in nums:
        root = SNAPSHOTS / str(num) / "snapshot"
        old = root / path.lstrip("/")
        if old.is_symlink() or not old.is_file() or not old.resolve().is_relative_to(root.resolve()):
            continue
        if old.read_bytes() != current:
            return num, old
    return None


def booted() -> bool:
    """Загрузились в снимок из меню: корень временный, вернуть отсюда можно только всю систему целиком."""
    return sh("findmnt", "-no", "FSTYPE", "/").out.strip() == "overlay" and sh("findmnt", "-n", str(SNAPSHOTS)).ok


def device() -> str:
    """Раздел с системой. Спрашиваем у /.snapshots: при загрузке из снимка корень подменён."""
    r = sh("findmnt", "-no", "SOURCE", str(SNAPSHOTS))
    dev = re.sub(r"\[.*\]$", "", r.out.strip())
    if not r.ok or not dev.startswith("/dev/"):
        raise TropoError("Не нашёл раздел btrfs со снимками. Откат работает только в установленной системе.")
    return dev


def way_back(num: int) -> bool:
    """Положить в меню загрузки пункт, который сам вернёт систему в снимок num. Нужен на время большого обновления.

    Пока pacman меняет ядро, в /boot его нет: пропадёт питание, и обычный пункт не загрузится. Берём этот же пункт,
    но с ядром и корнем из снимка. False: меню непривычное, пункта не будет.
    """
    try:
        usual = re.search(r"^menuentry [^\n]*\{\n(.*?)^\}$", (GRUB / "grub.cfg").read_text(), re.M | re.S)
    except FileNotFoundError:
        return False
    root = f"@snapshots/{num}/snapshot"
    body, swapped = re.subn(r"\bsubvol=/?@(?=[\s,]|$)", f"subvol={root}", usual[1] if usual else "", flags=re.M)
    body = body.replace("/@/boot/", f"/{root}/boot/")
    files = re.findall(rf"/{root}/boot/(\S+)", body)
    if swapped != 1 or len(files) < 2 or not all((SNAPSHOTS / str(num) / "snapshot/boot" / f).is_file() for f in files):
        return False
    # Рабочий стол не запускаем: система вернётся за несколько секунд и перезагрузится.
    body = re.sub(r"^([ \t]*linux[ \t].*\S)[ \t]*$", rf"\1 systemd.unit=multi-user.target tropo.back={num}", body, flags=re.M)
    path = GRUB / "custom.cfg"
    own = WAY.sub("", path.read_text()) if path.exists() else ""
    write_atomic(path, f"{own}# tropo: way back\nmenuentry 'Вернуть систему до обновления' --id tropo-back {{\n{body}}}\n"
                       "set default=tropo-back\n# tropo: end\n")
    os.sync()                   # GRUB не читает журнал btrfs: одного fsync ему мало, нужна полная запись
    return True


def forget_way(root: Path = Path("/")) -> bool:
    """Убрать этот пункт. Не вышло: не страшно, при загрузке по нему увидим, что возвращать нечего, и уберём снова."""
    path = root / "boot/grub/custom.cfg"
    try:
        text = path.read_text()
        if (own := WAY.sub("", text)) == text:
            return True
        if own.strip():
            write_atomic(path, own)
        else:
            path.unlink()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    os.sync()
    return True


def came_back() -> int:
    """Номер снимка, если компьютер загрузился по этому пункту. Иначе 0."""
    found = re.search(r"\btropo\.back=(\d+)", Path("/proc/cmdline").read_text())
    return int(found[1]) if found and booted() else 0


@contextmanager
def _top() -> Iterator[Path]:
    """Раздел целиком, со всеми подтомами."""
    dev = device()
    TOP.mkdir(parents=True, exist_ok=True)
    m = sh("mount", "-t", "btrfs", "-o", "subvolid=5", dev, str(TOP))
    if not m.ok:
        raise TropoError(f"Не смог открыть раздел {dev}: {m.out.strip()}")
    try:
        yield TOP
    finally:
        sh("umount", str(TOP))


def forget_way_outside() -> bool:
    """То же из загруженного снимка: система сейчас лежит рядом."""
    with _top() as top:
        return forget_way(top / "@")


def swap(one: Path, two: Path) -> None:
    """Обменять имена одним действием ядра. Между двумя переименованиями пропажа питания оставила бы диск без @."""
    here, exchange = -100, 2                    # AT_FDCWD и RENAME_EXCHANGE
    if ctypes.CDLL(None, use_errno=True).renameat2(here, bytes(one), here, bytes(two), exchange):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def rollback(num: int) -> str:
    """Поставить снимок на место системы. Вступает в силу после перезагрузки.

    Нынешняя система не удаляется, а остаётся под именем @old-…: откат тоже можно отменить.
    Возвращает имя, под которым она сохранена.
    """
    if not exists(num):
        raise TropoError(f"Снимка {num} нет. Список: tropo snapshots")
    root = SNAPSHOTS / str(num) / "snapshot"
    if missing := [f for f in NEEDED if not (root / f).exists()]:
        raise TropoError(f"Снимок {num} не загрузится, в нём нет {', '.join(missing)}. Возьми другой: tropo snapshots")
    with _top() as top:
        old = f"@old-{time.strftime('%Y%m%d-%H%M%S')}"
        r = sh("btrfs", "subvolume", "snapshot", str(top / "@snapshots" / str(num) / "snapshot"), str(top / old))
        if not r.ok:
            raise TropoError(f"Не смог развернуть снимок: {r.out.strip()}")
        forget_way(top / old)   # снимок сделан посреди обновления: пункт меню в нём уже ни к чему
        # Меню загрузки пишет имя подтома, а у работающей системы оно сейчас сменится.
        sh("systemctl", "stop", "grub-btrfsd.service")
        try:
            swap(top / old, top / "@")
        except OSError as e:
            sh("btrfs", "subvolume", "delete", str(top / old))
            raise TropoError(f"Не смог поставить снимок на место системы: {e.strerror}. Всё осталось как было.") from e
    return old
