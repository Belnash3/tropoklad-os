"""TinyASR: microphone lifetime is explicit. No network, temporary recordings or shell evaluation."""
from pathlib import Path
import array
import os
import signal
import subprocess as sp
import threading
import time

CONFIG = Path.home()/".config/tropoklad"
MUTED = CONFIG/"voice.disabled"
LANG = CONFIG/"voice.language"
MAX_SECONDS = 60

def language():
    try:
        lang = LANG.read_text().strip()
        if lang in ("ru", "uk", "en"):
            return lang
    except OSError:
        pass
    return "ru"

def recognize(data, lang):
    if len(data) < 8000:
        raise ValueError("Слишком коротко. Удерживайте Win + H, пока говорите.")
    pcm = array.array("h", data[:len(data)//2*2])
    if max(map(abs, pcm), default=0) < 95:
        raise ValueError("Тишина. Проверьте микрофон в настройках звука.")
    answer = sp.run(["/usr/bin/tropo-asr", lang], input=pcm.tobytes(),
                    stdout=sp.PIPE, stderr=sp.PIPE, timeout=90)
    if answer.returncode:
        raise ValueError("TinyASR не смог загрузить языковой пакет.")
    text = " ".join(answer.stdout.decode().split())
    if not text:
        raise ValueError("Не разобрал слова. Поднесите микрофон ближе.")
    if lang == "ru":
        from tropo.names import fix
        text = fix(text)
    return text

class Dictation:
    def __init__(self, dispatch, state, result):
        self.dispatch, self.state, self.result = dispatch, state, result
        self.proc = None
        self.busy = False
        self.cancelled = False
        self.target = None
        self.started = 0

    def begin(self, target):
        if self.busy:
            return
        if MUTED.exists():
            self.result(None, "", "Диктовка выключена в настройках.")
            return
        try:
            self.proc = sp.Popen(["pw-record", "--raw", "--rate=16000", "--format=s16",
                                  "--channels=1", "--latency=50ms", "--media-role=Communication",
                                  "-P", '{ application.name = "Тропо · TinyASR" }', "-"],
                                 stdout=sp.PIPE, start_new_session=True)
        except OSError:
            self.result(None, "", "Не удалось открыть микрофон.")
            return
        self.busy = True
        self.started = time.monotonic()
        self.target = target
        self.cancelled = False
        self.state("record")
        threading.Thread(target=self.worker, args=(self.proc, language()), daemon=True).start()

    def stop(self, cancel=False):
        if cancel:
            self.cancelled = True
        if self.proc and self.proc.poll() is None:
            self.proc.send_signal(signal.SIGINT)
            self.state("wait")

    def worker(self, proc, lang):
        value = error = ""
        try:
            try:
                data, _ = proc.communicate(timeout=MAX_SECONDS)
            except sp.TimeoutExpired:
                proc.kill()
                data, _ = proc.communicate()
            if not self.cancelled:
                self.dispatch(self.state, "wait")
                if not data:
                    raise ValueError("Нет сигнала. Включите микрофон, затем повторите.")
                value = recognize(data[:32000*MAX_SECONDS], lang)
        except ValueError as exc:
            error = str(exc)
        except (OSError, sp.SubprocessError):
            error = "Не удалось распознать речь. Попробуйте ещё раз."
        finally:
            self.dispatch(self.finish, value, error)

    def finish(self, value, error):
        self.proc = None
        self.busy = False
        self.state("")
        if not self.cancelled:
            self.result(self.target, value, error)

