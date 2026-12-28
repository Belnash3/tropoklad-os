"""Ключи сервисов и очередь, в которой агент их пробует."""

import ctypes
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import socket
import sqlite3
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, date, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit

from . import oblako
from .base import LIB, STATE, TropoError, sh, wake_crew

before_request: ContextVar[Callable[[], None]] = ContextVar("before_request", default=lambda: None)
after_response: ContextVar[Callable[[dict, dict], None]] = ContextVar("after_response", default=lambda *_: None)
TIMEOUT = 120
MAX_RESPONSE = 4 * 1024 * 1024
HELLO = [{"role": "user", "content": "Reply OK"}]
LIVE = "живой"
REST = "отдыхает"
EXPIRED = "срок вышел"
DEFAULT = "agent.toml"                         # работали на нейросети из настроек, а не из кладовой
FIELDS = ("id", "name", "model", "state", "until", "expires", "last_ok", "usage_day", "tokens", "origin",
          "remaining", "history", "sites")

listen: Callable[[str], object] = str           # сюда говорим о смене сервиса; str: никому


@dataclass
class Service:
    id: int
    name: str
    url: str
    model: str
    key: str = field(repr=False)
    expires: str = ""
    state: str = LIVE
    until: float = 0
    reason: str = ""
    last_ok: float = 0
    remaining: int | None = None
    usage_day: str = ""
    tokens: int | None = None
    origin: str = ""
    sites: list[str] = field(default_factory=list)
    history: dict[str, dict[str, int]] = field(default_factory=dict)

    def refresh(self) -> None:
        today = date.today()
        if self.url and not self.sites:
            self.sites = [site_id(self.url)]
        if self.tokens is not None and self.usage_day:
            self.history.setdefault(self.usage_day, {})["tokens"] = self.tokens
        oldest = (today - timedelta(days=13)).isoformat()
        self.history = {d: counts for d, counts in self.history.items() if oldest <= d <= today.isoformat()}
        if self.usage_day != today.isoformat():
            self.usage_day, self.tokens = "", None
        if self.expires and self.expires < date.today().isoformat():
            self.state, self.until, self.reason = EXPIRED, 0, EXPIRED
        elif self.state == REST and self.until <= time.time():
            self.state, self.until, self.reason = LIVE, 0, ""


def _home() -> Path:
    """Папка ключей. Целиком закрыта от Codex: он работает от root, а ключи других сервисов ему ни к чему."""
    return STATE / "keys"


def _read() -> tuple[dict, list[Service]]:
    try:
        data = json.loads((_home() / "pantry.json").read_text())
        known = {f.name for f in fields(Service)}                # откат системы мог вернуть нас к версии старше файла
        rows = [Service(**{k: v for k, v in item.items() if k in known}) for item in data.pop("services")]
        return data, rows
    except FileNotFoundError:
        return {"next": 1, "last": None}, []
    except (ValueError, KeyError, TypeError):
        pass
    raise TropoError("Не удалось прочитать кладовую. Проверь файл pantry.json.")


def _write(path: Path, data: dict, mode: int) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            os.fchmod(stream.fileno(), mode)
            stream.write(json.dumps(data, ensure_ascii=False).encode())
            stream.flush()
            os.fsync(stream.fileno())
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


