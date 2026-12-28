import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tropo.malysh import desk, talk


class Settings(unittest.TestCase):
    def test_map(self):
        pages = json.loads(Path(desk.__file__).with_name("settings.json").read_text())
        for key, page in pages.items():
            with self.subTest(module=key):
                self.assertRegex(key, r"^kcm_[a-zA-Z0-9_-]+$")
                self.assertTrue(page["package"] and page["section"] and page["name"])
                self.assertIsInstance(page["opasno"], bool)
                self.assertTrue(3 <= len(set(page["words"])) <= 6)
                self.assertTrue(all(len(w.split()) == 1 for w in page["words"]))
        for key in ("users", "plasmalogin", "sddm", "firewall", "plymouth", "autostart", "updates", "feedback",
                    "recentFiles", "screenlocker", "app-permissions", "krdpserver"):
            self.assertTrue(pages["kcm_" + key]["opasno"], key)

    def test_requests(self):
        for request, key in [("НОЧНОЙ свет", "nightlight"), ("настройки звука", "pulseaudio"),
                             ("разрешение экрана", "kscreen"), ("настройка мыши", "mouse"),
                             ("тёмную тему", "lookandfeel"), ("поменять раскладку", "keyboard"),
                             ("вай-фай", "networkmanagement"), ("пользователей", "users"),
                             ("настройки сети", "networkmanagement"), ("настройки времени", "clock"),
                             ("настройки сна", "powerdevilprofilesconfig"), ("выбор тем", "lookandfeel")]:
            with self.subTest(request=request):
                self.assertIn("kcm_" + key, desk.settings_for(request))
        self.assertNotIn("kcm_mobile_wifi", desk.settings_for("Wi-Fi"))
        self.assertEqual(desk.tools_for("расскажи сказку"), desk.TOOLS)

    def test_app_keyword(self):
        app = desk.App("org.kde.discover", "Discover", "обновления", {"discover"})
        with patch.object(desk, "apps", return_value={app.id: app}):
            self.assertEqual(desk.quick("открой обновления"), [])
            self.assertEqual(desk.quick("открой Discover"), [("open_app", {"name": "discover"})])
            self.assertEqual(desk.quick("открой обновления", alone=True), [("open_app", {"name": "обновления"})])

    def test_offer(self):
        request = "экран клавиатура мышь звук сеть монитор обои принтер шрифт"
        tool = desk.tools_for(request)[-1]["function"]
        self.assertEqual(tool["name"], "open_settings")
        options = tool["parameters"]["properties"]["module"]["enum"]
        self.assertEqual(len(options), 8)
        self.assertEqual(options, list(desk.settings_for(request)))
        self.assertNotIn("kcm_users", tool["description"])
        self.assertEqual(desk.tools_for("таймер"), desk.TOOLS)

    @patch.object(desk, "sh", return_value=(0, ""))
    def test_choice(self, launch):
        request = "Открой ночной свет"
        reply = {"tool_calls": [{"function": {"name": "open_settings", "arguments": '{"module":"kcm_nightlight"}'}}]}
        with (patch.object(talk, "system", return_value=""), patch.object(talk, "facts", return_value=""),
              patch.object(talk.memory, "recall", return_value=([], [])),
              patch.object(talk, "ask", side_effect=[{"content": "Открыл"}, reply]) as ask):
            _, calls = talk._think(request)
        for call in ask.call_args_list:
            self.assertEqual(call.kwargs["tools"], desk.tools_for(request))
        self.assertTrue(desk.do(calls, request).ok)
        launch.assert_called_once()
        self.assertEqual(launch.call_args.args[-2:], ("systemsettings", "kcm_nightlight"))

    @patch.object(desk, "sh")
    def test_reject(self, launch):
        for module in ("kcm_unknown", "kcm_users", "kcm_mouse --args", "../kcm_mouse", [], None):
            args = {"module": module, "said": "Пользователи"}
            self.assertFalse(desk.do([("open_settings", args)], "мышь").ok)
        call = ("open_settings", {"module": "kcm_users"})
        self.assertFalse(desk.do([call, call], "пользователи").ok)
        self.assertFalse(desk.do([call, ("volume", {"to": 10})], "пользователи").ok)
        self.assertFalse(desk.do([("open_settings", {"module": "kcm_users", "apply": True})], "пользователи").ok)
        launch.assert_not_called()

    @patch.object(desk, "sh", return_value=(0, ""))
    def test_standalone(self, launch):
        self.assertTrue(desk.open_settings("kcm_kded", "фоновые службы").ok)
        self.assertEqual(launch.call_args.args[-2:], ("kcmshell6", "kcm_kded"))

    @patch.object(desk, "sh", return_value=(0, ""))
    def test_human_only(self, launch):
        result = desk.do([("open_settings", {"module": "kcm_firewall"})], "Выключи брандмауэр")
        self.assertTrue(result.ok)
        self.assertIn("только ты", result.say)
        launch.assert_called_once()
        self.assertEqual(launch.call_args.args[-2:], ("systemsettings", "kcm_firewall"))
        launch.return_value = (127, "")
        self.assertFalse(desk.open_settings("kcm_firewall", "брандмауэр").ok)

    def test_list_gets_into_the_package(self):
        """Без списка в пакете малыш молча не знал бы ни одной страницы."""
        self.assertIn('"$s"/tropo/malysh/*.json', (Path(__file__).resolve().parents[2] / "pkg/PKGBUILD").read_text())

    def test_display(self):
        self.assertIn('kcm_kscreen', desk.settings_for('открой настройки дисплея'))

    def test_explicit_app(self):
        app = desk.App('org.kde.discover', 'Discover', 'discover', {'discover', 'org.kde.discover'})
        with patch.object(desk, 'apps', return_value={app.id: app}):
            for phrase, name in [('приложение Discover', 'discover'), (app.id, app.id)]:
                with self.subTest(phrase=phrase):
                    self.assertEqual(desk.quick('открой ' + phrase), [('open_app', {'name': name})])
            self.assertEqual(desk.quick('открой сайт org.kde.discover'), [('open_site', {'url': app.id})])
