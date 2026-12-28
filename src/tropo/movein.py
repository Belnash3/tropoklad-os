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
from dataclasses import dataclass, field
from pathlib import Path

from .base import TropoError, sh
from .pc import _count

SECTIONS = dict(Documents="Документы", Pictures="Картинки", Videos="Видео", Music="Музыка",
                Desktop="Рабочий стол", Downloads="Загрузки")
BROWSERS = {
    "Chrome": "Local/Google/Chrome/User Data",
    "Edge": "Local/Microsoft/Edge/User Data",
    "Яндекс": "Local/Yandex/YandexBrowser/User Data",
    "Opera": "Roaming/Opera Software/Opera Stable",
    "Opera GX": "Roaming/Opera Software/Opera GX Stable",
    "Brave": "Local/BraveSoftware/Brave-Browser/User Data",
    "Firefox": "Roaming/Mozilla/Firefox/Profiles",
}
NOTICE = ("Беру только папки человека. Что лежит рядом, например C:\\Фото, проверь сам, прежде чем стирать Windows. "
          "Пароли и историю браузеров не трогаю: пароли вернёт вход в учётную запись браузера.")
OTHER = "Другие папки"
# OFFLINE и RECALL_ON_DATA_ACCESS: файл только в облаке. Linux прочёл бы вместо него нули.
CLOUD, RECALL_ON_OPEN, HIDDEN = 0x401000, 0x40000, 0x6
SLEEP = "Полностью выключи Windows, удерживая Shift при завершении работы, и попробуй снова."
FAILED = "Не удалось открыть диск только для чтения. " + SLEEP
REFUSED = "Без пароля диск Windows не открыть."
RESERVE = 10 * 10**9
CHUNK = 1024 * 1024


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
    uid = int(os.environ.get("PKEXEC_UID", 0))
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
def mounted(issues):
    roots = {}
    pending = []
    for row in disks():
        node = row["name"]
        if row["fstype"].lower() == "bitlocker":
            issues.append(f"{node} защищён BitLocker. Сначала расшифруй диск в Windows.")
        elif points := list(filter(None, row["mountpoints"] or [])):
            if all(os.statvfs(p).f_flag & os.ST_RDONLY for p in points):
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
        yield {node: Path(p) for node, p in roots.items() if os.statvfs(p).f_flag & os.ST_RDONLY}


@contextmanager
def directory(root, relative, create=False):
    """Покомпонентно, без ссылок и ограничения на суммарную длину пути."""
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open(root, flags)
    try:
        device = os.fstat(fd).st_dev
        for name in relative.parts:
            if name in ("..", "/"):
                raise OSError
            if create:
                with suppress(FileExistsError):
                    os.mkdir(name, 0o700, dir_fd=fd)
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
        return int.from_bytes(os.getxattr(path, "system.ntfs_attrib", follow_symlinks=False), "little")
    except OSError as error:
        if error.errno not in (errno.ENODATA, errno.ENOTSUP, errno.EINVAL):
            raise
        return 0


