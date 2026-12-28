"""Перенос с Windows. Только подключение выполняется с правами администратора."""

import errno
import hashlib
import html
import io
import json
import os
import pwd
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, closing, contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

from .base import TropoError, sh
from .pc import _count

SECTIONS = {"Documents": "Документы", "Pictures": "Картинки", "Videos": "Видео", "Music": "Музыка",
            "Desktop": "Рабочий стол", "Downloads": "Загрузки"}
BROWSERS = {
    "Chrome": "Local/Google/Chrome/User Data",
    "Edge": "Local/Microsoft/Edge/User Data",
    "Яндекс": "Local/Yandex/YandexBrowser/User Data",
    "Opera": "Roaming/Opera Software/Opera Stable",
    "Opera GX": "Roaming/Opera Software/Opera GX Stable",
    "Brave": "Local/BraveSoftware/Brave-Browser/User Data",
    "Firefox": "Roaming/Mozilla/Firefox/Profiles",
}
NOTICE = ("Проверь общие папки и файлы вне своего профиля до удаления Windows. "
          "Из AppData беру только закладки и папки писем Thunderbird. Проверь сохранения игр в AppData. "
          "Пароли и историю браузеров не переношу.")
OTHER = "Другие папки"
# OFFLINE и RECALL_ON_DATA_ACCESS: файл только в облаке. Linux прочёл бы вместо него нули.
# Отметка повторного разбора (0x400) стоит в OneDrive и у файлов, которые целиком на диске: по ней не судим.
CLOUD, RECALL_ON_OPEN, HIDDEN, ENCRYPTED = 0x401000, 0x40000, 0x6, 0x4000
SLEEP = "Полностью выключи Windows, удерживая Shift при завершении работы, и попробуй снова."
FAILED = "Не удалось открыть диск только для чтения. " + SLEEP
REFUSED = "Без пароля диск Windows не открыть."
RESERVE = 10 * 10**9
CHUNK = 1024 * 1024
NTFS = ContextVar("ntfs", default=False)


def disks():
    result = sh("lsblk", "--json", "--list", "--paths", "--bytes", "-o",
                "NAME,TYPE,FSTYPE,MOUNTPOINTS,SIZE,LABEL,MODEL,PKNAME", errors=False)
    if not result.ok:
        raise TropoError("Не удалось получить список дисков.")
    rows = json.loads(result.out)["blockdevices"]
    models = {row["name"]: row.get("model") for row in rows}
    for row in rows:
        row["model"] = row.get("model") or models.get(row.get("pkname"))
        if row["type"] in ("part", "disk") and (row["fstype"] or "").lower() in ("ntfs", "ntfs3", "bitlocker"):
            yield row


def likely():
    """Похоже ли, что рядом есть диск Windows. Без пароля и без подключения: у служебных разделов размер меньше."""
    return any(row["size"] > 15 * 10**9 for row in disks())


def tell_apart(sections):
    """Два диска с Windows, и на обоих Вера: в списке нужен сам диск, иначе строки одинаковые."""
    nodes = {section.node for section in sections}
    if len(nodes) < 2:
        return
    names = {row["name"]: ", ".join(filter(None, (row.get("label"), row["model"], f"{row['size'] / 1e9:.0f} ГБ")))
             for row in disks() if row["name"] in nodes}
    for section in sections:
        name = names.get(section.node)
        twin = list(names.values()).count(name) != 1
        section.disk = ", ".join(filter(None, (name, Path(section.node).name if twin else "")))


