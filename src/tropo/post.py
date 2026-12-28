"""Личная почта мастеров. Содержимое письма никогда не выбирает обработчик."""

import fcntl
import json
import os
import re
import stat
import tempfile
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path

from . import pantry
from .base import STATE, TropoError, load_config

ROLES = {"foreman": "Бригадир", "fixer": "Чинильщик", "installer": "Установщик"}
BOXES = ("in", "work", "done")
LIMIT = "остановился: слишком много обращений к нейросети, вот что успел"
TIRED = "Достигнут предел токенов. Продолжить?"
STUCK = "Три раза подряд не получилось из-за сбоя. Попробовать ещё раз?"
SECRET = re.compile(
    r"(?is)-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|$)|"
    r"(?<=://)[^/\s:@]+:[^/\s@]+@|"
    r"(?:bearer|пароль|ключ|password|passwd|pwd|secret|token|key|токен)"
    r"['\"]?(?:\s*[:=]\s*|\s+)(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)|"
    r"(?:sk-|gsk_|gh[pousr]_|github_pat_|AIza|xox[baprs]-|AKIA)[\w.-]+|[a-z0-9_+/-]{32,}={0,2}"
)


def _clean(text: str) -> str:
    if type(text) is not str:
        raise TropoError("В письме допускается только текст.")
    return SECRET.sub("[скрыто]", text)


def who(by: str) -> str:
    """Кто менял, для человека. У бригады в журнале номер письма и метка плана: crew/41/fixer/ef528dff."""
    return ROLES[by.split("/")[2]].lower() if by.startswith("crew/") else by


@dataclass(frozen=True)
class Letter:
    id: int
    sender: str
    recipient: str
    subject: str
    text: str
    task: int
    depth: int = 0
    change: int | None = None
    note: str = ""


@dataclass(frozen=True)
class Result:
    done: str
    checked: str
    undo: str
    human: bool = False


def _box(role: str) -> Path:
    if type(role) is not str or role not in ROLES:
        raise TropoError("Неизвестная роль.")
    return STATE / "post" / role


def _private(path: Path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.geteuid()) or stat.S_IMODE(info.st_mode) != 0o700:
        raise TropoError("Небезопасная папка почты.")


@contextmanager
def _queue():
    """Короткий замок на переименования и счётчики. Во время работы держим только письмо."""
    STATE.mkdir(parents=True, exist_ok=True)
    root = STATE / "post"
    _private(root)
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        for role in ROLES:
            _private(_box(role))
            for folder in BOXES:
                _private(_box(role) / folder)
        yield root
    finally:
        os.close(fd)


def _move(path: Path, dest: Path):
    path.replace(dest)
    for folder in {path.parent, dest.parent}:
        fd = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _regular(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid not in (0, os.geteuid()):
        raise TropoError("Недопустимый файл в почте.")
    return True


def _write(path: Path, data, locks: ExitStack | None = None, mode=0o600, owner: int | None = None):
    """owner: файл отдаём этому человеку. Прежний мог тронуть он сам, поэтому не проверяем, а подменяем целиком."""
    if owner is None:
        _regular(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".post-", delete=False) as stream:
        tmp = Path(stream.name)
        try:
            if locks is not None:  # новый файл тоже закрыт замком ещё до подмены
                fcntl.flock(stream, fcntl.LOCK_EX)
                locks.callback(os.close, os.dup(stream.fileno()))
            stream.write(json.dumps(data, ensure_ascii=False).encode())
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            if owner is not None:
                os.fchown(stream.fileno(), owner, -1)
            os.fsync(stream)
            _move(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def _read(path, default):
    if not _regular(path):
        return default
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW)) as stream:
        return json.load(stream)


def _files(folder):
    suffix = r"(?:(?:limit|human)[.])?" if folder.name == "done" else ""
    for path in sorted(folder.iterdir()):
        if not _regular(path) or path.name.startswith(".post-"):
            continue
        if not re.fullmatch(rf"[1-9][0-9]*[.]{suffix}json", path.name):
            raise TropoError("Неверное имя письма.")
        yield path


