"""Единственная рука малыша с правами root. Пароль не спрашивает, поэтому умеет ровно четыре вещи и каждую проверяет сама.

Зовёт её pkexec. Polkit пускает только того, кто сидит за этим компьютером (src/share/hand.policy), а здесь проверяем,
что он хозяин, то есть состоит в wheel. Polkit этого не знает: для него гость за клавиатурой такой же человек.
Позвать её может любая программа хозяина, не только малыш, и вопроса «Да или нет» та не задаст.
Поэтому за дверью нет ничего, что нельзя вернуть:
- поставить программу с окном из каталога Arch. Служебные пакеты и чужие хранилища не ставит;
- удалить такую же программу. Систему, драйверы и службы не удаляет;
- перезапустить службу из знакомых или упавшую. Вход, сеть и откат не трогает;
- отменить последнее, что сделала сама.
Меняет систему движок: снимок, проверка, возврат, если стало хуже.
"""
import json
import os
import sys

from .. import actions, engine, health, journal, programs
from ..base import TropoError
from . import AUTHOR, STRANGER, owner


def _program(args: dict) -> dict:
    out = actions.check_package(args)
    if not programs.windowed(out["package"]):
        raise actions.Refused(f"{out['package']}: это не программа с окном. Такое ставят и удаляют в окне «Тропо», с паролем")
    return out


def _install(args: dict) -> dict:
    return actions.ALL["install_package"].check(_program(args))


def _remove(args: dict) -> dict:
    return actions.ALL["remove_package"].check(_program(args))


def _restart(args: dict) -> dict:
    out = actions.check_unit_stop(args)
    if not actions.service(out["unit"]) and out["unit"] not in health.failed_units():
        raise actions.Refused(f"{out['unit']}: такую службу без пароля не перезапускаю")
    return out


def _undo(args: dict) -> dict:
    mine = [row for row in journal.by_author(AUTHOR) if row["status"] == "done"]
    if not mine or mine[-1]["id"] != args.get("id"):
        raise actions.Refused("Отменяю только последнее, что сделал сам. Остальное отменяют в окне «Тропо»")
    return {"id": mine[-1]["id"]}


CHECKS = {"install_package": _install, "remove_package": _remove, "restart_unit": _restart, "undo": _undo}


def work(name: str, args: dict) -> dict:
    try:
        if name not in CHECKS or not isinstance(args, dict):
            return {"ok": False}
        args = CHECKS[name](args if name == "undo" else {k: str(v) for k, v in args.items()})
        if name == "undo":
            engine.undo(args["id"])
            return {"ok": True, "proven": True}
        done = engine.apply([(name, args)], "просьба малышу на столе", "человек нажал «Да»", AUTHOR)
        return {"ok": done.ok, "id": done.id, "proven": actions.proven([(name, args)]) if done.ok else None}
    except engine.NoReturnPoint:
        return {"ok": False, "why": "Снимок системы не вышел, поэтому ничего не менял."}
    except (TropoError, actions.Refused) as error:
        return {"ok": False, "why": str(error)}


def main() -> None:
    if os.geteuid() or not os.environ.get("PKEXEC_UID"):
        raise SystemExit("Эту команду зовёт малыш Тропо через pkexec.")
    who = os.environ["PKEXEC_UID"]
    if not (who.isdecimal() and owner(int(who))):
        print("\n" + json.dumps({"ok": False, "why": STRANGER}, ensure_ascii=False))
        return
    try:
        name, args = json.loads(sys.stdin.read(4096))
    except (ValueError, TypeError):
        raise SystemExit(2) from None
    print("\n" + json.dumps(work(name, args), ensure_ascii=False))