def mount_helper():
    uid = int(os.environ.get("PKEXEC_UID", "0"))
    if os.geteuid() or uid < 1000:
        raise TropoError(FAILED)
    for name in (signal.SIGINT, signal.SIGHUP):             # закрыли терминал: сначала отключаем диск, потом выходим
        signal.signal(name, signal.SIG_IGN)
    opened = {}
    with ExitStack() as cleanup:
        for row in disks():
            if row["fstype"].lower() not in ("ntfs", "ntfs3") or any(row["mountpoints"] or []):
                continue
            # Даже если драйвер захочет восстановить журнал, запись запрещена на уровне устройства.
            node = row["name"]
            loop = sh("losetup", "--find", "--show", "--read-only", "--", node, errors=False)
            if not loop.ok or not re.fullmatch(r"/dev/loop[0-9]+", loop.out.strip()):
                continue
            cleanup.callback(sh, "losetup", "--detach", loop.out.strip())
            folder = Path(tempfile.mkdtemp(dir="/run", prefix="tropo-move-"))
            cleanup.callback(folder.rmdir)
            opts = f"ro,noexec,nodev,nosuid,noatime,uid={uid},dmask=0077,fmask=0177"
            if sh("mount", "-i", "-t", "ntfs3", "-o", opts, loop.out.strip(), str(folder)).ok:
                cleanup.callback(sh, "umount", "-l", str(folder))
                opened[node] = str(folder)
        print(json.dumps(opened), flush=True)
        sys.stdin.read(1)  # EOF и при аварийном завершении клиента