def _summary():
    data = {}
    for role in ROLES:
        box = _box(role)
        busy = [int(p.stem) // 10 for p in _files(box / "work")]
        waiting = sum(1 for _ in _files(box / "in"))
        need = {p.stem: int(p.name.split(".")[0]) // 10 for p in _files(box / "done") if "." in p.stem}
        data[role] = dict(busy=busy, waiting=waiting, need=need)
        if role == "foreman":
            data[role].update(paused=[], stuck=[], night=[])
            for path in _files(box / "in"):
                task = int(path.stem) // 10
                account = budget(task) or {}
                if account.get("stuck"):
                    data[role]["stuck"].append(task)
                elif account.get("paused"):
                    data[role]["paused"].append(task)
                elif account.get("night"):
                    data[role]["night"].append(task)
    marker = STATE / "post/night-pending"
    foreman = data["foreman"]
    if foreman["night"] or any((budget(task) or {}).get("night") for task in foreman["busy"]):
        if not _regular(marker):
            _write(marker, True)
    else:
        marker.unlink(missing_ok=True)
    path = STATE / "post-summary.json"
    if _read(path, None) != data:
        _write(path, data, mode=0o644)


def night_status(enabled: bool) -> str:
    return "ждёт ночи" if enabled else "ждёт ночи · ночная очередь выключена"


def _shelf(owner: int):
    return STATE / f"crew-{owner}.json"


def mine() -> list[dict]:
    """Свои поручения без прав root. Чужой файл не откроется, своего может ещё не быть."""
    try:
        rows = json.loads(_shelf(os.getuid()).read_text())
        enabled = load_config()["agent"].get("night_enabled", True)
        for row in rows:
            if row["state"].startswith("ждёт ночи"):
                row["state"] = night_status(enabled)
        return rows
    except (OSError, ValueError):
        return []


def status() -> str:
    data = _read(STATE / "post-summary.json", {})
    lines = []
    for role, title in ROLES.items():
        row = data.get(role, {})
        busy = ", ".join(map(str, row.get("busy", []))) or "нет"
        lines.append(f"{title}. В работе задачи: {busy}. Ждёт писем: {row.get('waiting', 0)}.")
        if row.get("night"):
            state = night_status(load_config()["agent"].get("night_enabled", True))
            lines.extend(f"  Задача {task} {state}." for task in row["night"])
        for name, question in (("paused", TIRED), ("stuck", STUCK)):
            lines.extend(f"  Задача {task}. {question} sudo tropo crew-more {task}" for task in row.get(name, []))
        for key, task in row.get("need", {}).items():
            reason = LIMIT if key.endswith(".limit") else "нужен ответ человека"
            lines.append(f"  Задача {task}: {reason}.")
    lines.extend(_read(STATE / "crew-results.json", {}).values())
    return "\n".join(lines)


def send(sender: str, recipient: str, subject: str, text: str, *, budget=None) -> int:
    _box(sender)
    box = _box(recipient)
    subject, text = _clean(subject), _clean(text)
    with _queue() as root:
        counter = root / "last"
        task = _read(counter, 0) + 1
        _write(counter, task)
        if budget is not None:
            _write(root / f"budget-{task}.json", budget)
        letter = Letter(task * 10, sender, recipient, subject, text, task)
        _write(box / "in" / f"{letter.id}.json", asdict(letter))
        _summary()
        return task


class _Limit(Exception):
    pass


class Paused(Exception):
    """До согласия человека письмо остаётся в очереди."""


class NightLimit(Paused):
    """Сохраняем тот же шаг, но продолжение не требует разрешения человека."""


class NightStopped(NightLimit):
    """Человек выключил очередь. Сохраняем шаг и остаток бюджета."""


night: ContextVar[str] = ContextVar("night", default="")
night_check: ContextVar[Callable[[], None] | None] = ContextVar("night_check", default=None)


def budget(task):
    return _read(STATE / "post" / f"budget-{task}.json", None)


def _spent(task, body, result):
    with _queue() as root:
        account = budget(task)
        if not account:
            return
        data = result if isinstance(result, dict) else {}
        tokens = pantry._tokens(data.get("usage"))
        if tokens is None:
            tokens = pantry._tokens(dict(input_tokens=data.get("prompt_eval_count"),
                                         output_tokens=data.get("eval_count")))
        if not tokens:
            tokens = len(json.dumps([body, result], ensure_ascii=False))
        if day := night.get():
            path = root / f"night-{day}.json"
            batch = _read(path, {})
            batch["used"] += tokens
            _write(path, batch)
        account["used"] += tokens
        _write(root / f"budget-{task}.json", account)


def _charge(task: int):
    if check := night_check.get():
        check()
    with _queue() as root:
        account = budget(task)
        if account and account["used"] >= account["limit"]:
            raise Paused
        if day := night.get():
            batch = _read(root / f"night-{day}.json", {})
            if batch["used"] >= batch["limit"]:
                raise NightLimit
        path = root / "calls.json"
        today = date.today().isoformat()
        calls = _read(path, {"tasks": {}})
        total = calls["total"] if calls.get("day") == today else 0
        used = calls["tasks"].get(str(task), 0)
        if total >= 200 or used >= 30:
            raise _Limit
        calls["tasks"][str(task)] = used + 1
        calls.update(day=today, total=total + 1)
        _write(path, calls)


def _answered(letter):
    box = _box(letter.sender)
    number = letter.id + 1
    return any(_regular(box / folder / f"{number}{suffix}.json")
               for folder in BOXES for suffix in ("", ".human", ".limit"))


def _take(role, locks, number=None):
    box = _box(role)
    with _queue():
        for folder in ("work", "in"):
            for path in _files(box / folder):
                if number is not None and path.stem != str(number):
                    continue
                stream = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW))
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    stream.close()
                    continue
                locks.enter_context(stream)
                try:
                    letter = Letter(**json.load(stream))
                except (TypeError, ValueError) as error:
                    raise TropoError("Не удалось прочитать письмо.") from error
                _box(letter.sender)
                if (letter.recipient != role or type(letter.id) is not int
                        or type(letter.subject) is not str or type(letter.text) is not str
                        or letter.note not in ("", LIMIT, "нужен ответ человека")
                        or type(letter.task) is not int or letter.task <= 0
                        or type(letter.depth) is not int or not 0 <= letter.depth <= 6
                        or letter.id != letter.task * 10 + letter.depth or path.name != f"{letter.id}.json"
                        or (letter.change is not None and (type(letter.change) is not int or letter.change <= 0))
                        or (folder == "in" and letter.change is not None)):
                    raise TropoError("Неверное письмо.")
                work = box / "work" / path.name
                if folder == "in":
                    if _regular(work):
                        raise TropoError("Повторный номер письма.")
                    try:
                        _move(path, work)
                    except FileNotFoundError:
                        continue
                _summary()
                return letter, work, _answered(letter)
        _summary()
    return None


