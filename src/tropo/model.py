"""Нейросеть агента: выбор под железо, загрузка и разговор с ней.

По умолчанию это локальная модель в Ollama, наружу ничего не уходит. Можно указать любой
сервис с интерфейсом OpenAI и свой ключ, тогда журналы и настройки уходят этому сервису.
"""

from __future__ import annotations

import contextlib
import json
import re
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from typing import Any

from . import pantry
from .base import SHARE, STATE, TropoError, load_config, sh, write_atomic

CHOSEN = STATE / "model"
AGREED = STATE / "model-agreed"      # человек согласился качать. Без этой метки служба tropo-setup не запускается
LOADING = STATE / "model-loading"    # сколько скачано: пишет загрузка, читает окно
_spoke = {"weak": False}


def memory_gb() -> tuple[float, float]:
    """Сколько оперативной памяти и сколько памяти у самой большой видеокарты."""
    ram = 0.0
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemTotal:"):
            ram = int(line.split()[1]) / 1e6
    vram = [0.0]
    for p in Path("/sys/class/drm").glob("card*/device/mem_info_vram_total"):
        vram.append(int(p.read_text()) / 1e9)
    r = sh("nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits", timeout=20)
    if r.ok:
        vram += [int(x) * 2**20 / 1e9 for x in r.out.split() if x.isdigit()]     # мебибайты
    return ram, max(vram)


def pick(ram: float, vram: float) -> dict[str, Any]:
    """Самая сильная модель из models.toml, которая помещается."""
    table = tomllib.loads((SHARE / "models.toml").read_text())["model"]
    fit = [m for m in table if ram >= m.get("ram", 0) and vram >= m.get("vram", 0)]
    return fit[0] if fit else table[-1]


def only_talks(mine: str | None = None) -> bool:
    """Местной нейросети хватает лишь на разговор: repair = false в models.toml. Менять систему ей не даём."""
    conf = load_config()["model"]
    if conf["provider"] != "ollama":
        return False
    table = tomllib.loads((SHARE / "models.toml").read_text())["model"]
    if mine is None or conf["name"] != "auto" or CHOSEN.exists():
        mine = selection(conf)[0]
    return any(m["name"] == mine and not m.get("repair", True) for m in table)


def weak() -> bool:
    """Последний ответ дала такая нейросеть. Ключ из кладовой может кончиться посреди дела, поэтому смотрим каждый раз."""
    return _spoke["weak"]


def progress() -> str:
    """Сколько уже скачано, словами. Пусто: не качается или загрузчик ещё не сказал."""
    try:
        got = json.loads(LOADING.read_text())
        done, total = float(got["done"]), float(got["total"])
        return f"{min(99, int(100 * done / total))}% из {total / 1e9:.1f} ГБ".replace(".", ",") if waiting() else ""
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
        return ""


def name() -> str:
    return selection(load_config()["model"])[0]


def selection(conf: dict) -> tuple[str, dict | None]:
    """Имя и, если подбирали по железу, та же строка каталога для размера загрузки."""
    if conf["name"] != "auto":
        return str(conf["name"]), None
    if CHOSEN.exists():
        return CHOSEN.read_text().strip(), None
    best = pick(*memory_gb())
    # Пока ждали nvidia-smi, загрузка могла закончиться.
    if CHOSEN.exists():
        return CHOSEN.read_text().strip(), best
    return str(best["name"]), best


def waiting() -> bool:
    """Модель выбрана под железо, но ещё не скачана."""
    conf = load_config()["model"]
    return conf["provider"] == "ollama" and conf["name"] == "auto" and not CHOSEN.exists()


def loading() -> bool:
    """Качается с согласия человека."""
    return waiting() and AGREED.exists()


def offer(best: dict | None = None) -> str:
    """Сколько придётся скачать, словами. Пусто: спрашивать не о чем. Сами не качаем: у человека может быть мобильный интернет."""
    return size(best or pick(*memory_gb())) if waiting() and not AGREED.exists() else ""


def size(row: dict[str, Any]) -> str:
    return f"{row['gb']:g} ГБ".replace(".", ",")


def _post(url: str, body: dict, headers: dict[str, str], timeout: int) -> Any:
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **headers})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        with e:
            data = e.read(4 * 400)  # до четырёх байт на букву UTF-8
            # read(n) в отличие от read() молча возвращает оборванный ответ.
            if len(data) < 4 * 400 and (missing := getattr(e.fp, "length", None)):
                raise IncompleteRead(data, missing) from e
            text = data.decode(errors="replace")[:400]
        if e.code == 404 and "model" in text:
            raise TropoError(f"Модель {body.get('model')} ещё не скачана. Скачать: sudo tropo model auto") from e
        raise TropoError(f"Нейросеть ответила ошибкой {e.code}: {text}") from e
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise TropoError(f"Нейросеть не отвечает по адресу {url}: {e}") from e