@contextmanager
def mounted(issues, outputs=()):
    roots = {}
    pending = []
    destinations = {p.stat().st_dev for p in outputs}
    for row in disks():
        node = row["name"]
        for point in filter(None, row.get("mountpoints") or []):
            if destinations and Path(point).stat().st_dev in destinations:
                raise TropoError("Папка для записи находится на диске Windows. Перенос остановлен.")
        if row["fstype"].lower() == "bitlocker":
            issues.append(f"{node} защищён BitLocker. Сначала расшифруй диск в Windows.")
        elif points := list(filter(None, row["mountpoints"] or [])):
            try:
                readonly = all(os.statvfs(p).f_flag & os.ST_RDONLY for p in points)
            except OSError:
                issues.append(f"{node}: {FAILED}")
                continue
            if readonly:
                roots[node] = points[0]
            else:
                issues.append(f"{node} открыт для записи. Отключи его в файловом менеджере и повтори.")
        else:
            pending.append(node)
    with ExitStack() as stack:
        if pending:
            proc = stack.enter_context(subprocess.Popen(
                ["pkexec", "/usr/bin/tropo", "move", "--mount"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True))
            opened = json.loads(proc.stdout.readline() or "{}")
            if not opened:
                with suppress(subprocess.TimeoutExpired):
                    proc.wait(2)
            refused = not opened and proc.poll() in (126, 127)      # человек закрыл окно с паролем
            if refused:
                issues.append(REFUSED)
            for node in pending:
                if node in opened:
                    roots[node] = opened[node]
                elif refused:
                    continue
                else:
                    issues.append(f"{node}: {FAILED}")
        checked = {}
        for node, path in roots.items():
            try:
                fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                stack.callback(os.close, fd)
                if os.fstatvfs(fd).f_flag & os.ST_RDONLY:
                    try:
                        if len(os.getxattr(fd, "system.ntfs_attrib")) != 4:
                            raise OSError
                    except OSError:
                        issues.append(f"{node}: не видны атрибуты NTFS. Не могу отличить облачные файлы.")
                        continue
                    checked[node] = Path(f"/proc/self/fd/{fd}")
                    continue
            except OSError:
                pass
            issues.append(f"{node}: {FAILED}")
        stack.callback(NTFS.reset, NTFS.set(True))
        yield checked


@contextmanager
def directory(root, relative, create=False, *, destination=False):
    """Покомпонентно, без ссылок и ограничения на суммарную длину пути."""
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    # Дескриптор держит именно проверенный том, даже если точку подключения заменили.
    pinned = not (destination or create) and root.parent == Path("/proc/self/fd")
    fd = os.dup(int(root.name)) if pinned else os.open(root, flags)
    try:
        if pinned and not os.fstatvfs(fd).f_flag & os.ST_RDONLY:
            raise OSError
        device = os.fstat(fd).st_dev
        for name in relative.parts:
            if name in ("..", "/"):
                raise OSError
            if create:
                with suppress(FileExistsError):
                    os.mkdir(name, 0o700, dir_fd=fd)
                    os.fsync(fd)
            child = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            if os.fstat(fd).st_dev != device:
                raise OSError
        yield Path(f"/proc/self/fd/{fd}")
    finally:
        os.close(fd)


def attributes(path):
    try:
        data = os.getxattr(path, "system.ntfs_attrib", follow_symlinks=False)
        if len(data) != 4:
            raise OSError
        return int.from_bytes(data, sys.byteorder)
    except OSError as error:
        if NTFS.get() or error.errno not in (errno.ENODATA, errno.ENOTSUP, errno.EINVAL):
            raise
        return 0


def readable(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not info.st_mode & 0o444:
        raise OSError
    return os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")


def known(parent, name):
    """Имена системных папок Windows могут отличаться регистром."""
    matches = [p for p in parent.iterdir() if p.name.casefold() == name.casefold()]
    if len(matches) > 1:
        raise OSError("Неоднозначное имя")
    return matches[0] if matches else parent / name


def known_folder(root, base, relative):
    for part in Path(relative).parts:
        with directory(root, base) as parent:
            base /= known(parent, part).name
    return base


def windows(root):
    for name in ("Windows", "Users"):
        path = known(root, name)
        try:
            if not stat.S_ISDIR(path.lstat().st_mode):
                return False
        except FileNotFoundError:
            return False
    for path in root.iterdir():
        if path.name.lower() == "hiberfil.sys":
            with readable(path) as stream:
                # Нули и wake Windows оставляет, когда проснулась и сон ей больше не нужен.
                if stream.read(4).lower() not in (bytes(4), b"wake"):
                    raise TropoError("Возможно, Windows в спящем режиме. " + SLEEP)
    return True


@dataclass
class Section:
    node: str
    root: Path
    user: str
    title: str
    files: list = field(default_factory=list)
    bad: list = field(default_factory=list)
    cloud: list = field(default_factory=list)
    browsers: list = field(default_factory=list)
    disk: str = ""
    skipped: list = field(default_factory=list)
    pending: set = field(default_factory=set)
    versions: dict = field(default_factory=dict)

    def add(self, source, target, info):
        self.files.append((source, target, info.st_size))
        self.versions[source] = version(info)

    def summary(self):
        size = sum(row[2] for row in self.files)
        key = hashlib.sha256(os.fsencode(f"{self.node}/{self.user}/{self.title}")).hexdigest()
        detail = ", ".join(self.browsers) or f"{_count(len(self.files), 'файл', 'файла', 'файлов')}, {volume(size)}"
        disk = f" ({self.disk})" if self.disk else ""
        return {"id": key, "text": f"{self.user}, {self.title.lower()}{disk}: {detail}"}


def volume(size):
    return f"{size / 1e9:.1f} ГБ".replace(".", ",") if size >= 1e8 else f"{size / 1e6:.0f} МБ" if size >= 1e6 else "меньше 1 МБ"


def cloudy(flags, info):
    return bool(flags & CLOUD or (flags & RECALL_ON_OPEN and info.st_size > 4096 and not info.st_blocks))


def blocked(section, source, path, info, *, personal=False):
    if source.name.casefold() in ("desktop.ini", "thumbs.db"):
        return True
    if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        section.skipped.append(source)
        return True
    flags = attributes(path)
    hidden = personal and (source.name.startswith(".") or flags & HIDDEN) and source.name.casefold() != "appdata"
    if cloudy(flags, info):
        section.cloud.append(source)
    elif hidden or source.suffix.casefold() == ".lnk":
        section.skipped.append(source)
    elif flags & ENCRYPTED or not info.st_mode & 0o444:
        section.bad.append(source)
    else:
        return False
    return True


def entries(section, folder, tick, *, personal=False, optional=False):
    """Ошибка одного имени не должна скрывать соседние файлы."""
    try:
        with directory(section.root, folder) as parent, os.scandir(parent) as items:
            for item in items:
                tick()
                path = parent / item.name
                source = folder / item.name
                try:
                    info = path.lstat()
                    if not blocked(section, source, path, info, personal=personal):
                        yield source, info
                except OSError:
                    section.bad.append(source)
    except FileNotFoundError:
        if not optional:
            section.bad.append(folder)
    except OSError:
        section.bad.append(folder)


def collect(section, start, prefix, tick):
    todo = [(start, prefix)]
    while todo:
        folder, target = todo.pop()
        for source, info in entries(section, folder, tick):
            dest = target / source.name
            if stat.S_ISDIR(info.st_mode):
                todo.append((source, dest))
            else:
                section.add(source, dest, info)


def profiles(section, base, tick):
    for browser, relative in BROWSERS.items():
        folder = base / "AppData" / relative
        filename = "places.sqlite" if browser == "Firefox" else "Bookmarks"
        try:
            folder = known_folder(section.root, base, Path("AppData") / relative)
            with directory(section.root, folder) as parent:
                names = []
                for path in parent.iterdir():
                    tick()
                    try:
                        info = path.lstat()
                        if ((stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode))
                                and not blocked(section, folder / path.name, path, info)):
                            names.append(path.name)
                    except OSError:
                        section.bad.append(folder / path.name)
        except FileNotFoundError:
            continue
        except OSError:
            section.bad.append(folder)
            continue
        for name in ["", *sorted(names)]:
            source = folder / name / filename
            try:
                with directory(section.root, source.parent) as parent:
                    path = known(parent, filename)
                    source = source.with_name(path.name)
                    info = path.lstat()
                    if blocked(section, source, path, info):
                        continue
                    if not stat.S_ISREG(info.st_mode):
                        section.bad.append(source)
                        continue
                    section.add(source, browser, info)
                    if browser not in section.browsers:
                        section.browsers.append(browser)
                    if browser == "Firefox":
                        with suppress(FileNotFoundError):
                            if known(parent, "places.sqlite-wal").lstat().st_size:
                                section.skipped.append(source.with_name("places.sqlite-wal"))
            except FileNotFoundError:
                continue
            except OSError:
                section.bad.append(source)


def thunderbird(section, base, tick):
    folder = base / "AppData/Roaming/Thunderbird/Profiles"
    try:
        folder = known_folder(section.root, base, folder.relative_to(base))
    except FileNotFoundError:
        return
    except OSError:
        section.bad.append(folder)
        return
    for profile, info in entries(section, folder, tick, optional=True):
        if stat.S_ISDIR(info.st_mode):
            for source, child in entries(section, profile, tick):
                if source.name.casefold() in ("mail", "imapmail", "news") and stat.S_ISDIR(child.st_mode):
                    collect(section, source, Path(profile.name) / source.name, tick)


def scan(root, node, tick=lambda: None):
    users = Path(known(root, "Users").name)
    problems = Section(node, root, "Windows", "Папка Users")
    people = []
    for source, info in entries(problems, users, tick):
        if source.name.casefold() in ("default", "default user", "all users", "defaultuser0"):
            continue
        (people if stat.S_ISDIR(info.st_mode) else problems.skipped).append(source)
    problems.skipped = [x for x in problems.skipped if x.name.casefold() not in ("default user", "all users")]
    if problems.bad or problems.cloud or problems.skipped:
        yield problems
    for base in sorted(people):
        user = base.name
        sections = {title: Section(node, root, user, title) for title in (*SECTIONS.values(), OTHER)}
        other = sections[OTHER]
        locations = [(base, Path())]
        for folder, prefix in locations:
            for source, info in entries(other, folder, tick, personal=True):
                name = source.name
                if folder == base and name.casefold() == "appdata" and stat.S_ISDIR(info.st_mode):
                    continue
                if stat.S_ISREG(info.st_mode):
                    other.add(source, prefix / name, info)
                elif folder == base and (name == "OneDrive" or name.startswith("OneDrive - ")):
                    locations.append((source, Path(name)))
                else:
                    title = next((v for k, v in SECTIONS.items() if name.casefold() in (k.casefold(), v.casefold())),
                                 "Картинки" if name.casefold() == "изображения" else name)
                    if title in SECTIONS.values():
                        collect(sections[title], source, prefix, tick)
                    else:
                        collect(other, source, prefix / name, tick)
        yield from sections.values()
        links = Section(node, root, user, "Закладки")
        profiles(links, base, tick)
        yield links
        mail = Section(node, root, user, "Почта Thunderbird")
        thunderbird(mail, base, tick)
        yield mail


def firefox(data, tick):
    if not data.startswith(b"SQLite format 3\0"):
        raise ValueError
    # Копия в памяти. Отключаем WAL в её заголовке, исходную БД SQLite не открывает.
    with closing(sqlite3.connect(":memory:")) as db:
        header = b"\x01\x01"
        db.deserialize(data if data[18:20] == header else b"".join((data[:18], header, memoryview(data)[20:])))
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.set_progress_handler(lambda: tick() or 0, 10000)
        rows = db.execute("SELECT b.id, b.parent, b.type, b.title, p.url FROM moz_bookmarks b "
                          "LEFT JOIN moz_places p ON b.fk=p.id WHERE b.type IN (1, 2) ORDER BY b.parent, b.position").fetchall()
    inside = {}
    for number, parent, kind, title, url in rows:
        inside.setdefault(parent, []).append((number, kind, title, url))
    names = {"menu": "Меню закладок", "toolbar": "Панель закладок", "unfiled": "Другие закладки", "mobile": "С телефона"}

    def branch(parent, top=False):
        return [(names.get(title, title) if top else title, branch(number) if kind == 2 else url)
                for number, kind, title, url in inside.pop(parent, ()) if not (top and title == "tags")]

    root = next((row[0] for row in inside.get(0, ())), None)
    return branch(root, True)


def chromium(data):
    def branch(node):
        return node.get("name"), node["url"] if "url" in node else [branch(x) for x in node.get("children", [])]

    return [branch(node) for node in json.loads(data)["roots"].values()]


def page(nodes, tick, omitted=None):
    """Дерево закладок строками HTML и число ссылок в нём. Пустые папки не пишем."""
    lines, count = [], 0
    for title, what in nodes:
        tick()
        if isinstance(what, list):
            inner, n = page(what, tick, omitted)
            if n:
                lines += [f"<DT><H3>{html.escape(str(title or 'Папка'))}</H3>", "<DL><p>", *inner, "</DL><p>"]
                count += n
        elif isinstance(what, str) and what.lower().startswith(("https://", "http://", "ftp://")):
            lines.append(f'<DT><A HREF="{html.escape(what)}">{html.escape(str(title or what))}</A>')
            count += 1
        elif omitted is not None:
            omitted.append(str(title or "Без названия"))
    return lines, count


def bookmarks(section, tick):
    lines, count = [], 0
    for source, browser, size in section.files:
        try:
            with content(section.root, source, section.versions.get(source)) as stream:
                data = stream.read(size)
                if len(data) != size or stream.read(1):
                    raise OSError
            tree = firefox(data, tick) if browser == "Firefox" else chromium(data)
            omitted = []
            inner, n = page([(f"{browser} — {source.parent.name}", tree)], tick, omitted)
            for name in omitted:
                section.skipped.append(f"{source} — закладка «{name}»")
        except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError, sqlite3.Error, MemoryError):
            section.bad.append(source)
        else:
            lines += inner
            count += n
    head = ["<!DOCTYPE NETSCAPE-Bookmark-file-1>", '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
            "<TITLE>Закладки</TITLE>", "<H1>Закладки</H1>", "<DL><p>"]
    return "\n".join([*head, *lines, "</DL><p>", ""]).encode(errors="replace") if count else b""