def readable(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not info.st_mode & 0o444:
        raise OSError
    return os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")


def windows(root):
    for name in ("Windows", "Users"):
        path = root / name
        if not path.exists(follow_symlinks=False) or not stat.S_ISDIR(path.lstat().st_mode):
            return False
    for path in root.iterdir():
        if path.name.lower() == "hiberfil.sys":
            with readable(path) as stream:
                if stream.read(4).lower() == b"hibr":
                    raise TropoError("Windows в спящем режиме. " + SLEEP)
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

    def summary(self):
        size = sum(row[2] for row in self.files)
        key = hashlib.sha256(os.fsencode(f"{self.node}/{self.user}/{self.title}")).hexdigest()
        detail = ", ".join(self.browsers) or f"{_count(len(self.files), 'файл', 'файла', 'файлов')}, {volume(size)}"
        disk = f" ({self.disk})" if self.disk else ""
        return {"id": key, "text": f"{self.user}, {self.title.lower()}{disk}: {detail}"}


def volume(size):
    return f"{size / 1e9:.1f} ГБ".replace(".", ",") if size >= 1e8 else f"{size / 1e6:.0f} МБ" if size >= 1e6 else "меньше 1 МБ"


def cloud(path, info):
    """Содержимого на диске нет. Отметка OneDrive стоит и на обычных его файлах, их берём."""
    flags = attributes(path)
    return bool(flags & CLOUD or (flags & RECALL_ON_OPEN and info.st_size > 4096 and not info.st_blocks))


def add(section, source, dest, path, info):
    if cloud(path, info):
        section.cloud.append(source)
    elif not info.st_mode & 0o444:
        section.bad.append(source)
    elif source.name.casefold() not in ("desktop.ini", "thumbs.db") and source.suffix.casefold() != ".lnk":
        section.files.append((source, dest, info.st_size))


def collect(section, start, prefix, tick):
    """Берём всё, кроме служебных файлов и ярлыков Windows. Пропуск обязан попасть в отчёт: диск потом сотрут."""
    todo = [(start, prefix)]
    while todo:
        folder, target = todo.pop()
        try:
            with directory(section.root, folder) as parent:
                for path in parent.iterdir():
                    tick()
                    source = folder / path.name
                    try:
                        info = path.lstat()
                        if stat.S_ISDIR(info.st_mode):
                            todo.append((source, target / path.name))
                        elif stat.S_ISREG(info.st_mode):
                            add(section, source, target / path.name, path, info)
                        elif not stat.S_ISLNK(info.st_mode):        # ссылки ведут туда, откуда возьмём и так, или наружу
                            section.bad.append(source)
                    except OSError:
                        section.bad.append(source)
        except OSError:
            section.bad.append(folder)


def profiles(section, base):
    for browser, relative in BROWSERS.items():
        folder = base / "AppData" / relative
        filename = "places.sqlite" if browser == "Firefox" else "Bookmarks"
        try:
            with directory(section.root, folder) as parent:
                names = [p.name for p in parent.iterdir() if stat.S_ISDIR(p.lstat().st_mode)
                         and (browser == "Firefox" or p.name == "Default" or p.name.startswith("Profile "))]
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            section.bad.append(folder)
            continue
        for name in ["", *sorted(names)]:
            source = folder / name / filename
            try:
                with directory(section.root, source.parent) as parent:
                    path = parent / filename
                    info = path.lstat()
                    if stat.S_ISREG(info.st_mode) and not cloud(path, info):
                        section.files.append((source, browser, info.st_size))
                        if browser not in section.browsers:
                            section.browsers.append(browser)
            except FileNotFoundError:
                continue
            except OSError:
                section.bad.append(source)


def folders(root, relative):
    with directory(root, relative) as parent:
        return sorted(p.name for p in parent.iterdir() if stat.S_ISDIR(p.lstat().st_mode))


def rest(section, folder, prefix, known, tick):
    """Своё, что лежит не в «Документах»: рабочие папки, сохранения игр. Скрытое и системное это не файлы человека."""
    with directory(section.root, folder) as parent:
        for path in sorted(parent.iterdir()):
            info = path.lstat()
            if path.name in known or path.name.startswith(".") or attributes(path) & HIDDEN or stat.S_ISLNK(info.st_mode):
                continue
            if stat.S_ISDIR(info.st_mode):
                collect(section, folder / path.name, prefix / path.name, tick)
            elif stat.S_ISREG(info.st_mode):
                add(section, folder / path.name, prefix / path.name, path, info)


def scan(root, node, tick=lambda: None):
    for user in folders(root, Path("Users")):
        if user.casefold() in ("public", "default", "default user", "all users", "defaultuser0"):
            continue
        base = Path("Users") / user
        sections = {title: Section(node, root, user, title) for title in (*SECTIONS.values(), OTHER)}
        try:
            names = folders(root, base)
        except OSError:
            sections["Документы"].bad.append(base)
            yield sections["Документы"]
            continue
        locations = [(base, Path(), names)]
        for name in names:
            if name == "OneDrive" or name.startswith("OneDrive - "):
                try:
                    locations.append((base / name, Path(name), folders(root, base / name)))
                except OSError:
                    sections["Документы"].bad.append(base / name)
        for folder, prefix, names in locations:
            known = {"AppData", *(row[0].name for row in locations[1:])} if folder == base else set()
            for name in names:
                title = SECTIONS.get(name, "Картинки" if name == "Изображения" else name)
                if title in SECTIONS.values():
                    known.add(name)
                    collect(sections[title], folder / name, prefix, tick)
            try:
                rest(sections[OTHER], folder, prefix, known, tick)
            except OSError:
                sections[OTHER].bad.append(folder)
        yield from sections.values()
        links = Section(node, root, user, "Закладки")
        profiles(links, base)
        if links.files or links.bad:
            yield links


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

    return [branch(node) for node in json.loads(data)["roots"].values() if isinstance(node, dict)]


def page(nodes, tick):
    """Дерево закладок строками HTML и число ссылок в нём. Пустые папки не пишем."""
    lines, count = [], 0
    for title, what in nodes:
        tick()
        if isinstance(what, list):
            inner, n = page(what, tick)
            if n:
                lines += [f"<DT><H3>{html.escape(str(title or 'Папка'))}</H3>", "<DL><p>", *inner, "</DL><p>"]
                count += n
        elif isinstance(what, str) and what.lower().startswith(("https://", "http://", "ftp://")):
            lines.append(f'<DT><A HREF="{html.escape(what)}">{html.escape(str(title or what))}</A>')
            count += 1
    return lines, count


def bookmarks(section, tick):
    lines, count = [], 0
    for source, browser, size in section.files:
        try:
            with directory(section.root, source.parent) as parent, readable(parent / source.name) as stream:
                data = stream.read(size)
            tree = firefox(data, tick) if browser == "Firefox" else chromium(data)
            inner, n = page([(browser, tree)], tick)
        except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError, sqlite3.Error, MemoryError):
            section.bad.append(source)
        else:
            lines += inner
            count += n
    head = ["<!DOCTYPE NETSCAPE-Bookmark-file-1>", '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
            "<TITLE>Закладки</TITLE>", "<H1>Закладки</H1>", "<DL><p>"]
    return "\n".join([*head, *lines, "</DL><p>", ""]).encode(errors="replace") if count else b""


