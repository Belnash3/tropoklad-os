"""Голос: python3 -m unittest discover tests/unit"""
import array
import math
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tropo import voice

MIC = """#!/bin/sh
echo "$@" >"$BOX/mic"
[ -s "$BOX/sound" ] && cat "$BOX/sound"
trap 'echo closed >>"$BOX/mic"; exit 0' INT
while :; do sleep 0.02; done
"""
MIND = """#!/usr/bin/python3 -I
import os, sys, time
box = os.environ["BOX"]
open(box + "/mind", "w").write(" ".join(sys.argv[1:]))
got = sys.stdin.buffer.read()
open(box + "/mind", "a").write(f"\\n{len(got)} {got[:4].decode()} {got[8:15].decode()}")
time.sleep(float(os.environ.get("THINK", 0)))
if "-f -" in " ".join(sys.argv) and "-of" not in sys.argv:      # так ведёт себя настоящий whisper-cli 1.9.5
    sys.exit()
print(open(box + "/answer").read())
"""


def tone(seconds: float, height: int, shift: int = 0) -> bytes:
    return array.array("h", [shift + int(height * math.sin(i / 7)) for i in range(int(seconds * voice.RATE))]).tobytes()


class Voice(unittest.TestCase):
    def setUp(self):
        self.box = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name, text in (("pw-record", MIC), ("whisper-cli", MIND)):
            (self.box / name).write_text(text)
            (self.box / name).chmod(0o755)
        self.enterContext(mock.patch.dict(os.environ, {"PATH": f"{self.box}:{os.environ['PATH']}", "BOX": str(self.box)}))
        self.enterContext(mock.patch.object(voice, "free_memory", return_value=4000))

    def say(self, sound: bytes, answer: str = " Поставь Steam. ", wait: float = 0.4) -> str:
        (self.box / "sound").write_bytes(sound)
        (self.box / "answer").write_text(answer)
        ear = voice.Ear()
        time.sleep(wait)
        ear.close()
        try:
            return ear.words()
        finally:
            self.assertIn("closed", (self.box / "mic").read_text())       # микрофон закрыт до распознавания
            self.assertIsNotNone(ear._mind.poll())
            self.assertEqual(ear.sound, b"")

    def test_whole_way(self):
        sound = tone(1, 3000)
        self.assertEqual(self.say(sound), "Поставь Steam.")
        args, got = (self.box / "mind").read_text().split("\n")
        self.assertTrue(args.endswith("-f -"))                            # звук только через память, не файлом
        self.assertEqual(got, f"{len(sound) + 44} RIFF WAVEfmt")
        self.assertRegex((self.box / "mic").read_text(), r"--raw --rate 16000 --channels 1 .* -\n")

    def test_names_are_corrected(self):
        self.assertEqual(self.say(tone(1, 3000), " Поставь фаерфокс. "), "Поставь Firefox.")

    def test_nothing_to_recognise(self):
        for sound, said in ((b"", "микрофон"), (tone(0.2, 3000), "Держи клавишу"), (tone(1, 0), "Ничего не слышно"),
                            (tone(1, 20, shift=4000), "Ничего не слышно")):
            with self.subTest(said), self.assertRaisesRegex(voice.Deaf, said):
                self.say(sound)

    def test_recogniser_trouble(self):
        with mock.patch.object(voice, "PATIENCE", 0.2), mock.patch.dict(os.environ, {"THINK": "5"}), \
                self.assertRaisesRegex(voice.Deaf, "не успевает"):
            self.say(tone(1, 3000))
        (self.box / "whisper-cli").write_text("#!/bin/sh\nexit 3\n")
        with self.assertRaisesRegex(voice.Deaf, "не сработало"):
            self.say(tone(1, 3000))
        with mock.patch.object(voice, "free_memory", return_value=300), self.assertRaisesRegex(voice.Deaf, "Мало памяти"):
            voice.Ear()

    def test_ghosts_of_subtitles(self):
        for said, left in (
                (" Поставь стим.\n Субтитры сделал DimaTorzok", "Поставь стим."),
                ("Продолжение следует...", ""), ("[музыка] (смех) *вздох*", ""), (" .", ""),
                ("Спасибо за просмотр!", ""),
                ("Редактор субтитров А.Семкин Корректор А.Егорова", ""), ("Обнови систему", "Обнови систему"),
                ("Поставь редактор фото.", "Поставь редактор фото."), ("Включи субтитры в плеере", "Включи субтитры в плеере"),
                ("Почини Wi-Fi. Спасибо за внимание", "Почини Wi-Fi."),
                ("Поставь obs 30.2 и vlc", "Поставь obs 30.2 и vlc"), ("а" * 900, "а" * 500)):
            with self.subTest(said):
                self.assertEqual(voice.clean(said), left)

    def test_request_goes_as_private_file(self):
        folder = self.box / "tropo-window"
        for text in ("поставь стим", "обнови систему"):
            voice.hand_over(text, folder)
            self.assertEqual((folder / "said").read_text(), text + "\n")
        self.assertEqual(stat.S_IMODE((folder / "said").stat().st_mode), 0o600)
        self.assertEqual([x.name for x in folder.iterdir()], ["said"])

    def test_sound_cannot_reach_the_disk(self):
        unit = (Path(__file__).resolve().parents[2] / "src/systemd/tropo-voice.service").read_text()
        self.assertIn("MemorySwapMax=0", unit)
        self.assertIn("LimitCORE=0", unit)


class Consent(unittest.TestCase):
    def test_codex_never_starts_by_voice(self):
        """Codex делает всё без вопросов, а голос слышит с ошибками: такую просьбу отправляет сам человек."""
        text = (Path(__file__).resolve().parents[2] / "src/desktop/window/main.qml").read_text()
        body = text[text.index("function hear()"):text.index("onReadyChanged: hear()")]
        self.assertRegex(body, r"const free = [^;]*!system\.codex[^;]*;")
        self.assertRegex(body, r"if \(free\)\s+send\(\);")
        self.assertEqual(body.count("send()"), 1)


if __name__ == "__main__":
    unittest.main()
