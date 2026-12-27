"""Проверки на загрузочной флешке и подготовка установки."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from contextlib import suppress
from pathlib import Path

OK = "работает"
LATER = "заработает после установки"
BAD = "не заработает"
UNKNOWN = "не смог проверить"
MODELS = Path(__file__).with_name("models.toml")
EFI = Path("/sys/firmware/efi")


def run(*args, timeout=8):
    try:
        result = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout,
                                env={**os.environ, "LC_ALL": "C.UTF-8", "TERM": "dumb"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode == 0:
        return re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", result.stdout)
    return None


def read(path):
    try:
        return Path(path).read_text().strip("\n")
    except (OSError, UnicodeError):
        return ""


def tree(*args):
    data = run("lsblk", "-Jb", "-o", "NAME,TYPE,SIZE,RO,FSTYPE,MOUNTPOINTS,LABEL", *args)
    try:
        return json.loads(data or "{}").get("blockdevices")
    except ValueError:
        return None


def walk(node):
    yield node
    for child in node.get("children", []):
        yield from walk(child)


def disks():
    nodes = tree()
    if nodes is None:
        return None
    result = {}
    for disk in nodes:
        if disk["type"] != "disk" or disk["ro"] or disk["size"] < 20 * 2**30:
            continue
        if re.match(r"zram|loop|fd", disk["name"]):
            continue
        # Включая флешку с несколькими разделами и вложенными устройствами.
        if any(n.get("fstype") == "iso9660" or (n.get("label") or "").startswith("TROPO_")
               or any((m or "").startswith("/run/archiso/") for m in n.get("mountpoints") or [])
               for n in walk(disk)):
            continue
        result[disk["name"]] = disk["size"]
    return result


def space():
    choices = disks()
    if choices is None:
        return UNKNOWN, ""
    if not choices:
        return BAD, "нет диска от 20 ГБ"
    return OK, ", ".join(f"{name} {size / 2**30:.0f} ГБ" for name, size in choices.items()) + " целиком"


def memory():
    found = re.search(r"MemTotal:\s+(\d+)", read("/proc/meminfo"))
    if not found:
        return UNKNOWN, ""
    ram = int(found[1]) / 1e6
    vram = max((int(n) / 1e9 for path in Path("/sys/class/drm").glob("card*/device/mem_info_vram_total")
                if (n := read(path)).isdigit()), default=0)
    for model in tomllib.loads(MODELS.read_text())["model"]:
        if ram >= model.get("ram", 0) and vram >= model.get("vram", 0):
            return OK, f"{ram:.1f}".replace(".", ",") + f" ГБ, местная нейросеть {model['name']}"
    return UNKNOWN, ""


def graphics():
    cards = []
    for block in re.split(r"\n(?=\S)", run("lspci", "-nnk") or ""):
        match = re.search(r"\[03..\].*?\[([0-9a-f]{4}):([0-9a-f]{4})\]", block)
        if not match:
            continue
        vendor, chip = match.groups()
        driver = re.search(r"Kernel driver in use: (\S+)", block)
        current = driver[1] if driver else "драйвер неизвестен"
        state = OK if driver and current != "vfio-pci" else UNKNOWN
        if vendor == "10de":
            if int(chip, 16) >= 0x1E00:
                current, state = "поставится драйвер nvidia-open", LATER
            else:
                current += ", старая карта, свой драйвер NVIDIA на неё не ставится"
                state = UNKNOWN
        name = {"10de": "NVIDIA", "1002": "AMD", "8086": "Intel"}.get(vendor, vendor)
        model = re.search(rf"([^\[\]:]+)\]? \[{vendor}:{chip}\]", block)      # «AD103 [GeForce RTX 4080] [10de:2704]»
        cards.append((state, f"{name} {model[1].strip() if model else chip}, {current}"))
    states = {state for state, _ in cards}
    return next((s for s in (UNKNOWN, LATER, OK) if s in states), UNKNOWN), "; ".join(text for _, text in cards)


def secure():
    if not EFI.exists():
        return "", ""                  # в BIOS его нет
    try:
        value = (EFI / "efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c").read_bytes()[4:5]
    except OSError:
        value = b""
        with suppress(OSError):        # папки может не быть вовсе
            if any(p.name.startswith("Boot") for p in (EFI / "efivars").iterdir()):      # остальное видно: в прошивке его нет
                return "не мешает", "в этом компьютере его нет"
    if value == b"\x01":
        return BAD, "включён, для загрузки системы отключи его в UEFI"
    return (OK, "выключен") if value == b"\0" else (UNKNOWN, "")


def battery():
    for p in Path("/sys/class/power_supply").glob("*"):
        if read(p / "type") == "Battery" and (level := read(p / "capacity")).isdigit():
            return OK, level + "%" + (", подключи питание" if int(level) < 30 else "")
    return "", ""                      # настольный компьютер


def stations():
    output = run("iwctl", "station", "list")
    if output is None:
        return None
    return re.findall(r"^\s*([\w.-]+)\s+(connected|disconnected|connecting|disconnecting|roaming)\b", output, re.M)


def wifi_status():
    radios = run("rfkill", "-rn", "-o", "TYPE,SOFT,HARD")
    devices = stations()
    if devices and any(state == "connected" for _, state in devices):
        return OK, "подключён"
    rows = [row.split() for row in (radios or "").splitlines() if row.startswith("wlan ")]
    if rows and all("blocked" in row for row in rows):
        return BAD, "выключен, включи Wi-Fi"
    if devices:
        return UNKNOWN, "адаптер виден, сеть не подключена"
    if devices == [] and radios is not None and not rows:
        return "не найден", "интернет понадобится по кабелю"
    return UNKNOWN, ""


def internet():
    url = "https://geo.mirror.pkgbuild.com/core/os/x86_64/core.db"
    for attempt in range(3):           # одиночный обрыв ещё не значит, что интернета нет
        if attempt:
            time.sleep(1)
        if run("curl", "-qfsIL", "-m", "6", url) is not None:
            return OK, "сервер установки доступен"
    return BAD, "нет связи с сервером установки: подключи кабель или выбери Wi-Fi в tropo-install"


def check():
    failed = False
    sound = read("/proc/asound/pcm")
    for title, (status, detail) in [
        ("Интернет", internet()), ("Wi-Fi", wifi_status()), ("Видеокарта", graphics()),
        ("Звук", (UNKNOWN, "выход виден, звук не проигрывал") if "playback" in sound
         else ("не найден", "звуковой карты не видно")),
        ("Память", memory()), ("Место на диске", space()), ("Secure Boot", secure()),
        ("Режим загрузки", (OK, "UEFI" if EFI.exists() else "BIOS")), ("Батарея", battery()),
    ]:
        if not status:
            continue
        print(f"{title}: {status}" + (f" - {detail}" if detail else ""))
        failed |= status == BAD
    return failed


def networks(device):
    output = run("iwctl", "station", device, "get-networks", "rssi-dbms") or ""
    found = []
    for line in output.splitlines():
        match = re.fullmatch(r"\s*(?:>\s+)?(.+?)\s+(psk|open|8021x)\s+(-?\d+)(?:\s*dBm)?\s*", line)
        if match and match[1].isprintable():
            power = int(match[3])
            if power < -150:  # iwctl выдаёт сотые доли дБм.
                power = round(power / 100)
            found.append((power, match[1], match[2], line.lstrip().startswith(">")))
    return sorted(found, reverse=True)


def connect(device, name):
    # iwctl сам спрашивает пароль без эха в терминале, до запуска tee.
    try:
        result = subprocess.run(["iwctl", "station", device, "connect", name], timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and active(device) == name


def active(device):
    output = run("iwctl", "station", device, "show") or ""
    match = re.search(r"^\s*Connected network\s+(.+?)\s*$", output, re.M)
    return match[1] if match else None


def wifi():
    devices = stations() or []
    if not devices or any(state == "connected" for _, state in devices):
        return
    device = devices[0][0]
    run("iwctl", "station", device, "scan")
    for _ in range(10):
        time.sleep(0.5)
        listing = run("iwctl", "station", "list") or ""
        if re.search(rf"^\s*{re.escape(device)}\s+\S+\s+no\b", listing, re.M):
            break
    choices = networks(device)
    if not choices:
        print("Не нашёл сетей Wi-Fi.")
        return
    while True:
        for i, (power, name, kind, _) in enumerate(choices, 1):
            print(f"{i}. {name} ({power} дБм, {kind})")
        answer = input("Номер сети Wi-Fi или Enter для пропуска: ").strip()
        if not answer:
            return
        if answer not in {str(i) for i in range(1, len(choices) + 1)}:
            continue
        _, name, kind, _ = choices[int(answer) - 1]
        if kind == "8021x":
            print("Для этой сети нужны дополнительные настройки.")
            continue
        if kind == "psk":
            print("Введи пароль Wi-Fi по запросу Passphrase. Он не будет виден.", flush=True)
        if connect(device, name):
            print("Wi-Fi подключён.")
            return
        print("Не удалось подключиться. Проверь пароль и попробуй ещё раз.")


def profile(name, kind, folder):
    # Список байтов сохраняет пробелы, кавычки и точки с запятой в имени сети.
    ssid = "".join(f"{b};" for b in name.encode())
    data = f"[connection]\nid=Wi-Fi\ntype=wifi\nautoconnect=true\n\n[wifi]\nssid={ssid}\n"
    if kind == "open":
        return data
    if kind != "psk":
        return None
    stem = name if re.fullmatch(r"[A-Za-z0-9 _-]+", name) else "=" + name.encode().hex()
    settings = read(folder / (stem + ".psk"))
    password = re.search(r"^Passphrase=(.+)$", settings, re.M) or re.search(r"^PreSharedKey=([\da-fA-F]{64})$", settings, re.M)
    if password:
        return data + f"\n[wifi-security]\nkey-mgmt=wpa-psk\npsk={password[1]}\n"
    return None


def transfer(target, folder=Path("/var/lib/iwd")):
    for device, state in stations() or []:
        if state != "connected":
            continue
        current = active(device)
        for _, name, kind, selected in networks(device):
            if selected and current == name and (data := profile(name, kind, folder)):
                target.mkdir(parents=True, exist_ok=True)
                with os.fdopen(os.open(target / "tropo.nmconnection", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                    f.write(data)
                return
        print("Не смог перенести Wi-Fi. После установки подключись заново.")


OPTIONS = {"ntfs": ("ntfs3", ""), "ntfs3": ("ntfs3", ""), "ext4": ("ext4", "noload"),
           "ext3": ("ext3", "noload"), "ext2": ("ext2", ""), "btrfs": ("btrfs", "rescue=nologreplay"),
           "xfs": ("xfs", "norecovery"), "vfat": ("vfat", ""), "exfat": ("exfat", "")}


def inspect(node, root):
    fs, extra = OPTIONS[node["fstype"].lower()]
    options = "loop,ro,nosuid,nodev,noexec,noatime" + ("," + extra if extra else "")
    if run("mount", "-i", "-t", fs, "-o", options, "/dev/" + node["name"], str(root)) is None:
        return None
    try:
        windows = (root / "Windows/System32").is_dir()
        usage = shutil.disk_usage(root)
        return windows, usage.used
    except OSError:
        return None
    finally:
        if run("umount", str(root)) is None:
            raise SystemExit("Не удалось отключить раздел. Установка остановлена.")


def contents(disk):
    nodes = tree("/dev/" + disk)
    details = []
    used = 0
    incomplete = False
    tmp = tempfile.mkdtemp(dir="/run")
    try:
        for node in walk(nodes[0]) if nodes else []:
            fs = (node.get("fstype") or "").lower()
            if fs == "bitlocker":
                details.append("BitLocker, раздел зашифрован")
            elif fs in OPTIONS and not any(node.get("mountpoints") or []):
                result = inspect(node, Path(tmp))
                if result is None:
                    incomplete = True
                    if fs.startswith("ntfs"):
                        details.append("NTFS, возможно Windows")
                    continue
                windows, size = result
                if windows:
                    details.append("Windows")
                used += size
            elif fs or node["type"] == "part":
                incomplete = True
    finally:
        Path(tmp).rmdir()
    if used:
        size = f"{used / 10**9:.1f}".removesuffix(".0").replace(".", ",")
        details.append(f"файлы и данные системы занимают около {size} ГБ" if size != "0" else "есть файлы или данные системы")
    if nodes and not details and not incomplete:
        print("Разделов на диске нет, похоже, он пустой.")
        return
    if incomplete or not details:
        details.append("не всё удалось проверить" if details else "не смог проверить содержимое")
    print("На диске " + ", ".join(details) + ".")


def main(command):
    if command in ("check", "report"):
        failed = check()
        return 2 if failed and command == "report" else 0
    if command == "disks":
        for name in disks() or {}:
            print(name)
    elif command == "wifi":
        wifi()
    elif command == "transfer":
        transfer(Path("/mnt/etc/NetworkManager/system-connections"))
    elif command == "contents":
        contents(sys.argv[2])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
