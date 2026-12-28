"""Скачать пакеты заранее: с докачкой, сменой зеркал и ходом дела. После этого pacman ставит их уже без интернета.

Сам pacman бросает файл, если десять секунд не пришло ни байта, и начинает его заново. На плохом интернете
так не поставить ничего. Модуль нужен и в системе, и на установочной флешке, поэтому берёт только стандартное.

    fetch.py pacman.conf КОРЕНЬ пакет…      зовёт tropo-install
"""

import hashlib
import os
import re
import selectors
import shutil
import signal
import subprocess
import sys
import time
from collections import deque
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

WORK = Path("/run/tropo-fetch")
CACHE = Path("/var/cache/pacman/pkg")
STALL = 30                      # столько секунд без единого байта, и соединение считаем мёртвым
PATIENCE = 600                  # столько ждём, пока интернет вернётся
HOPELESS = 40                   # а столько, если с самого начала не пришло ничего
PAUSE = 3
BATCH, STREAMS, MIRRORS = 100, 5, 4
MOVED = {"403", "404", "410"}
CLEAR = "\r\033[K"              # стереть строку на экране


class Failed(Exception):
    """Текст показываем человеку как есть."""


class Offline(Failed):
    pass


class Gone(Failed):
    """Такого файла нет ни на одном зеркале: список пакетов устарел."""


@dataclass(eq=False)
class File:
    urls: list[str]
    path: Path
    size: int = 0               # 0: заранее неизвестен
    sha: str = ""
    optional: bool = False
    turn: int = 0
    bad: int = 0
    missing: set[str] = field(default_factory=set)

    @property
    def part(self) -> Path:
        return self.path.with_name(self.path.name + ".part")

    @property
    def url(self) -> str:
        return self.urls[self.turn % len(self.urls)]

    def next(self) -> None:
        """Другое зеркало. Кусок оставляем, только если потом сверим сумму: у разных зеркал файлы могут отличаться."""
        self.turn += 1
        if not self.sha:
            self.part.unlink(missing_ok=True)

    def got(self, *, partial: bool = False) -> int:
        """Пока качаем, считаем только .part. В кэше может лежать испорченный файл."""
        with suppress(OSError):
            return (self.part if partial else self.path).stat().st_size
        return 0

    def settle(self, complete: bool = False) -> bool:
        """Кусок докачан: сверить и назвать настоящим именем. complete: curl сказал, что это весь файл."""
        try:
            size = self.part.stat().st_size
        except OSError:
            return False
        if size < self.size or not (self.size or complete):
            return False
        with self.part.open("rb") as file:
            if self.sha:
                good = hashlib.file_digest(file, "sha256").hexdigest() == self.sha
            else:                       # вместо подписи бывает страница входа в чужой Wi-Fi: подпись начинается не с буквы
                good = self.path.suffix != ".sig" or file.read(1) >= b"\x80"
        if not good:
            self.part.unlink()
            self.bad += 1
            if self.bad > len(self.urls):
                raise Failed(f"Файл {self.path.name} приходит испорченным со всех зеркал. Повтори через час.")
            return False
        self.part.chmod(0o644)
        self.part.replace(self.path)
        return True

    def ready(self) -> bool:
        if not self.path.is_file() or (self.size and self.path.stat().st_size != self.size):
            return False
        if self.sha:
            with self.path.open("rb") as file:
                return hashlib.file_digest(file, "sha256").hexdigest() == self.sha
        return True


def number(n: int, one: str, few: str, many: str) -> str:
    kind = many if n % 100 in range(11, 15) else one if n % 10 == 1 else few if n % 10 in (2, 3, 4) else many
    return f"{n} {kind}"


def minutes(seconds: float) -> str:
    return number(max(1, round(seconds / 60)), "минута", "минуты", "минут")


def words(got: int, total: int, rate: float, quiet: float) -> str:
    """Ход одной строкой. Начинается всегда одинаково: по этому слову окно «Тропо» обновляет её на месте."""
    line = f"Скачано {got / 1e6:.0f} МБ из {total / 1e6:.0f}"
    if quiet >= STALL / 2:
        return f"{line}. Интернет замер, жду. Скачанное не пропадёт"
    if not rate:
        return line
    left = (total - got) / rate
    return f"{line}, осталось {'меньше минуты' if left < 60 else 'примерно ' + minutes(left)}"