@contextmanager
def _edit() -> Iterator[tuple[dict, list[Service]]]:
    STATE.mkdir(parents=True, exist_ok=True)
    _home().mkdir(mode=0o700, exist_ok=True)
    # Замок на отдельном файле переживает замену pantry.json.
    with (_home() / "pantry.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data, rows = _read()
        before = data.copy(), [asdict(row) for row in rows]
        for row in rows:
            row.refresh()
        yield data, rows
        items = [asdict(row) for row in rows]
        if before == (data, items):
            return
        data["services"] = items
        _write(_home() / "pantry.json", data, 0o600)
        public = [{k: item[k] for k in FIELDS} for item in data["services"]]
        _write(STATE / "pantry-summary.json", {"last": data["last"], "services": public}, 0o644)


def _find(rows: list[Service], number: int) -> Service:
    for row in rows:
        if row.id == number:
            return row
    raise TropoError("В кладовой нет сервиса с таким номером.")


def validate_url(url: str) -> None:
    if not re.fullmatch(r"(?:https://[\w.-]+|http://(?:localhost|127\.0\.0\.1))(?::\d{1,5})?(?:/[\w./~-]*)?", url, re.ASCII):
        raise TropoError("Нужен адрес HTTPS без логина. HTTP разрешён только на этом компьютере.")
    try:
        _ = urlsplit(url).port                 # порт вне пределов: ValueError
    except ValueError:
        raise TropoError("Неверный порт сервиса.") from None


def _validate(url: str, key: str) -> None:
    validate_url(url)
    if not re.fullmatch(r"[!-~]{0,4000}", key):
        raise TropoError("Проверь ключ сервиса.")


def source_id(page: str) -> str:
    return hashlib.sha256(page.encode()).hexdigest() if page else ""


def domain(host: str) -> str:
    """Учитываем составные суффиксы и отдельные сайты на общем хостинге."""
    host = host.lower().rstrip(".")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    try:
        psl = ctypes.CDLL("libpsl.so.5")
        psl.psl_builtin.restype = ctypes.c_void_p
        lookup = psl.psl_registrable_domain
        lookup.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lookup.restype = ctypes.c_char_p
        suffixes = psl.psl_builtin()
        result = lookup(suffixes, host.encode("idna")) if suffixes else None
        return result.decode("ascii") if result else host
    except (OSError, AttributeError, UnicodeError):
        return host


def site_id(url: str) -> str:
    return source_id(domain(urlsplit(url).hostname or ""))


def models(row: Service) -> list[str]:
    """Не следуем за перенаправлениями. Список необязателен даже при рабочем ключе."""
    url = urlsplit(row.url)
    connection = HTTPSConnection if url.scheme == "https" else HTTPConnection
    conn = connection(url.hostname, url.port, timeout=5)
    limit = 512 * 1024
    try:
        conn.connect()
        with socket.socket(fileno=os.dup(conn.sock.fileno())) as guard:
            timer = threading.Timer(5, _stop, args=(guard,))
            timer.start()
            try:
                conn.request("GET", url.path.rstrip("/") + "/models", headers={"Authorization": f"Bearer {row.key}"})
                with conn.getresponse() as response:
                    if response.status != 200 or (response.length or 0) > limit:
                        return []
                    raw = response.read(limit + 1)
            finally:
                timer.cancel()
        if len(raw) > limit:
            return []
        data = json.loads(raw)["data"]
        if not isinstance(data, list):
            return []
        names = {}
        for item in data:
            name = item.get("id") if isinstance(item, dict) else None
            if (isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_@][a-zA-Z0-9_@./:+-]{0,119}", name)
                    and row.key not in name and "://" not in name):
                names[name] = None
                if len(names) == 200:
                    break
        return list(names)
    except (OSError, HTTPException, ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return []
    finally:
        conn.close()


def add(name: str, url: str, model: str, key: str, expires: str = "", ask: bool = False, *,
        page: str = "", confirm: Callable[[str], bool] | None = None,
        choose: Callable[[list[str]], int | str] | None = None) -> int:
    """Положить ключ в конец очереди. ask: сначала задать сервису живой вопрос, не ответил: не сохраняем."""
    url = url.strip().rstrip("/").removesuffix("/chat/completions").rstrip("/")
    key = key.strip()
    if re.search(r"['\"«»“”‘’]", key):
        raise TropoError("Убери кавычки вокруг ключа.")
    if re.search(r"\s", key):
        raise TropoError("Внутри ключа есть пробел или перенос строки. Скопируй ключ ещё раз.")
    _validate(url, key)
    target = urlsplit(url)
    host = target.hostname
    if (page and url.lower() == page.rstrip("/").lower()) or host.startswith(("docs.", "console.", "dashboard.")) or re.search(
            r"/(?:docs?|documentation|pricing|dashboard|console|quickstart|settings|api-keys|login|playground)(?:/|$)|\.html?$",
            target.path, re.I):
        raise TropoError("Это похоже на страницу сайта. Вставь Base URL из раздела API или Quickstart.")
    if (not key or not name.strip() or (not model.strip() and not (ask and choose))
            or "://" in name + model or key in name or key in model or key in url):
        raise TropoError("Проверь имя, адрес, модель и ключ сервиса.")
    if not (name + model).isprintable() or len(name) > 60 or len(model) > 120:
        raise TropoError("Имя и модель пишутся одной короткой строкой.")
    if expires:
        try:
            expires = date.fromisoformat(expires).isoformat()
        except ValueError:
            raise TropoError("Укажи последний день в виде ГГГГ-ММ-ДД.") from None
    row = Service(0, name.strip(), url.rstrip("/"), model.strip(), key, expires, origin=source_id(page))
    row.refresh()
    from .finds import in_bot

    known = page and not in_bot(page)          # из бота пришли: сайт сервиса мы не знаем, его знает человек
    if page and (not known or domain(host) != domain(urlsplit(page).hostname or "")):
        doubt = ", это не сайт сервиса. Точно?" if known else ". Это адрес того сервиса, где ты его взял?"
        question = f"Ключ уйдёт на {host}{doubt}"
        if not confirm or not confirm(question):
            raise TropoError("Ключ не отправлен.")
    if ask and row.state == EXPIRED:
        raise TropoError(f"Не сохранил. {row.name}: {row.reason}.")
    missing = not row.model
    if missing and choose:
        options = models(row)
        answer = choose(options)
        if options and isinstance(answer, int) and 0 < answer <= len(options):
            row.model = options[answer - 1]
        elif not options and isinstance(answer, str):
            row.model = answer.strip()
        if (not row.model or not row.model.isprintable() or len(row.model) > 120
                or "://" in row.model or key in row.model):
            raise TropoError("Выбери модель или укажи её имя из примера запроса.")
    if ask and request(row, HELLO, None, TIMEOUT) is None:
        raise TropoError(f"Не сохранил. {row.name}: {row.reason}.")
    if ask and not missing and choose and (options := models(row)):
        index = choose(options)
        if isinstance(index, int) and 0 < index <= len(options) and options[index - 1] != row.model:
            row.model = options[index - 1]
            if request(row, HELLO, None, TIMEOUT) is None:
                raise TropoError(f"Не сохранил. Выбранная модель не ответила. {row.reason}.")
    row.refresh()
    if known:
        row.sites.append(site_id(page))
    with _edit() as (data, rows):
        row.id = data["next"]
        rows.append(row)
        data["next"] += 1
    if row.state == LIVE:
        wake = STATE / "post/wake"
        if wake.is_dir():
            with suppress(OSError):
                wake_crew(wake)
    _reload_gate()
    monitor()
    return row.id


def remove(number: int) -> None:
    with _edit() as (data, rows):
        rows.remove(_find(rows, number))
        if data["last"] == number:
            data["last"] = None
    _reload_gate()
    monitor()


def _reload_gate():
    if (_home() / "gate.digest").exists():
        sh("systemctl", "try-restart", "tropo-gate.service")


def move(number: int, position: int) -> None:
    """Переставить на указанное место, начиная с единицы."""
    with _edit() as (_, rows):
        row = _find(rows, number)
        if not 1 <= position <= len(rows):
            raise TropoError("Такого места в очереди нет.")
        rows.remove(row)
        rows.insert(position - 1, row)


GATE_HOME = Path("/var/lib/tropo-gate")


def gate_data(path: Path) -> dict:
    # Служба пишет только номера и состояние. Читаем как недоверенные данные, в том числе от root.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        data = json.loads(stream.read(256 * 1024))
    if not isinstance(data, dict):
        raise ValueError
    return data


def gate_rests() -> dict:
    try:
        return gate_data(GATE_HOME / "rests.json")
    except (OSError, ValueError, RecursionError):
        return {}


def _gate_state(rows):
    rests = gate_rests()
    for row in rows:
        entry = rests.get(str(row.id))
        if row.state != LIVE or not isinstance(entry, list) or len(entry) != 3:
            continue
        last, state, until = entry
        if (last == row.last_ok and state in (REST, "ключ не подходит", "кончился")
                and type(until) in (int, float) and 0 <= until <= time.time() + 86400):
            row.state, row.until, row.reason = state, until, state
            row.refresh()
    return rows


def _snapshot() -> list[Service]:
    if not os.access(_home() / "pantry.json", os.R_OK):         # пусто или спрашивает не root
        return []
    with _edit() as (_, rows):
        snapshot = rows
    return _gate_state(snapshot)


def listing() -> list[dict]:
    return [{k: v for k, v in vars(row).items() if k != "key"} for row in _snapshot()]


def forecast(row: Service) -> str:
    today = date.today()
    parts = []
    if row.expires:
        days = (type(today).fromisoformat(row.expires) - today).days
        parts.append(f"до последнего дня: {days} дн." if days > 0 else "последний день сегодня" if not days else EXPIRED)
    if row.remaining is not None:
        parts.append(f"осталось запросов по ответу: {row.remaining}")
    if row.tokens is not None:
        parts.append(f"токенов сегодня: {row.tokens}")
    totals = [v["tokens"] for d, v in row.history.items() if d < today.isoformat() and "tokens" in v]
    if len(totals) >= 2:
        parts.append(f"в среднем за {len(totals)} дн. с данными: {sum(totals) / len(totals):.0f} токенов в день")
    else:
        parts.append("мало данных о расходе")
    week = (today - timedelta(days=6)).isoformat()
    rests = sum(v.get("rests", 0) for d, v in row.history.items() if d >= week)
    if rests:
        parts.append(f"перерывов за неделю: {rests}, сегодня: {row.history.get(today.isoformat(), {}).get('rests', 0)}")
    if not row.expires:
        parts.append("срок неизвестен")
    return ", ".join(parts)


def summary() -> dict:
    """Общедоступная сводка без ключей и адресов."""
    try:
        got = json.loads((STATE / "pantry-summary.json").read_text())
        rows = [Service(**{k: item[k] for k in FIELDS if k in item}, url="", key="") for item in got["services"]]
        last = got["last"]
    except (OSError, ValueError, KeyError, TypeError):          # сводка не повод ронять «как дела»
        return {"last": None, "services": []}
    for row in rows:                           # отдых мог кончиться, а срок выйти уже после записи
        row.refresh()
    _gate_state(rows)
    public = [{k: getattr(r, k) for k in FIELDS} | {"forecast": forecast(r)} for r in rows]
    return {"last": last, "services": public}


def live(stock: dict | None = None) -> str:
    """Имя ключа, на котором агент может работать прямо сейчас. С ним местную нейросеть ждать незачем."""
    if stock is None:
        stock = summary()
    return next((str(r["name"]) for r in stock["services"] if r["state"] == LIVE), "")


def needs_replacement(rows: list[dict]) -> bool:
    if sum(r["state"] == LIVE for r in rows) > 1:
        return False
    today = date.today()
    cutoff = (today + timedelta(days=3)).isoformat()
    return any(r["state"] not in (LIVE, REST) or (r.get("expires") or cutoff) < cutoff
               or r.get("history", {}).get(today.isoformat(), {}).get("rests", 0) >= 3 for r in rows)


HEADLINE = "Пора искать замену ключу"
ALERT = HEADLINE + ". Открой Кладовую."


def replacements() -> list[dict]:
    from . import finds

    try:
        return finds.welcome(replacements=True)
    except (sqlite3.Error, OSError, ValueError, TypeError, TropoError):
        return []


def warning(*, offers: bool = True) -> str:
    if not needs_replacement(summary()["services"]):
        return ""
    if not offers:
        return ALERT
    from . import finds

    return ALERT + "".join(f"\n  {r['name']}. " + finds.command({"url": r["page"], "connect": r})
                           for r in replacements())


def stock() -> dict:
    got = summary()
    if needs_replacement(got["services"]):
        got["offers"] = replacements()
        got["alert"] = HEADLINE
        if not got["offers"]:
            got["alert"] += ". Подходящих находок пока нет."
    return got


def recent(path: Path, interval: int) -> bool:
    try:
        return time.time() - path.stat().st_mtime < interval
    except OSError:
        return False


def daily_check() -> None:
    # Обновить старую сводку и убрать давние записи даже у ключей, которые не используются.
    if _snapshot():
        monitor()


def monitor() -> None:
    """Общая для обхода и запросов пауза. Не держим замок ключей во время уведомления."""
    if not needs_replacement(summary()["services"]):
        return
    with suppress(OSError), (_home() / "alert.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        notice = _home() / "notified"
        if not recent(notice, 86400) and sh(str(LIB / "as-person"), str(LIB / "notify"), ALERT, timeout=15).ok:
            notice.touch(mode=0o600)


HICCUP = ("ошибка", "нет ответа или ответ не по форме")          # сервис споткнулся, ключ ни при чём
PAUSES = (2, 6)
PATIENCE = 60                                  # дольше минуты молча не ждём


def _retry(value: str) -> float:
    if value and re.fullmatch(r"[0-9]+", value):
        return min(int(value.lstrip("0")[:6] or "0"), 86400)
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        return max(0, min(when.timestamp() - time.time(), 86400))
    except (TypeError, ValueError, OverflowError, OSError):
        return 3600


def _spent(raw: bytes) -> bool:
    """429 бывает двух видов: «помедленнее» и «лимит выбран». Смотрим только на код ошибки, её текст не читаем."""
    try:
        error = json.loads(raw)["error"]
        return any(w in f"{error.get('code')} {error.get('type')}".lower() for w in ("quota", "daily"))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return False


def _failed(row: Service, code: int, retry: str | None, spent: bool = False) -> None:
    row.state, row.until = REST, 0
    if code in (401, 403):
        row.state = "ключ не подходит"
    elif code == 402:
        row.state = "кончился"
    if row.state != REST:
        row.reason = "лимит кончился" if code == 402 else row.state
    elif code == 429:
        row.until = time.time() + _retry(retry or "")
        row.reason = (f"{'лимит кончился, проверю снова' if spent else 'слишком много запросов, отдыхает до'}"
                      f" {time.strftime('%d.%m %H:%M', time.localtime(row.until))}")
    elif code in (400, 404, 422):
        row.until = time.time() + 3600
        row.reason = f"не подошёл, ошибка {code}"
    else:
        row.until = time.time() + 300
        row.reason = f"{HICCUP[0]} {code}" if code else HICCUP[1]


def _stop(sock: socket.socket) -> None:
    with suppress(OSError):
        sock.shutdown(socket.SHUT_RDWR)


def _tokens(usage) -> int | None:
    if not isinstance(usage, dict):
        return None
    total = usage.get("total_tokens")
    if type(total) is int and total >= 0:
        return total
    for first, second in (("prompt_tokens", "completion_tokens"), ("input_tokens", "output_tokens")):
        a, b = usage.get(first), usage.get(second)
        if type(a) is int and type(b) is int and min(a, b) >= 0:
            return a + b
    return None


@contextmanager
def post(row, path, body, deadline, connection, encode, *, gate=False):
    """Общий срок на ответ и повторы после отказа в конкретном поле. Перенаправлений нет."""
    _validate(row.url, row.key)
    url = urlsplit(row.url)
    headers = {"Content-Type": "application/json"}
    if row.key or gate:
        headers["Authorization"] = f"Bearer {row.key}"
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError
        conn = connection(url.hostname, url.port, timeout=left)
        try:
            conn.connect()
            # HTTP/1.0 может закрыть исходный сокет уже при чтении заголовков.
            with socket.socket(fileno=os.dup(conn.sock.fileno())) as guard:
                timer = threading.Timer(max(0, deadline - time.monotonic()), _stop, args=(guard,))
                timer.start()
                try:
                    conn.request("POST", url.path.rstrip("/") + path, encode(body), headers)
                    with conn.getresponse() as response:
                        if (response.status == 400 and url.hostname == "api.openai.com"
                                and oblako.adjust(row, path, body, response.read(4096))):
                            continue
                        yield response
                        return
                finally:
                    timer.cancel()
        finally:
            conn.close()


def request(row: Service, messages: list[dict[str, str]], schema: dict | None, timeout: float,
            valid: Callable[[str], bool] | None = None) -> str | None:
    """Текст ошибок сервиса человеку не показываем: в нём бывает ключ."""
    # До _save на копии лежит только расход этого запроса.
    row.usage_day, row.tokens = "", None
    url = urlsplit(row.url)
    connection = HTTPSConnection if url.scheme == "https" else HTTPConnection
    body = {"model": row.model, "messages": messages, "temperature": 0.2, "max_tokens": 1500}
    if schema:
        body["response_format"] = {"type": "json_object"}
    path, body = oblako.prepare(row, body)
    deadline = time.monotonic() + timeout
    try:
        with post(row, path, body, deadline, connection, lambda data: json.dumps(data).encode()) as response:
            left = response.getheader("x-ratelimit-remaining-requests", "")
            row.remaining = int(left) if re.fullmatch(r"[0-9]{1,18}", left) else None
            if response.status != 200:
                spent = response.status == 429 and _spent(response.read(4096))
                _failed(row, response.status, response.getheader("Retry-After"), spent)
                return None
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE or time.monotonic() >= deadline:
                raise ValueError
            result = json.loads(raw)
            if path == oblako.RESPONSES:
                result = oblako.answer(result, row)
            after_response.get()(body, result)
            if isinstance(result, dict) and (tokens := _tokens(result.get("usage"))) is not None:
                row.usage_day, row.tokens = date.today().isoformat(), tokens
            text = result["choices"][0]["message"]["content"]
            if not isinstance(text, str) or not text.strip() or (row.key and row.key in text) or (valid and not valid(text)):
                raise ValueError
            row.state, row.until, row.reason, row.last_ok = LIVE, 0, "", time.time()
            return text
    except (OSError, HTTPException, ValueError, KeyError, IndexError, TypeError, RecursionError, OverflowError):
        _failed(row, 0, None)
        return None


def _save(row: Service, used: bool = False) -> None:
    # За время ответа человек мог удалить или переставить сервис.
    with _edit() as (data, rows):
        for i, current in enumerate(rows):
            if current.id == row.id:
                row.history = current.history
                if row.state == REST:
                    counts = row.history.setdefault(date.today().isoformat(), {})
                    counts["rests"] = counts.get("rests", 0) + 1
                if row.tokens is not None and row.usage_day == date.today().isoformat():
                    row.tokens += current.tokens or 0
                else:
                    row.usage_day, row.tokens = current.usage_day, current.tokens
                row.refresh()
                rows[i] = row
                if used:
                    data["last"] = row.id
                break
    monitor()


def check(number: int) -> tuple[bool, str, float]:
    row = _find(_snapshot(), number)
    start = time.monotonic()
    ok = row.state != EXPIRED and request(row, HELLO, None, TIMEOUT) is not None
    elapsed = time.monotonic() - start
    if row.state != EXPIRED:
        _save(row)
    return ok, row.model, elapsed


def try_services(messages: list[dict[str, str]], schema: dict | None, timeout: float,
                 valid: Callable[[str], bool]) -> tuple[bool, str | None]:
    """Спросить по очереди. О смене говорим один раз: мёртвый сервис в следующий раз пропустим молча."""
    rows = _snapshot()
    last = summary()["last"] if rows else None
    lost = []
    for row in rows:
        row.refresh()
    for i, row in enumerate(rows):
        if row.state == LIVE:
            before_request.get()()
            start = time.monotonic()
            text = request(row, messages, schema, min(timeout, TIMEOUT), valid)
            for pause in PAUSES:               # заменить некем, а сбой минутный: переспросим, а не бросим дело на полпути
                if text is not None or any(other.state == LIVE for other in rows[i + 1:]):
                    break
                if row.reason.startswith(HICCUP):
                    if time.monotonic() - start > 30:
                        break
                elif row.state == REST and row.until - time.time() <= PATIENCE:
                    pause = max(0, row.until - time.time()) + 1
                    listen(f"{row.name} просит подождать, продолжу через {pause:.0f} с.")
                else:
                    break
                _save(row)
                time.sleep(pause)
                before_request.get()()         # повтор тоже тратит токены просьбы
                start = time.monotonic()
                text = request(row, messages, schema, min(timeout, TIMEOUT), valid)
            _save(row, text is not None)
            if text is not None:
                if lost or last not in (None, row.id):
                    listen(" ".join([*lost, f"Дальше работает {row.name}."]))
                return True, text
            lost.append(f"{row.name}: {row.reason}.")
    if lost:
        listen(" ".join(lost))
    return bool(rows), None


def used_default() -> None:
    with _edit() as (data, _):
        before, data["last"] = data["last"], DEFAULT
    if before != DEFAULT:
        listen("Дальше работает нейросеть из настроек.")
