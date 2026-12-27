"""Команды центра и узла. Запускать из папки set: python3 -m tropo_set"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

from .book import MAX_WAIT, Book, Refused, load_prices
from .brain import Dead, Ollama
from .link import LOCAL, PORT, Link, Offline, certificate
from .node import Node
from .web import HOST, Centre

PRICES = Path(__file__).resolve().parents[1] / "models.toml"


def main() -> int:
    top = argparse.ArgumentParser(prog="python3 -m tropo_set", description="Общая сеть «Поделиться мощностью».")
    top.add_argument("--db", default="centre.db", type=Path, help="файл с книгой центра")
    top.add_argument("--centre", default=os.environ.get("TROPO_CENTRE", LOCAL), metavar="АДРЕС",
                     help="где центр, если он на другом компьютере; можно положить в TROPO_CENTRE")
    subs = top.add_subparsers(dest="cmd", required=True, metavar="команда")
    p = subs.add_parser("demo", help="показать всё сразу: центр, двое людей, вопрос, ответ и баллы")
    p.add_argument("--real", action="store_true", help="отвечает настоящая нейросеть из Ollama на этом компьютере")
    p = subs.add_parser("centre", help="запустить центр")
    p.add_argument("--port", default=PORT, type=int)
    p.add_argument("--listen", metavar="АДРЕС", help="адрес этого компьютера в домашней сети, чтобы пускать другие компьютеры")
    p = subs.add_parser("person", help="центр: новый участник, печатает его ключ")
    p.add_argument("name")
    p = subs.add_parser("newkey", help="центр: новый ключ участника, старый перестаёт работать")
    p.add_argument("name")
    p = subs.add_parser("forget", help="центр: отключить компьютер участника насовсем")
    p.add_argument("name")
    p.add_argument("computer")
    p = subs.add_parser("give", help="центр: выдать баллы")
    p.add_argument("name")
    p.add_argument("points", type=int)
    subs.add_parser("state", help="центр: у кого сколько баллов и сходится ли счёт")
    p = subs.add_parser("computer", help="участник: подключить компьютер, печатает его ключ")
    p.add_argument("name")
    p = subs.add_parser("node", help="узел, ключ компьютера в TROPO_KEY. Нужна запущенная Ollama")
    p.add_argument("--share", type=int, default=10, help="сколько процентов времени отдавать")
    p.add_argument("--fake", action="store_true", help="без нейросети, ответы учебные")
    p = subs.add_parser("ask", help="участник: спросить сеть, ключ участника в TROPO_KEY")
    p.add_argument("model")
    p.add_argument("text")
    p.add_argument("--own", action="store_true", help="только на своих компьютерах, бесплатно")
    a = top.parse_args()

    try:
        match a.cmd:
            case "demo":
                return demo(a.real)
            case "centre" | "person" | "newkey" | "forget" | "give" | "state":
                return centre(a)
            case "computer":
                print(Link(_key(), a.centre)("me/node", name=a.name)["key"])
            case "node":
                return node(_node(Link(_key(), a.centre), not a.fake), a.share)
            case "ask":
                print(ask(Link(_key(), a.centre), a.model, a.text, a.own))
    except (Refused, Offline, Dead) as e:
        print(e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        pass
    return 0


def _key() -> str:
    key = os.environ.get("TROPO_KEY", "")
    if not key:
        raise Refused("key", "Положи ключ в переменную TROPO_KEY.")
    return key


def centre(a: argparse.Namespace) -> int:
    book = Book(a.db, load_prices(PRICES))
    match a.cmd:
        case "centre":
            pem = a.db.with_suffix(".pem") if a.listen else None
            mark = "#" + certificate(pem) if pem else ""
            host = a.listen or HOST
            server = Centre(book, a.port, host, pem)
            print(f"Центр работает, книга в {a.db}. Остановить: Ctrl+C\nАдрес: {host}:{server.port}{mark}", flush=True)
            server.serve_forever()
        case "person":
            print(book.add_person(a.name))
        case "newkey":
            print(book.new_key(a.name))
        case "forget":
            book.forget(a.name, a.computer)
            print(f"Компьютер «{a.computer}» отключён.")
        case "give":
            print(f"{a.name}: теперь {book.give(a.name, a.points)}")
        case "state":
            for p in book.people():
                print(f"{p['name']}: {p['points']}, отложено {p['held']}")
            bad = book.check()
            print("\n".join(bad) or "Счёт сходится.")
            return 1 if bad else 0
    return 0


def _node(link: Link, real: bool) -> Node:
    prices = load_prices(PRICES)
    if not real:
        return Node(link, list(prices))
    brain = Ollama()
    return Node(link, brain.models(prices), brain, brain.free)


def node(me: Node, share: int) -> int:
    me.start(share)
    print(f"Узел включён, доля {share} %. Остановить: Ctrl+C", flush=True)
    try:
        said = me.note
        while me.on:
            threading.Event().wait(1)
            if me.note != said:
                print(said := me.note, flush=True)
    finally:
        me.stop()
    return 1    # сюда попадаем, только если центр закрыл вход


def ask(link: Link, model: str, text: str, own: bool = False) -> str:
    """Спросить и дождаться конца. Номер вопроса один на все повторы, поэтому обрыв связи не спишет баллы дважды."""
    number, got = uuid.uuid4().hex, None
    while got is None:
        try:
            got = link("ask", ask=number, model=model, prompt=text, own=own)
        except Offline as e:
            print(e, file=sys.stderr)
            threading.Event().wait(2)
    while True:
        try:
            job = link("ask/look", timeout=MAX_WAIT + 10, id=got["id"], wait=MAX_WAIT)
        except Offline:
            threading.Event().wait(2)
            continue
        if job["state"] == "done" and job["answer"] is not None:
            return str(job["answer"])
        if job["state"] not in ("queued", "running"):
            raise Refused("failed", job["text"])


def demo(real: bool) -> int:
    """Вся сеть в одном окне. Книга временная, после показа стирается."""
    prices = load_prices(PRICES)
    model = min(Ollama().models(prices), key=prices.__getitem__) if real else "qwen3.5:4b"
    with tempfile.TemporaryDirectory() as tmp:
        book = Book(Path(tmp) / "centre.db", prices)
        server = Centre(book, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        here = f"{HOST}:{server.port}"
        asya, borya = (Link(book.add_person(n), here) for n in ("Ася", "Боря"))
        book.give("Ася", 10)

        def score(when: str) -> None:
            print(f"  {when}: " + ", ".join(f"{p['name']} {p['points']} (отложено {p['held']})" for p in book.people()))

        print("Центр запущен. У Аси 10 баллов и слабый ноутбук, у Бори мощный компьютер.")
        got = asya("ask", ask="1", model=model, prompt="Почему небо синее? Ответь двумя предложениями.")
        print(f"Ася спросила сеть. Модель {model}, цена {got['price']}, свободных компьютеров {got['ready']}.")
        score("баллы")
        me = _node(Link(borya("me/node", name="Большой")["key"], here), real)
        me.start(100)
        print("Боря нажал «Поделиться мощностью»." + (" Нейросеть думает." if real else ""), flush=True)
        began = time.monotonic()
        while (job := asya("ask/look", timeout=MAX_WAIT + 10, id=got["id"], wait=MAX_WAIT))["state"] in ("queued", "running"):
            if me.fails or not me.on:
                raise Dead(me.note)
        print(f"Асе пришло через {time.monotonic() - began:.0f} с:", job["answer"] or job["text"])
        score("баллы")
        me.stop()
        print("Боря нажал «Стоп».")
        late = asya("ask", ask="2", model=model, prompt="А трава почему зелёная?")
        print(f"Ася спросила ещё раз, свободных компьютеров {late['ready']}.")
        asya("ask/cancel", id=late["id"])
        print("Передумала и отменила.")
        score("баллы")
        bad = book.check()
        print("\n".join(bad) or "Счёт сходится.")
        server.shutdown()
        server.server_close()
        book.close()
        return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
