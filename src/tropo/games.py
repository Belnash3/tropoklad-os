"""Подготовка Steam без изменения рабочей базы pacman."""

import re
import shutil
import tempfile
from pathlib import Path

from . import upgrade
from .base import LIB, TropoError, sh

CONF = Path("/etc/pacman.conf")
MIRRORS = b"/etc/pacman.d/mirrorlist"
HEADER = re.compile(rb"^[ \t]*#?[ \t]*\[([^\]]+)\][ \t]*(?:#.*)?$")


def multilib(old: bytes) -> bytes:
    lines = old.splitlines(keepends=True)
    nl = b"\r\n" if b"\r\n" in old else b"\n"
    include = b"Include = " + MIRRORS + nl
    headers = {i: m[1] for i, line in enumerate(lines) if (m := HEADER.fullmatch(line.rstrip(b"\r\n")))}
    starts = [i for i, name in headers.items() if name == b"multilib"]
    if not starts:
        gap = nl if old and not old.endswith(b"\n") else b""
        return old + gap + b"[multilib]" + nl + include
    if len(starts) != 1:
        raise ValueError("В pacman.conf несколько разделов multilib. Ничего не менял.")
    start = starts[0]
    mirror = None
    # Закомментированный заголовок не завершает действующий раздел для pacman.
    boundary = False
    for i in range(start + 1, len(lines)):
        line = lines[i].strip()
        commented = line.startswith(b"#")
        if i in headers:
            if not commented:
                break
            boundary = True
        if boundary and commented:
            continue
        entry = line.removeprefix(b"#").partition(b"#")[0].strip()
        if not entry or (commented and b"=" not in entry):
            continue
        key, _, value = entry.partition(b"=")
        if boundary or key.strip() != b"Include" or value.strip() != MIRRORS or mirror is not None:
            raise ValueError("В multilib чужой адрес или нестандартные настройки. Ничего не менял.")
        mirror = i
    for i in (start, mirror):
        if i is not None and lines[i].lstrip().startswith(b"#"):
            lines[i] = lines[i].replace(b"#", b"", 1)
    if mirror is None:
        if not lines[start].endswith(b"\n"):
            lines[start] += nl
        lines.insert(start + 1, include)
    return b"".join(lines)


def enabled():
    try:
        data = CONF.read_bytes()
        return multilib(data) == data
    except (OSError, ValueError):
        return False


DRIVERS = {"1002": ("vulkan-radeon", "amdvlk"), "8086": ("vulkan-intel",),
           "10de": ("nvidia-utils", "vulkan-nouveau")}
# Первый в списке ставим сам, если у карты нет никакого драйвера Vulkan. NVIDIA не трогаем: там нужен и модуль ядра.
PACKAGES = {"steam", "lib32-libxrandr", "vulkan-swrast", "lib32-mesa", "lib32-vulkan-swrast", "vulkan-radeon", "vulkan-intel"} | {
    "lib32-" + name for names in DRIVERS.values() for name in names}


def drivers(pci, installed, available):
    from . import pc

    cards = re.findall(r"\[03[0-9a-f]{2}\].*?\[([0-9a-f]{4}):([0-9a-f]{4})\]", pci.lower())
    packages, notes = [], []
    if any(m in pc.VIRTUAL for m, _ in cards):
        notes.append("Это виртуальная машина, игры в ней почти не пойдут.")
    for maker, chip in cards:
        if maker not in DRIVERS:
            continue
        names = [n for n in DRIVERS[maker] if n in installed]
        if maker == "10de" and int(chip, 16) < 0x1e00:
            names = [n for n in names if n != "nvidia-utils"]
        first = DRIVERS[maker][0]
        if not names and maker != "10de" and "lib32-" + first in available:
            packages.append(first)
            names = [first]
        pairs = ["lib32-" + n for n in names if "lib32-" + n in available]
        if not pairs:
            notes.append(f"Для видеокарты {pc.MAKERS[maker]} в Arch нет подходящего 32-битного драйвера. Игры могут не пойти.")
        packages.extend(pairs)
    if not packages:
        # Иначе pacman --noconfirm сам выберет первого поставщика vulkan-driver.
        if "lib32-vulkan-swrast" not in available:
            raise ValueError("Не нашёл подходящего 32-битного Vulkan. Игры могут не пойти.")
        notes.append("Картинку будет считать процессор, это медленно.")
        packages.extend(("vulkan-swrast", "lib32-vulkan-swrast"))
    if "mesa" in installed and "lib32-mesa" in available:
        packages.append("lib32-mesa")
    return list(dict.fromkeys(packages)), list(dict.fromkeys(notes))


def _query(*args):
    result = sh("pacman", *args, timeout=300)
    if not result.ok:
        raise TropoError(upgrade.explain(result.out))
    return result.out