def _finish(path, letter, result, locks):
    with _queue():
        if result and result.human:
            letter = replace(letter, note="нужен ответ человека")
        if letter.note:
            _write(path, asdict(letter), locks)
        if result and not _answered(letter):
            body = (f"Сделано: {_clean(result.done)}\nПроверено: {_clean(result.checked)}\n"
                    f"Как вернуть: {_clean(result.undo)}")
            reply = Letter(letter.id + 1, letter.recipient, letter.sender, "Итог", body,
                           letter.task, letter.depth + 1)
            _write(_box(reply.recipient) / "in" / f"{reply.id}.json", asdict(reply))
        suffix = ".limit" if letter.note == LIMIT else ".human" if letter.note else ""
        _move(path, path.parent.parent / "done" / f"{letter.id}{suffix}.json")
        _summary()


class Deferred(Exception):
    """Дождаться следующего запуска без удержания роли."""


def process_one(role: str, handle: Callable[[Letter], Result | None], *, number: int | None = None,
                reply: bool = True) -> bool:
    """Одна попытка. None от обработчика завершает переписку без нового ответа."""
    from . import engine

    with ExitStack() as locks:
        taken = _take(role, locks, number)
        if taken is None:
            return False
        letter, path, answered = taken

        def remember(cid: int):
            nonlocal letter
            letter = replace(letter, change=cid)
            with _queue():
                _write(path, asdict(letter), locks)

        result = None
        if not answered and letter.note != LIMIT:
            if letter.change and engine.recover(letter.change):
                result = Result(f"Изменение {letter.change}", "здоровье системы", f"tropo undo {letter.change}")
            elif letter.depth >= 6:
                letter = replace(letter, note=LIMIT)
            else:
                started = engine.on_start.set(remember)
                charge = pantry.before_request.set(lambda: _charge(letter.task))
                meter = pantry.after_response.set(lambda body, result: _spent(letter.task, body, result))
                try:
                    result = handle(letter)
                except Paused as pause:
                    with _queue() as root:
                        if letter.change is not None:
                            _write(path, asdict(replace(letter, change=None)), locks)
                        _move(path, _box(role) / "in" / path.name)
                        if role == "foreman" and not isinstance(pause, NightLimit):
                            account = budget(letter.task)
                            account["paused"] = True
                            _write(root / f"budget-{letter.task}.json", account)
                        _summary()
                    raise
                except _Limit:
                    letter = replace(letter, note=LIMIT)
                except Exception:                  # отложено или сбой: письмо снова ждёт, а не числится в работе
                    if letter.change is None:
                        with _queue():
                            _move(path, _box(role) / "in" / path.name)
                            _summary()
                    raise
                finally:
                    pantry.after_response.reset(meter)
                    pantry.before_request.reset(charge)
                    engine.on_start.reset(started)
        _finish(path, letter, result if reply else None, locks)
        return True


def assign(task: int, index: int, role: str, goal: str) -> int | None:
    """У каждой части свой номер внутри задачи и общий с ней счётчик запросов."""
    if not 1 <= index <= 5 or role not in ("fixer", "installer"):
        raise TropoError("Неверная часть задания.")
    number = task * 10 + index
    box = _box(role)
    with _queue():
        if any(_regular(box / "done" / f"{number}{suffix}.json") for suffix in ("", ".limit", ".human")):
            return None
        if not any(_regular(box / folder / f"{number}.json") for folder in ("in", "work")):
            letter = Letter(number, "foreman", role, "Поручение", _clean(goal), task, index)
            _write(box / "in" / f"{number}.json", asdict(letter))
            _summary()
    return number