@contextmanager
def content(root, source):
    if isinstance(source, bytes):
        yield io.BytesIO(source)
    else:
        with directory(root, source.parent) as parent, readable(parent / source.name) as stream:
            yield stream


def available(home, dest, root, source, size, tick):
    """Возвращает свободное имя или путь уже готовой точной копии."""
    try:
        with directory(home, dest.parent) as parent:
            candidate = dest
            number = 1
            while True:
                path = parent / candidate.name
                try:
                    info = path.lstat()
                except FileNotFoundError:
                    return candidate, False
                if stat.S_ISREG(info.st_mode) and info.st_size == size and info.st_nlink == 1:
                    with readable(path) as previous, content(root, source) as original:
                        while True:
                            tick()
                            chunk = original.read(CHUNK)
                            if previous.read(CHUNK) != chunk:
                                break
                            if not chunk:
                                return candidate, True
                number += 1
                candidate = dest.with_name(f"{dest.stem} ({number}){dest.suffix}")
    except FileNotFoundError:
        return dest, False


def space(home, needed):
    if shutil.disk_usage(home).free < RESERVE + needed:
        raise TropoError("Не хватает места. Освободи место, чтобы после переноса осталось хотя бы 10 ГБ.")


def save(home, dest, root, source, size, advance):
    # Файл без имени: оборвись копирование как угодно, вплоть до выключения, обрубка в папке не будет.
    with (directory(home, dest.parent, True) as folder, content(root, source) as stream,
          os.fdopen(os.open(folder, os.O_TMPFILE | os.O_WRONLY, 0o600), "wb") as tmp):
        copied = 0
        while chunk := stream.read(CHUNK):
            tmp.write(chunk)
            copied += len(chunk)
            advance(len(chunk))
        if copied != size:
            raise OSError
        tmp.flush()
        if not isinstance(source, bytes):                   # дата важна: по ней разбирают фотографии
            info = os.fstat(stream.fileno())
            os.utime(tmp.fileno(), ns=(info.st_atime_ns, info.st_mtime_ns))
        space(home, 0)
        os.link(f"/proc/self/fd/{tmp.fileno()}", dest.name, dst_dir_fd=int(folder.name), follow_symlinks=True)