def pull(model: str, tell: Callable[[str], None]) -> None:
    """Скачать модель в Ollama и показывать, сколько осталось."""
    url = load_config()["model"]["url"].rstrip("/")
    if CHOSEN.exists() and (old := CHOSEN.read_text().strip()) != model:
        with contextlib.suppress(TropoError):  # освобождаем память от прежней модели
            _post(f"{url}/api/generate", {"model": old, "keep_alive": 0}, {}, 60).close()
    last = shown = -1
    table = tomllib.loads((SHARE / "models.toml").read_text())["model"]
    whole = next((m["gb"] * 1e9 for m in table if m["name"] == model), 0)      # Ollama говорит о частях по очереди
    parts: dict[str, tuple[int, int]] = {}
    with _post(f"{url}/api/pull", {"model": model}, {}, 900) as r:
        for raw in r:
            msg = json.loads(raw)
            if "error" in msg:
                raise TropoError(f"Модель {model} не скачалась: {msg['error']}")
            if msg.get("status") == "success":
                break
            total = msg.get("total") or 0
            if total and msg.get("digest"):
                parts[msg["digest"]] = (msg.get("completed") or 0, total)
                done, size_ = (sum(x) for x in zip(*parts.values(), strict=True))
                size_ = max(size_, whole)
                if int(100 * done / size_) != shown:
                    shown = int(100 * done / size_)
                    write_atomic(LOADING, json.dumps({"done": done, "total": size_}))
            if total > 50_000_000:
                pct = int(100 * msg.get("completed", 0) / total)
                if pct // 10 != last:
                    last = pct // 10
                    tell(f"{model}: {pct}% из {total / 1e9:.1f} ГБ")
        else:
            raise TropoError(f"Загрузка модели {model} прервалась. Повтори загрузку.")
    write_atomic(CHOSEN, model + "\n")
    LOADING.unlink(missing_ok=True)


def _json(text: str) -> dict | None:
    """Достать первый целый JSON-объект, даже если вокруг него болтовня."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    dec = json.JSONDecoder()
    for m in re.finditer(r"\{", text):
        try:
            got, _ = dec.raw_decode(text[m.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(got, dict):
            return got
    return None


def _answer(text: str, schema: dict) -> dict | None:
    from .actions import ALL

    got = _json(text)
    if got is None:
        return None
    required = schema.get("required", [])
    if required == ["why", "action", "args"]:
        # Восстанавливаем только очевидные пропуски при просмотре и завершении.
        name = got.get("action")
        if isinstance(name, str) and name in schema.get("properties", {}).get("action", {}).get("enum", []):
            if name == "finish" and isinstance(got.get("why"), str) and got["why"].strip():
                got.setdefault("args", {})
            if name == "finish" and isinstance(got.get("args"), dict) and got["args"].get("summary"):
                got.setdefault("why", "")
            if name in ALL and not ALL[name].change:
                got.setdefault("why", "")
                if not ALL[name].params:
                    got.setdefault("args", {})
    return got if all(k in got for k in required) else None


def chat(messages: list[dict[str, str]], schema: dict | None = None, timeout: int = 600) -> str:
    def valid(text: str) -> bool:
        if not schema:
            return True
        return _answer(text, schema) is not None

    _spoke["weak"] = False
    stocked, answer = pantry.try_services(messages, schema, timeout, valid)
    if answer is not None:
        return answer
    if not stocked:
        return _default(load_config()["model"], messages, schema, timeout)

    conf = {}
    hint = ""
    try:
        conf = load_config().get("model", {})
        if conf.get("url") and conf.get("provider") and conf.get("name"):
            answer = _default(conf, messages, schema, timeout)
    except TropoError as error:
        if isinstance(error.__cause__, urllib.error.HTTPError):
            code = error.__cause__.code
            if conf.get("provider") == "ollama" and code == 404 and str(error).startswith("Модель "):
                hint = str(error)
            else:
                hint = f"Нейросеть из agent.toml ответила ошибкой {code}."
    except (OSError, HTTPException, ValueError, KeyError, TypeError, IndexError, RecursionError):
        pass
    if answer is not None:
        pantry.used_default()
        return answer
    message = "Нет доступных нейросетей. Проверь ключи в кладовой или настрой модель в agent.toml."
    raise TropoError(f"{message} {hint}".strip())


def _default(conf: dict, messages: list[dict[str, str]], schema: dict | None, timeout: int) -> str:
    url = str(conf["url"]).rstrip("/")
    if conf["provider"] == "ollama":
        body: dict[str, Any] = {"model": name(), "messages": messages, "stream": False, "think": False,
                                "keep_alive": "2m", "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": 1500}}
        if schema:
            body["format"] = schema
        pantry.before_request.get()()
        with _post(f"{url}/api/chat", body, {}, timeout) as r:
            result = json.load(r)
            pantry.after_response.get()(body, result)
            _spoke["weak"] = only_talks()
            return str(result["message"]["content"])
    key = Path(conf["key_file"])
    try:
        head = {"Authorization": f"Bearer {key.read_text().strip()}"} if key.exists() else {}
    except PermissionError as e:
        raise TropoError(f"Ключ {key} доступен только через sudo") from e
    body = {"model": name(), "messages": messages, "temperature": 0.2, "max_tokens": 1500}
    if schema:
        body["response_format"] = {"type": "json_object"}
    pantry.before_request.get()()
    with _post(f"{url}/chat/completions", body, head, timeout) as r:
        result = json.load(r)
        pantry.after_response.get()(body, result)
        return str(result["choices"][0]["message"]["content"])


class InvalidAnswer(TropoError):
    """Модель доступна, но не соблюла схему."""


def ask_json(messages: list[dict[str, str]], schema: dict, tries: int = 3) -> dict:
    """Ответ нейросети как объект. Некоторые модели не слушаются схемы, поэтому переспрашиваем."""
    talk = list(messages)
    for _ in range(tries):
        text = chat(talk, schema)
        got = _answer(text, schema)
        if got is not None:
            return got
        talk += [{"role": "assistant", "content": text[:1000]},
                 {"role": "user", "content": f"Answer with one JSON object with keys {schema['required']}, nothing else."}]
    raise InvalidAnswer("Нейросеть три раза ответила не по форме. Возьми модель побольше: sudo tropo model <имя>")
