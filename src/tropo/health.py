"""Проверка здоровья: сравниваем систему до изменения и после."""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass, field

from .base import sh


@dataclass(frozen=True)
class Health:
    failed: frozenset[str] = field(default_factory=frozenset)
    network: bool = True
    dns: bool = True
    packages_ok: bool = True
    free_gb: float = 0.0


def failed_units() -> list[str]:
    """Имена упавших служб. systemd может замолчать на пару секунд, пока перечитывает сам себя после обновления.
    Его сообщение об этом не имя службы: иначе мы откатили бы хорошее изменение."""
    for wait in (2, 3, 0):
        r = sh("systemctl", "list-units", "--state=failed", "--plain", "--no-legend", "--all")
        if r.ok:
            return sorted(line.split()[0] for line in r.out.splitlines() if line.strip())
        time.sleep(wait)
    return ["systemd"]


def probe() -> Health:
    route = sh("ip", "route", "show", "default").out.strip()
    return Health(
        failed=frozenset(failed_units()),
        network=bool(route),
        dns=sh("getent", "hosts", "archlinux.org", timeout=15).ok if route else False,
        packages_ok=sh("pacman", "-Dk", timeout=120).ok,
        free_gb=shutil.disk_usage("/").free / 1e9,
    )


def worse(before: Health, after: Health) -> list[str]:
    """Что стало хуже. Пустой список значит, что изменение можно оставить."""
    bad = [f"упала служба {u}" for u in sorted(after.failed - before.failed)]
    if before.network and not after.network:
        bad.append("пропала сеть")
    elif before.dns and not after.dns:
        bad.append("перестали открываться сайты (DNS)")
    if before.packages_ok and not after.packages_ok:
        bad.append("сломались зависимости пакетов")
    if after.free_gb < 1 <= before.free_gb:
        bad.append("кончилось место на диске")
    return bad


def baseline(value: Health) -> dict:
    return vars(value) | {'failed': sorted(value.failed)}


def restore(raw: str) -> Health:
    import json

    values = json.loads(raw)
    return Health(**(values | {'failed': frozenset(values['failed'])}))