def transfer(sections, home, tick=lambda: None, progress=lambda _: None):
    todo = []
    reports = []
    for section in sections:
        base = Path("Из Windows") / section.user / section.title
        entries = section.files
        if section.browsers:
            data = bookmarks(section, tick)
            entries = [(data, Path("Закладки.html"), len(data))] if data else []
        for source, relative, size in entries:
            tick()
            try:
                dest, done = available(home, base / relative, section.root, source, size, tick)
                if done:
                    if section.browsers:
                        reports.append(dest)
                else:
                    todo.append((section, source, base / relative, size))
            except OSError:
                section.bad.append(base / relative)
    total = sum(row[3] for row in todo)
    space(home, sum((row[3] + 4095) // 4096 * 4096 for row in todo))
    copied = 0
    count = 0
    last = 0

    def advance(amount):
        nonlocal copied, last
        tick()
        copied += amount
        if time.monotonic() - last >= 0.4:
            last = time.monotonic()
            progress(f"Копирую: файл {index} из {len(todo)}, {volume(copied)} из {volume(total)}")

    for index, (section, source, target, size) in enumerate(todo, 1):  # noqa: B007
        advance(0)
        try:
            dest, done = available(home, target, section.root, source, size, tick)
            if not done:
                save(home, dest, section.root, source, size, advance)
                count += 1
            if section.browsers:
                reports.append(dest)
        except OSError as error:
            if error.errno == errno.ENOSPC:
                raise TropoError("Закончилось место. Освободи место и повтори перенос.") from None
            section.bad.append(target if section.browsers else source)
    os.sync()                                               # «готово» говорим, когда всё правда на диске
    return [f"Скопировал: {_count(count, 'файл', 'файла', 'файлов')}. Лежат в домашней папке, «Из Windows».",
            *(f"Закладки: в браузере выбери импорт из файла HTML и открой ~/{path}" for path in dict.fromkeys(reports))]


REPORT = Path("Из Windows/Не перенеслось.txt")


def missed(sections):
    return [path for s in sections for path in s.bad], [path for s in sections for path in s.cloud]


def details(sections):
    bad, clouds = missed(sections)
    if bad:
        yield f"Не прочиталось: {_count(len(bad), 'файл', 'файла', 'файлов')}."
    if clouds:
        yield (f"Только в облаке, на диске их нет: {_count(len(clouds), 'файл', 'файла', 'файлов')}. "
               "В Windows включи для папки OneDrive «Всегда хранить на этом устройстве», дождись загрузки и повтори.")


def report(sections, home):
    """Полный список того, что не переехало: человек сверится с ним, прежде чем стирать Windows."""
    bad, clouds = missed(sections)
    text = "".join(f"{title}\n\n" + "".join(f"{path}\n" for path in paths) + "\n"
                   for title, paths in (("Не прочиталось", bad), ("Только в облаке", clouds)) if paths)
    with directory(home, REPORT.parent, True) as folder:
        (folder / REPORT.name).unlink(missing_ok=True)
        if text:
            fd = os.open(folder / REPORT.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", errors="replace") as out:
                out.write(text)
    return bool(text)


def choose(sections, selection):
    if not selection:
        selection = input("Какие разделы забрать? Номера через пробел или «все»: ").replace(",", " ").split()
    if selection == ["все"]:
        return sections
    choices = {str(i): section for i, section in enumerate(sections, 1)}
    choices.update({s.summary()["id"]: s for s in sections})
    if not selection or not all(key in choices for key in selection):
        raise TropoError("Проверь список разделов и выбери заново.")
    return [choices[key] for key in dict.fromkeys(selection)]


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
    job = Path(os.environ["XDG_RUNTIME_DIR"]) / "tropo-window" / ("move-" + args.job) if args.job else None

    def tick():
        if job and job.with_suffix(".stop").exists():
            raise KeyboardInterrupt

    def progress(text):
        if job:
            with job.open("a") as out:
                print(text, file=out)
        elif not args.json:
            print(text, flush=True)

    messages = []
    sections = []
    found = False
    failed = False
    try:
        with mounted(messages) as roots:
            for node, root in roots.items():
                tick()
                try:
                    if windows(root):
                        found = True
                        sections.extend(s for s in scan(root, node, tick) if s.files or s.bad or s.cloud)
                except TropoError as error:
                    messages.append(str(error))
                except OSError:
                    messages.append(FAILED)
            tell_apart(sections)
            if not sections and not messages and (found or not args.json or args.go is not None):
                messages.append("Папки пользователей Windows не найдены.")
            if not args.json:
                for i, section in enumerate(sections, 1):
                    print(i, section.summary()["text"])
                print(NOTICE)
            if args.go is not None and sections:
                sections = choose(sections, args.go)
                progress("Проверяю место и готовые копии…")
                home = Path(pwd.getpwuid(os.getuid()).pw_dir)
                messages.extend(transfer(sections, home, tick, progress))
                messages.extend(details(sections))
                if report(sections, home):
                    messages.append(f"Полный список: ~/{REPORT}. Проверь его, прежде чем стирать Windows.")
            elif args.go is not None:
                failed = True
    except KeyboardInterrupt:
        messages.append("Перенос остановлен. Запусти снова, чтобы продолжить.")
        failed = True
    except (TropoError, OSError, ValueError) as error:
        messages.append(str(error) if isinstance(error, TropoError) else FAILED)
        failed = True
    finally:
        if job:
            job.unlink(missing_ok=True)
            job.with_suffix(".stop").unlink(missing_ok=True)
    if args.go is None:
        messages.extend(details(sections))
    if args.json:
        print(json.dumps(dict(found=found, rows=[s.summary() for s in sections], note=NOTICE, text="\n".join(messages))))
    else:
        for message in messages:
            print(message)
    if failed:
        raise SystemExit(1)
