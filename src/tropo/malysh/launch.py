"""Что малыш не открывает ни у человека, ни на своём экране."""
import configparser
import re
import shlex
from pathlib import Path

ONLY_HUMAN = "Эту программу открывает только человек."
BAN = "Это делает только человек. Другой путь не ищи, так ему и скажи."
CATEGORIES = {"TerminalEmulator", "RemoteAccess", "Security", "SystemMonitor", "PasswordManager"}
CLOSED = {
    "konsole", "yakuake", "krunner", "krunner6", "kstart", "kstart5", "kstart6", "xterm", "uxterm", "rxvt", "urxvt",
    "urxvtc", "st", "kitty", "alacritty",
    "foot", "footclient", "wezterm", "wezterm-gui", "ghostty", "terminator", "terminology", "tilix", "guake", "tilda",
    "qterminal", "lxterminal",
    "xfce4-terminal", "gnome-terminal", "gnome-console", "kgx", "ptyxis", "mate-terminal", "x-terminal-emulator",
    "xdg-terminal-exec",
    "terminal", "console", "deepin-terminal", "cool-retro-term", "sakura", "blackbox", "contour", "warp-terminal",
    "sh", "bash", "dash", "ash", "zsh", "fish", "ksh", "csh", "tcsh", "nu", "pwsh", "busybox",
    "onboard", "maliit-keyboard", "maliit-server", "maliit", "florence", "xvkbd", "matchbox-keyboard", "squeekboard",
    "wvkbd-mobintl", "virtualkeyboard", "wvkbd-desktop",
    "qtvirtualkeyboard", "plasma-keyboard", "ksysguard", "plasma-systemmonitor", "gnome-system-monitor",
    "systemmonitor",
    "xfce4-taskmanager", "lxtask", "mate-system-monitor", "htop", "btop", "top",
    "keepass", "keepass2", "keepassx", "keepassxc", "keepassxc-proxy", "bitwarden", "1password", "seahorse",
    "kwalletmanager", "kwalletmanager5",
    "kwalletmanager6", "kwalletd5", "kwalletd6", "ksecretsservice", "passwordsafe", "gnome-passwordsafe", "secrets",
    "pass", "qtpass", "pinentry", "pinentry-qt", "com.bitwarden.desktop",
    "krdc", "krfb", "remmina", "anydesk", "rustdesk", "teamviewer", "teamviewer-host", "vncviewer", "tigervncviewer",
    "vinagre", "krdp", "krdpserver", "x11vnc", "vncserver", "wayvnc", "teamviewer-desktop",
    "virt-viewer", "remote-viewer", "xfreerdp", "xfreerdp3", "wlfreerdp", "rdesktop", "gnome-connections",
    "connections", "ssh", "putty", "powershell", "python", "python3", "python2",
    "lastpass", "dashlane", "enpass", "roboform", "nordpass", "electrum", "exodus", "metamask",
    "ledger-live", "ledger live", "trezor-suite", "trezor suite",
    "pkexec", "sudo", "sudoedit", "su", "doas", "runuser", "kdesu", "kdesu5", "kdesu6", "kdesudo", "gksu", "gksudo",
    "lxqt-sudo", "xdg-su",
}


def entry(path: Path) -> dict[str, str]:
    """Берём только основной раздел. У дополнительных действий свои команды."""
    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",), comment_prefixes=("#",))
    parser.optionxform = str
    try:
        parser.read_string(path.read_text())
        return dict(parser["Desktop Entry"])
    except (OSError, UnicodeError, configparser.Error, KeyError):
        return {}


def command(row: dict[str, str]) -> list[str]:
    try:
        return [x.replace("%%", "%") for x in shlex.split(row.get("Exec", "")) if not re.fullmatch("%[a-zA-Z]", x)]
    except ValueError:
        return []


def _closed(program: str) -> bool:
    name = Path(program).name.casefold()
    return name in CLOSED or name.rsplit(".", 1)[-1] in CLOSED


def blocked(row: dict[str, str], args: list[str]) -> bool:
    if any(row.get(key, "").casefold() == "true" for key in ("Terminal", "X-KDE-SubstituteUID")):
        return True
    if row.get("X-KDE-Username", "").casefold() in ("root", "0"):
        return True
    if CATEGORIES.intersection(row.get("Categories", "").split(";")):
        return True
    # У env пропускаем только понятные параметры. Команды оболочки не исполняем и не угадываем.
    i = 0
    while i < len(args) and Path(args[i]).name == "env":
        i += 1
        while i < len(args):
            opt = args[i]
            if opt in ("-u", "--unset", "-C", "--chdir"):
                i += 2
            elif opt in ("-i", "--ignore-environment") or opt.startswith(("--unset=", "--chdir=")):
                i += 1
            else:
                if opt == "--":
                    i += 1
                break
        while i < len(args) and re.match(r"\w+=", args[i]):
            i += 1
    if i >= len(args) or not args[i] or args[i].startswith(("-", "%")):
        return True
    program = args[i]
    if program == "/usr/lib/tropo/window":
        return any(arg in ("terminal", "start", "talk", "request", "find") for arg in args[i + 1:])
    if Path(program).name == "flatpak":
        # Проверяем и идентификатор приложения, и замену команды внутри него.
        rest = args[i + 1:]
        if "run" not in rest:
            return True
        options = iter(rest[rest.index("run") + 1:])
        uncertain = False
        for arg in options:
            if arg == "--command" or arg.startswith("--command="):
                value = next(options, "") if arg == "--command" else arg.partition("=")[2]
                if not value or _closed(value):
                    return True
            elif arg in ("--arch", "--branch", "--env", "--runtime", "--filesystem", "--socket"):
                next(options, None)
            elif arg.startswith("-"):
                # У незнакомого параметра может быть значение. Тогда проверяем и всё, что идёт за ним.
                if "=" not in arg and arg not in ("--", "--user", "--system", "--file-forwarding", "--devel", "--sandbox"):
                    uncertain = True
            elif _closed(arg if arg.startswith("/") else arg.partition("/")[0]):
                return True
            elif not uncertain:
                return False  # Дальше идут аргументы самой программы, например путь к ролику VLC.
        return not uncertain
    return _closed(program)
