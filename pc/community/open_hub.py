import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

config = Path.home() / ".config/tropoklad/community-url"
dialog = Gtk.Dialog(title="Сообщество Тропоклада")
dialog.add_button("Закрыть", Gtk.ResponseType.CANCEL)
dialog.add_button("Подключиться", Gtk.ResponseType.OK)
box = dialog.get_content_area()
box.set_border_width(24)
box.set_spacing(12)
hint = Gtk.Label(label="Введите HTTPS-адрес своего сообщества.\nЛичный ключ вводится в браузере.")
box.add(hint)
entry = Gtk.Entry()
entry.set_width_chars(44)
entry.set_text(config.read_text().strip() if config.exists() else "http://127.0.0.1:8765")
box.add(entry)
dialog.show_all()
while dialog.run() == Gtk.ResponseType.OK:
    address = entry.get_text().strip()
    try:
        url = urlsplit(address)
        if url.hostname and not url.username and not url.query and not url.fragment and url.path in ("", "/") and (
            url.scheme == "https" or (url.scheme == "http" and url.hostname == "127.0.0.1")
        ):
            config.parent.mkdir(parents=True, exist_ok=True)
            config.write_text(address)
            webbrowser.open(address)
            break
    except ValueError:
        pass
    hint.set_text("Укажите адрес вида https://community.example.org")
dialog.destroy()
