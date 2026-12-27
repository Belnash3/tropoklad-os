"""Свой репозиторий. Отдельные базы, кэш и доверенные ключи на одну проверку."""

import re
import tempfile
from pathlib import Path

from .base import ETC, SHARE, Done, sh

ROOT = Path("/")
ARCH = ("pacman",)
OFFLINE = "Сейчас не удалось проверить обновления Тропо. Попробую позже."
FORGED = "Обновление Тропо подписано не нашим ключом. Ничего не ставил."


def source() -> str:
    brand = SHARE / "brand"
    if not brand.is_file():
        return ""
    match = re.search(r'^BRAND_REPO="(https://[\w.-]+(?::\d+)?(?:/[\w./~-]*)?|file:///[\w./~-]+)"$',
                      brand.read_text(), re.M)
    if not match or not all(keyfile(s).is_file() for s in (".gpg", "-trusted", "-revoked")):
        return ""
    return match[1]


def keyfile(suffix):
    return ROOT / "usr/share/pacman/keyrings" / ("tropoklad" + suffix)


def keys(work):
    trusted = {line.partition(":")[0].upper() for line in keyfile("-trusted").read_text().splitlines()}
    revoked = set(keyfile("-revoked").read_text().upper().split())
    allowed = [k for k in trusted - revoked if re.fullmatch("[A-F0-9]{40}", k)]
    if not allowed:
        return False
    # Даже другой доверенный ключ Arch не должен подходить для Тропо.
    gpg = ("gpg", "--homedir", str(work), "--batch", "--no-options", "--no-autostart")
    trust = work / "trust"
    trust.write_text("".join(f"{k}:6:\n" for k in allowed))
    return (sh(*gpg, "--no-default-keyring", "--keyring", str(keyfile(".gpg")),
               "--output", str(work / "selected"), "--export", *allowed).ok
            and sh(*gpg, "--import", str(work / "selected")).ok
            and sh(*gpg, "--import-ownertrust", str(trust)).ok)


CHECK = """
import importlib, pathlib, pkgutil, sys
app = pathlib.Path(sys.argv[1]) / 'usr/lib/tropo/app'
sys.path.insert(0, str(app))
import tropo
if pathlib.Path(tropo.__file__).parent != app / 'tropo':
    sys.exit(1)
for module in pkgutil.walk_packages(tropo.__path__, 'tropo.'):
    importlib.import_module(module.name)
from tropo.base import load_config
load_config()
"""


def healthy(root):
    env = {"TROPO_ETC": str(ETC), "TROPO_SHARE": str(root / "usr/share/tropo"),
           "TROPO_LIB": str(root / "usr/lib/tropo")}
    launcher = root / "usr/bin/tropo"
    return (sh("/usr/bin/python3", "-IB", "-c", CHECK, str(root), env=env).ok
            and bool(launcher.stat().st_mode & 0o111)
            and sh("/usr/bin/python3", "-IB", str(launcher), "--version", env=env).ok)


def version(cmd, *args):
    result = sh(*cmd, *args, errors=False)
    fields = result.out.split()
    if not result.ok or len(fields) != 2 or fields[0] != "tropoklad":
        raise ValueError("Не удалось определить версию Тропо.")
    return fields[1]


def needs(stage):
    """Чего новой версии не хватает из Arch. Наша настройка pacman других репозиториев не знает."""
    lines = (stage / ".PKGINFO").read_text().splitlines()
    deps = [line.removeprefix("depend = ") for line in lines if line.startswith("depend = ")]
    return sh(*ARCH, "-T", *deps, errors=False).out.split() if deps else []


def update(install=False) -> Done:
    try:
        if not (url := source()):
            return Done(0, "")
        with tempfile.TemporaryDirectory(prefix="tropo-repo-") as folder:
            return _check(Path(folder), url, install)
    except (OSError, ValueError):
        return Done(1, OFFLINE)


def _check(work, url, install):
    if not keys(work):
        return Done(1, "Не удалось проверить ключи Тропо.")
    options = "[options]\nArchitecture = auto\nSigLevel = Required TrustedOnly\nLocalFileSigLevel = Required TrustedOnly\n"
    config, remote = work / "pacman.conf", work / "repo.conf"
    config.write_text(options)          # раздел здесь не нужен: установщик оставил в системе неподписанную базу tropoklad
    remote.write_text(f"{options}[tropoklad]\nServer = {url}\n")
    pac = ("pacman", "--root", str(ROOT), "--config", str(config), "--gpgdir", str(work),
           "--cachedir", str(work), "--noconfirm")
    sync = (*pac, "--config", str(remote), "--dbpath", str(work), "--logfile", str(work / "log"))
    got = sh(*sync, "-Sy", timeout=45)
    if not got.ok:
        return Done(1, FORGED if re.search("signature|unknown trust|key .* is unknown", got.out) else OFFLINE)
    listing = sh(*sync, "-Sl", "tropoklad", errors=False)
    rows = [f[2] for line in listing.out.splitlines() if len(f := line.split()) >= 3 and f[1] == "tropoklad"]
    if not listing.ok or len(rows) != 1:
        return Done(1, "Не удалось проверить базу Тропо.")
    new = rows[0]
    old = version(pac, "-Q", "tropoklad")
    cmp = sh("vercmp", new, old)
    if cmp.ok and cmp.out.strip() == "0":
        return Done(0, "")
    if not cmp.ok or cmp.out.strip() != "1":
        return Done(1, "Пропустил старую версию Тропо.")
    if not install:
        return Done(0, new)
    if not sh(*sync, "-Swdd", "tropoklad/tropoklad", timeout=300).ok:
        return Done(1, "Не удалось получить проверенный пакет Тропо.")
    pkg, = [p for p in work.glob("tropoklad-*.pkg.tar*") if not p.name.endswith(".sig")]
    if version(pac, "-Qp", str(pkg)) != new:
        return Done(1, "Версия пакета отличается от базы.")
    stage = work / "stage"
    stage.mkdir()
    if not sh("bsdtar", "-xf", str(pkg), "-C", str(stage)).ok or not healthy(stage):
        return Done(1, "Новая версия Тропо не прошла проверку перед установкой.")
    if version(pac, "-Q", "tropoklad") != old:
        return Done(1, "За время проверки версия Тропо изменилась.")
    quiet = {"SNAP_PAC_SKIP": "y"}
    missing = needs(stage)
    if missing and not sh(*ARCH, "-S", "--asdeps", "--needed", "--noconfirm", *missing, timeout=1800, env=quiet).ok:
        return Done(1, "Не удалось поставить пакеты Arch, которые нужны новой версии Тропо.")
    result = sh(*pac, "-U", str(pkg), timeout=1800, env=quiet)
    if not result.ok or version(pac, "-Q", "tropoklad") != new or not healthy(ROOT):
        return Done(1, "Не удалось установить и запустить новую версию Тропо.")
    sh("systemctl", "try-restart", "tropo-gate.service", errors=False)      # остальные службы короткие, эта живёт долго
    return Done(0, f"Обновил Тропо до {new}.")