def _curl(files: list[File]) -> subprocess.Popen:
    quote = '"{}"'.format
    config = "".join(f"url = {quote(f.url)}\noutput = {quote(f.part)}\n" for f in files)
    process = subprocess.Popen(
        ["curl", "-q", "--silent", "--fail", "--location", "--globoff", "--remote-time", "--continue-at", "-",
         "--parallel", "--parallel-max", str(STREAMS), "--connect-timeout", "15",
         "--speed-limit", "1", "--speed-time", str(STALL),
         "--write-out", "%{filename_effective}\t%{exitcode}\t%{http_code}\n", "--config", "-"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    process.stdin.write(config)
    process.stdin.close()
    return process


def _done(file: File, code: str, http: str) -> bool:
    """Одна закачка кончилась. True: файл готов или без него обойдёмся."""
    if file.settle(complete=code == "0"):
        return True
    if code == "23":
        raise Failed("Кончилось место на диске, скачать всё не вышло. Освободи место и повтори.")
    if code in ("33", "36") or http == "416":           # продолжить с середины нельзя: этот кусок начнём сначала
        file.part.unlink(missing_ok=True)
    if http in MOVED:
        file.missing.add(file.url)
        if file.missing.issuperset(file.urls):
            if file.optional:
                return True
            raise Gone(f"Файла {file.path.name} уже нет на зеркалах Arch: вышла новая версия.")
    file.next()
    return False


def load(files: list[File], tell=lambda text: None, *, patience: float = PATIENCE, hopeless: float = PATIENCE) -> None:
    """Скачать всё. Обрывы пережидаем и продолжаем с того же места."""
    total = sum(f.size for f in files)
    todo = [f for f in files if not f.ready() and not f.settle()]
    base = sum(f.got() for f in files if f not in todo)     # готовое, вместе с прошлым разом
    first = best = base + sum(f.got(partial=True) for f in todo)
    last = time.monotonic()
    past = deque([(last, best)])
    left = len(todo)

    def look() -> None:
        nonlocal best, last, left
        now, got = time.monotonic(), base + sum(f.got(partial=True) for f in todo)
        if got > best or len(todo) < left:
            if now - last >= STALL / 2:     # связь вернулась: скорость меряем заново, иначе обещаем пять часов
                past.clear()
            best, last, left = max(best, got), now, len(todo)
        past.append((now, best))
        while now - past[0][0] > 60:
            past.popleft()
        span = now - past[0][0]
        tell(words(min(best, total), total, (best - past[0][1]) / span if span >= 5 else 0, now - last))
        if now - last > (patience if best > first else hopeless):
            raise Offline(f"Интернета нет уже {minutes(now - last)}. "
                          f"Скачано {min(best, total) / 1e6:.0f} МБ из {total / 1e6:.0f}, это сохранено.")

    while todo:
        before = (best, len(todo))
        batch = {str(f.part): f for f in todo[:BATCH]}
        for file in batch.values():
            file.path.parent.mkdir(parents=True, exist_ok=True)
        process, began, seen = _curl(list(batch.values())), time.monotonic(), 0.0
        try:
            with selectors.DefaultSelector() as wait:
                wait.register(process.stdout, selectors.EVENT_READ)
                os.set_blocking(process.stdout.fileno(), False)
                rest, open_ = "", True
                while open_:
                    if wait.select(1):
                        chunk = os.read(process.stdout.fileno(), 65536).decode(errors="replace")
                        open_ = bool(chunk)
                        *lines, rest = (rest + chunk).split("\n")
                        for line in lines:
                            name, code, http = line.rsplit("\t", 2)
                            file = batch.pop(name, None)
                            if file and _done(file, code, http):
                                todo.remove(file)
                                base += file.got()
                    now = time.monotonic()
                    if now - seen < .5:
                        continue
                    seen = now
                    look()
                    if now - max(last, began) > STALL * 1.5:
                        break           # замерло всё сразу. Новые соединения оживут быстрее старых
        finally:
            process.kill()
            process.wait()
            process.stdout.close()
        if (best, len(todo)) == before:
            time.sleep(PAUSE)


# ---------- pacman ----------

def _run(*cmd) -> str:
    got = subprocess.run([str(c) for c in cmd], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                         env={**os.environ, "LC_ALL": "C.UTF-8"}, check=False)
    if got.returncode:
        raise Failed((got.stderr or got.stdout).strip())
    return got.stdout


def repos(conf: Path) -> dict[str, dict[str, list[str]]]:
    """Источники из pacman.conf, как их понимает сам pacman: {имя: {ключ: значения}}."""
    found, here = {}, {}
    for line in _run("pacman-conf", "--config", conf).splitlines():
        if line.startswith("["):
            here = found.setdefault(line.strip("[]"), {})
        else:
            key, _, value = line.partition(" = ")
            here.setdefault(key, []).append(value)
    found.pop("options", None)
    return found


def servers(repo: dict[str, list[str]]) -> list[str]:
    return [s.rstrip("/") for s in repo.get("CacheServer", []) + repo.get("Server", []) if s.startswith("http")][:MIRRORS]


def options(text: str) -> str:
    """Общие настройки pacman слово в слово, без источников."""
    keep, ours = [], True
    for line in text.splitlines():
        if head := re.fullmatch(r"\s*\[(.+)\]\s*", line):
            ours = head[1] == "options"
        if ours:
            keep.append(line)
    return "\n".join(keep) + "\n"


def bases(conf: Path, **limits) -> Path:
    """Свежие базы пакетов в WORK и настройки, с которыми pacman берёт их оттуда, а не из интернета."""
    sync = WORK / "sync"
    sync.mkdir(parents=True, exist_ok=True)
    for folder in (WORK, sync):
        folder.chmod(0o755)             # загрузчик pacman работает от отдельного пользователя
    files, text = [], options(conf.read_text(errors="surrogateescape"))
    for name, repo in repos(conf).items():
        far = servers(repo)
        near = [s for s in repo.get("Server", []) if s.startswith("file://")]
        text += f"[{name}]\n" + "".join(f"{k} = {v}\n" for k, values in repo.items() for v in values
                                        if k not in ("Server", "CacheServer"))
        text += "".join(f"Server = {s}\n" for s in ([f"file://{sync}"] if far else near))
        if far:
            files += [File([f"{s}/{name}.db" for s in far], sync / f"{name}.db"),
                      File([f"{s}/{name}.db.sig" for s in far], sync / f"{name}.db.sig", optional=True)]
        elif near:
            shutil.copy(Path(near[0].removeprefix("file://")) / f"{name}.db", sync)
    load(files, **limits)
    ready = WORK / "pacman.conf"
    ready.write_text(text, errors="surrogateescape")
    return ready


def wanted(conf: Path, base: Path, cache: Path, *args: str) -> list[File]:
    """Что скачает pacman по этой команде. Готовые файлы тоже в списке: загрузка их пропустит."""
    for old in cache.glob("*.part"):    # брошенные куски: версия давно другая
        if time.time() - old.stat().st_mtime > 14 * 86400:
            old.unlink()
    known = repos(conf)
    empty = WORK / "empty"              # с пустым складом pacman называет полный размер каждого файла
    empty.mkdir(parents=True, exist_ok=True)
    listing = WORK / "list.conf"
    text = re.sub(r"(?m)^\s*CacheDir\b.*\n", "", options(conf.read_text(errors="surrogateescape")))
    for name, repo in known.items():
        text += f"[{name}]\n" + "".join(f"{k} = {v}\n" for k, values in repo.items() for v in values)
    listing.write_text(text, errors="surrogateescape")
    out = _run("pacman", *args, "--config", listing, "--dbpath", base, "--cachedir", empty, "--logfile", "/dev/null",
               "--noconfirm", "--print-format", "%r\t%f\t%s\t%h")
    files = []
    for line in out.splitlines():
        if line.count("\t") != 3:
            continue
        repo, name, size, sha = line.split("\t")
        if far := servers(known.get(repo, {})):         # иначе пакет лежит рядом, на флешке
            files += [File([f"{s}/{name}" for s in far], cache / name, int(size), sha),
                      File([f"{s}/{name}.sig" for s in far], cache / f"{name}.sig", optional=True)]
    return sorted(files, key=lambda f: -f.size)


def refresh(conf: Path, cache: Path, *args: str, local: Path | None = None, tell=lambda text: None, **limits) -> tuple[Path, int]:
    """Свежие базы и всё, что по ним нужно команде args. Ответ: настройки для pacman без интернета и сколько байт."""
    for attempt in range(3):
        shutil.rmtree(WORK, ignore_errors=True)
        ready = bases(conf, **limits)
        if local:
            (WORK / "local").symlink_to(local)
        files = wanted(conf, WORK, cache, *args)
        try:
            load(files, tell, **limits)
            break
        except Gone:                    # качали долго, и Arch успел выпустить новое: берём свежий список
            if attempt == 2:
                raise
    return ready, sum(f.size for f in files)


# ---------- установщик ----------

def screen():
    """Ход дела: на экране одна строка, она меняется на месте. Экрана нет: строка в журнал раз в минуту."""
    try:
        out, pause, start, end = Path("/dev/tty").open("w"), 2, CLEAR, ""      # noqa: SIM115
    except OSError:
        out, pause, start, end = sys.stdout, 60, "", "\n"
    last = 0.0

    def tell(text: str) -> None:
        nonlocal last
        if time.monotonic() - last >= pause:
            last = time.monotonic()
            out.write(f"{start}{text}{end}")
            out.flush()

    return tell


def main(conf: str, root: str, *packages: str) -> int:
    start = time.monotonic()
    signal.signal(signal.SIGTERM, signal.default_int_handler)       # уходя, забираем с собой и curl
    print("Узнаю, что скачивать…", flush=True)
    try:
        _, size = refresh(Path(conf), Path(root) / "var/cache/pacman/pkg", "-S", *packages, tell=screen())
        text = f"Скачано всё: {size / 1e6:.0f} МБ за {minutes(time.monotonic() - start)}. Дальше интернет не нужен."
    except Offline as error:
        text = (f"{error}\nПроверь кабель, роутер или Wi-Fi и набери tropo-install ещё раз: "
                "докачаю остальное с этого места.")
    except (Failed, OSError) as error:
        text = str(error)
    except KeyboardInterrupt:
        text = "Остановил. Скачанное сохранено."
    print(f"{CLEAR}{text}", flush=True)
    return 0 if text.startswith("Скачано всё") else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