def _installed_size(cmd, option, names):
    if not names:
        return 0
    info = _query(*cmd, option, *names)
    found = re.findall(r"^Installed Size\s*:\s*([\d.]+) (B|KiB|MiB|GiB)", info, re.M)
    if len(found) != len(names):
        raise ValueError("Не удалось узнать размер пакетов после установки.")
    return sum(float(n) * 1024 ** ("B", "KiB", "MiB", "GiB").index(unit) for n, unit in found)


def target(package):
    if package not in PACKAGES:
        raise ValueError("Неизвестный игровой пакет.")
    return ("extra/" if package.startswith("vulkan-") else "multilib/") + package


def _sizes(cmd, packages, installed):
    return _plan(cmd, packages, installed).describe()


def _plan(cmd, packages, installed):
    targets = [target(p) for p in packages]
    rows = _query(*cmd, "-Sup", "--needed", "--noconfirm", "--print-format", "%r/%n %s", *targets)
    sizes = {}
    for row in rows.splitlines():
        if match := re.fullmatch(r"([\w.+-]+/[\w@.+-]+) (\d+)", row):
            if packages and match[1].split('/')[0] not in ('core', 'extra', 'multilib'):
                raise ValueError('Не удалось проверить источник пакета.')
            sizes[match[1]] = int(match[2])
        elif "/" in row and not row.startswith(("warning:", "::")):
            raise ValueError("Не удалось проверить источник или размер пакетов.")
    replacing = {name.split("/")[1] for name in sizes} & installed
    unpacked = _installed_size(cmd, "-Si", sizes)
    delta = unpacked - _installed_size(cmd, "-Qi", replacing)
    plan = upgrade.Plan(len(sizes), sum(sizes.values()), unpacked, delta, upgrade.last_update(), upgrade.ignored())
    plan.check(packages)
    return plan


def official_config():
    config = multilib(CONF.read_bytes())
    for raw in config.splitlines():
        line = raw.partition(b"#")[0].strip()
        key, _, value = line.partition(b"=")
        if ((line.startswith(b"[") and line not in (b"[options]", b"[core]", b"[extra]", b"[multilib]"))
                or key.strip() in (b"Server", b"CacheServer")
                or (key.strip() == b"Include" and value.strip() != MIRRORS)):
            raise ValueError("В pacman.conf есть сторонние источники. Установку Steam не начал.")
    return config


def prepare(steam=False):
    upgrade.check()
    config = official_config() if steam else CONF.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        conf = root / "pacman.conf"
        conf.write_bytes(config)
        conf.chmod(0o600)
        root.chmod(0o711)  # загрузчик pacman работает от отдельного пользователя
        (root / "local").symlink_to("/var/lib/pacman/local")
        cmd = ("--config", str(conf), "--dbpath", tmp, "--logfile", "/dev/null")
        _query(*cmd, "-Syup", "--noconfirm")
        if not steam:
            return _plan(cmd, [], set(_query(*cmd, "-Qq").split())), [], []
        available = set(_query(*cmd, "-Slq", "multilib").split())
        installed = set(_query(*cmd, "-Qq").split())
        pci = sh("lspci", "-nn", errors=False).out
        packages, notes = drivers(pci, installed, available)
        if "lib32-libxrandr" in available:      # steam её не тянет, а без неё при первом запуске молча качает 500 МБ, без окна
            packages.append("lib32-libxrandr")
        packages.append("steam")
        if CONF.read_bytes() == config and installed.issuperset(packages):
            return None, [], ["Уже стоит: Steam. Он в меню приложений.", *notes]
        estimate = _plan(cmd, packages, installed)
    return estimate, packages, notes


def preview():
    estimate, packages, notes = prepare(True)
    if not packages:
        return [], ' '.join(notes)
    free = shutil.disk_usage("/").free
    if free < 20e9:
        notes.append(f"Мало места, свободно {free / 1e9:.1f} ГБ, меньше 20 ГБ.")
    notes.append("Самому Steam нужно около 2 ГБ, играм ещё больше")
    return packages, " ".join([estimate.describe(), *notes])


VULKAN_TOOLS = tuple(Path("/usr/bin") / name for name in ("vulkaninfo32", "vulkaninfo-32", "vulkaninfo"))


def vulkan32():
    for path in VULKAN_TOOLS:
        try:
            with path.open("rb") as exe:
                if exe.read(5) != b"\x7fELF\x01":
                    continue
        except OSError:
            continue
        result = sh(str(LIB / "as-person"), str(path), "--summary", errors=False)
        if result.ok and "deviceType" in result.out:
            return bool(re.search(r"deviceType\s*=\s*(?:PHYSICAL_DEVICE_TYPE_)?(?:DISCRETE|INTEGRATED|VIRTUAL)_GPU",
                                  result.out))
    return None