def version(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def content(root, source, expected=None):
    if isinstance(source, bytes):
        yield io.BytesIO(source)
    else:
        with directory(root, source.parent) as parent, readable(parent / source.name) as stream:
            info = os.fstat(stream.fileno())
            flags = attributes(parent / source.name)
            if cloudy(flags, info) or flags & ENCRYPTED:
                raise OSError
            before = version(info)
            if expected is not None and before != expected:
                raise OSError
            yield stream
            if version(os.fstat(stream.fileno())) != before:
                raise OSError


def fit(name, number=1):
    """Сохраняем границы символов и оставляем место для номера и расширения."""
    raw = os.fsencode(name)
    if len(raw) <= 255 and number == 1:
        return name
    suffix = Path(name).suffix
    if len(os.fsencode(suffix)) > 64:
        suffix = ""
    marker = f" ({number})" if number > 1 else ""
    if len(raw) > 255:
        marker = "-" + hashlib.sha256(raw).hexdigest()[:12] + marker
    tail = marker + suffix
    stem = os.fsencode(name.removesuffix(suffix))
    return stem[:255 - len(os.fsencode(tail))].decode(errors="ignore") + tail


def available(home, dest, root, source, size, tick, expected=None, claimed=None):
    """Возвращает свободное имя или путь уже готовой точной копии."""
    with ExitStack() as stack:
        try:
            parent = stack.enter_context(directory(home, dest.parent, destination=True))
        except FileNotFoundError:
            return dest.with_name(fit(dest.name)), False
        candidate = dest.with_name(fit(dest.name))
        number = 1
        while True:
            path = parent / candidate.name
            try:
                info = path.lstat()
            except FileNotFoundError:
                return candidate, False
            if (stat.S_ISREG(info.st_mode) and info.st_mode & 0o444 and info.st_size == size and info.st_nlink == 1
                    and (claimed is None or info.st_ino not in claimed)):
                with readable(path) as previous, content(root, source, expected) as original:
                    compared = 0
                    while True:
                        tick()
                        chunk = original.read(CHUNK)
                        if previous.read(CHUNK) != chunk:
                            break
                        compared += len(chunk)
                        if not chunk:
                            if compared != size:
                                raise OSError
                            if claimed is not None:
                                claimed.add(info.st_ino)
                            return candidate, True
            number += 1
            candidate = dest.with_name(fit(dest.name, number))


def space(home, needed):
    if shutil.disk_usage(home).free < RESERVE + needed:
        raise TropoError("Не хватает места. Освободи место, чтобы после переноса осталось хотя бы 10 ГБ.")


def save(home, dest, root, source, size, advance, *, reserve=True, expected=None):
    # Файл без имени: оборвись копирование как угодно, вплоть до выключения, обрубка в папке не будет.
    with (directory(home, dest.parent, True) as folder, content(root, source, expected) as stream,
          os.fdopen(os.open(folder, os.O_TMPFILE | os.O_RDWR, 0o600), "w+b") as tmp):
        before = os.fstat(stream.fileno()) if not isinstance(source, bytes) else None
        digest = hashlib.sha256()
        copied = 0
        while chunk := stream.read(CHUNK):
            if tmp.write(chunk) != len(chunk):
                raise OSError
            digest.update(chunk)
            copied += len(chunk)
            advance(len(chunk))
        if copied != size:
            raise OSError
        tmp.flush()
        tmp.seek(0)
        check = hashlib.sha256()
        while chunk := tmp.read(CHUNK):
            advance(0)
            check.update(chunk)
        if check.digest() != digest.digest():
            raise OSError
        if before:
            if version(os.fstat(stream.fileno())) != version(before):
                raise OSError
            os.utime(tmp.fileno(), ns=(before.st_atime_ns, before.st_mtime_ns))
        os.fsync(tmp.fileno())
        if reserve:
            space(home, 0)
        os.link(f"/proc/self/fd/{tmp.fileno()}", dest.name, dst_dir_fd=int(folder.name), follow_symlinks=True)
        os.fsync(int(folder.name))
        return os.fstat(tmp.fileno()).st_ino


def check_home(sections, home):
    target = home.resolve(strict=True)
    for root in {s.root for s in sections}:
        if target.is_relative_to(root.resolve()):
            raise TropoError("Нельзя писать в папку Windows.")


def transfer(sections, home, tick=lambda: None, progress=lambda _: None):
    check_home(sections, home)
    todo = []
    reports = []
    claimed = set()  # Два разных исходника не должны делить одну копию.
    for section in sections:
        section.pending = {source for source, _, _ in section.files}

    for section in sections:
        base = Path("Из Windows") / fit(section.user) / section.title
        entries = section.files
        if section.browsers:
            data = bookmarks(section, tick)
            if not data:
                section.pending.clear()
            entries = [(data, Path("Закладки.html"), len(data))] if data else []
        for source, relative, size in entries:
            tick()
            relative = Path(*(fit(part) for part in relative.parts))
            try:
                dest, done = available(home, base / relative, section.root, source, size, tick,
                                       section.versions.get(source), claimed)
                if done:
                    if section.browsers:
                        section.pending.clear()
                        reports.append(dest)
                    else:
                        section.pending.discard(source)
                else:
                    todo.append((section, source, base / relative, size))
            except OSError:
                if section.browsers:
                    section.bad.extend(section.pending)
                    section.pending.clear()
                else:
                    section.bad.append(source)
                    section.pending.discard(source)
    total = sum(row[3] for row in todo)
    if todo:
        block = os.statvfs(home).f_frsize or 4096
        space(home, sum((row[3] + block - 1) // block * block for row in todo))
    copied = index = count = last = 0

    def advance(amount):
        nonlocal copied, last
        tick()
        copied += amount
        if time.monotonic() - last >= 0.4:
            last = time.monotonic()
            progress(f"Копирую: файл {index} из {len(todo)}, {volume(copied)} из {volume(total)}")

    for section, source, target, size in todo:
        index += 1
        advance(0)
        try:
            dest, done = available(home, target, section.root, source, size, tick, section.versions.get(source), claimed)
            if not done:
                claimed.add(save(home, dest, section.root, source, size, advance,
                                 expected=section.versions.get(source)))
                count += 1
            if section.browsers:
                reports.append(dest)
        except OSError as error:
            if error.errno in (errno.ENOSPC, errno.EDQUOT):
                raise TropoError("Закончилось место. Освободи место и повтори перенос.") from None
            section.bad.extend(section.pending if section.browsers else [source])
        if section.browsers:
            section.pending.clear()
        else:
            section.pending.discard(source)
    messages = [f"Скопировал: {_count(count, 'файл', 'файла', 'файлов')}. Папка для копий — «Из Windows»."]
    if any(s.title == "Почта Thunderbird" and s.files for s in sections):
        messages.append("Проверь файлы в папке «Почта Thunderbird» и письма на сервере.")
    for path in dict.fromkeys(reports):
        messages.append(f"Закладки: в браузере выбери импорт из файла HTML и открой ~/{path}")
    return messages


REPORT = Path("Из Windows/Не перенеслось.txt")


def missed(sections):
    return [path for s in sections for path in s.bad], [path for s in sections for path in s.cloud]


def display(path):
    return str(path).replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")


SKIPPED = "Пропущены ссылки, служебные файлы и другие исключения"


def groups(sections):
    for title, key in (("Не удалось прочитать или записать", "bad"), ("Только в облаке", "cloud"),
                       (SKIPPED, "skipped"),
                       ("Перенос не закончен, проверь эти файлы", "pending")):
        paths = sorted({f"{s.node}  {display(path)}" for s in sections for path in getattr(s, key)})
        if paths:
            yield title, paths


def details(sections):
    for title, paths in groups(sections):
        if title != SKIPPED:                                # ссылки и служебное есть в любой Windows: им место в списке
            yield f"{title}: {len(paths)}."
    if any(s.cloud for s in sections):
        yield "В Windows включи для папки OneDrive «Всегда хранить на этом устройстве», дождись загрузки и повтори."


def report_text(sections, notes=()):
    parts = [*notes]
    for title, paths in groups(sections):
        parts.append(title + "\n" + "\n".join(paths))
    return "\n\n".join(parts)


def report(sections, home, notes=()):
    text = report_text(sections, notes)
    if not text:
        return None
    check_home(sections, home)
    data = (text + "\n").encode(errors="backslashreplace")
    dest, done = available(home, REPORT, None, data, len(data), lambda: None)
    if not done:
        save(home, dest, None, data, len(data), lambda _: None, reserve=False)
    return dest


def choose(sections, selection):
    if not selection:
        selection = input("Какие разделы забрать? Номера через пробел или «все»: ").replace(",", " ").split()
    if selection == ["все"]:
        return sections
    choices = {str(i): section for i, section in enumerate(sections, 1)}
    choices.update({s.summary()["id"]: s for s in sections})
    if not selection or not all(key in choices for key in selection):
        raise TropoError("Проверь список разделов и выбери заново.")
    return list({id(choices[key]): choices[key] for key in selection}.values())


def clean_job(job, info):
    with suppress(OSError):
        if os.path.samestat(job.lstat(), info):
            job.unlink()
            stop = job.with_suffix(".stop")
            if str(stop.readlink()) == job.name:
                stop.unlink()


def run(args):
    if args.mount:
        return mount_helper()
    if args.look:
        print(json.dumps({"found": likely()}))
        return None
    if not os.geteuid():
        raise TropoError("Запусти tropo move без sudo из своей учётной записи.")
    if args.job and not re.fullmatch(r"[0-9]{1,30}", args.job):
        raise TropoError("Неверный номер переноса.")
    job = None

    def tick():
        if job and os.path.lexists(job.with_suffix(".stop")):
            raise KeyboardInterrupt

    output = None

    def progress(text):
        if output:
            print(text, file=output, flush=True)
        elif not args.json:
            print(text, flush=True)

    messages = []
    sections = []
    found = False
    failed = False
    warning = False
    try:
        with ExitStack() as stack:
            outputs = []
            if args.go is not None:
                home = Path(pwd.getpwuid(os.getuid()).pw_dir)
                outputs.append(home)
            if args.job:
                runtime = Path(os.environ["XDG_RUNTIME_DIR"])
                folder = stack.enter_context(directory(runtime, Path("tropo-window"), destination=True))
                outputs.append(folder)
                job = folder / ("move-" + args.job)
            roots = stack.enter_context(mounted(messages, outputs))
            if job:
                try:
                    if os.path.lexists(job.with_suffix(".stop")):
                        raise FileExistsError
                    output = stack.enter_context(job.open("x"))
                    stack.callback(clean_job, job, os.fstat(output.fileno()))
                except OSError:
                    raise TropoError("Не удалось начать перенос. Открой окно заново.") from None
            for node, root in roots.items():
                tick()
                try:
                    if windows(root):
                        found = True
                        sections.extend(s for s in scan(root, node, tick) if s.files or s.bad or s.cloud or s.skipped)
                except TropoError as error:
                    messages.append(f"{node}: {error}")
                except OSError:
                    messages.append(f"{node}: {FAILED}")
            tell_apart(sections)
            if not sections and not messages and (found or not args.json or args.go is not None):
                messages.append("Папки пользователей Windows не найдены.")
            if not args.json:
                for i, section in enumerate(sections, 1):
                    print(i, section.summary()["text"])
                print(NOTICE)
            if args.go is not None:
                selected = choose(sections, args.go) if sections else []
                notes = list(messages)
                warning = bool(notes)
                for section in sections:
                    if not any(section is item for item in selected):
                        notes.append("Не выбрано: " + section.summary()["text"])
                sections = selected
                try:
                    if sections:
                        progress("Проверяю место и готовые копии…")
                        messages.extend(transfer(sections, home, tick, progress))
                    else:
                        failed = True
                finally:
                    messages.extend(details(sections))
                    try:
                        path = report(sections, home, notes)
                    except OSError:
                        messages.append("Не смог сохранить список. Не стирай Windows.\n" + report_text(sections, notes))
                        failed = True
                    else:
                        if path:
                            messages.append(f"Список этого переноса: ~/{path}. Проверь его, прежде чем стирать Windows.")
                        elif sections:
                            messages.append("Для этого переноса списка пропусков нет. Старые отчёты сохранены.")
    except KeyboardInterrupt:
        messages.append("Перенос остановлен. Запусти снова, чтобы продолжить.")
        failed = True
    except (TropoError, OSError, ValueError) as error:
        messages.append(str(error) if isinstance(error, TropoError) else FAILED)
        failed = True
    if args.go is None:
        messages.extend(details(sections))
        warning = bool(messages)
    if args.json:
        warning = warning or failed or any(s.bad or s.pending or s.cloud for s in sections)
        print(json.dumps({"found": found, "rows": [s.summary() for s in sections], "note": NOTICE,
                          "warning": warning, "text": "\n".join(messages)}))
    else:
        for message in messages:
            print(message)
    if failed or (args.go is not None and any(s.bad or s.cloud or s.pending for s in sections)):
        raise SystemExit(1)
