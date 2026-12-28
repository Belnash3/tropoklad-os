"""python3 tests/unit/measure_work.py — байты первого запроса в Кладовую."""
import io
import sys
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.append(str(Path(__file__).resolve().parents[2] / "src"))
from tropo.malysh import talk, work


def items(role, names):
    return [dict(role=role, name=name, text="", can=True, on=False, focus=False,
                 box=[10, i, 100, 1]) for i, name in enumerate(names)]


def windows():
    yield "Калькулятор", items("push button", "0123456789+-×÷=C")
    yield "Просмотр картинок", items("button", ["Назад", "Вперёд", "Увеличить", "Повернуть"])
    yield "Текстовый редактор", (items("menu", ["Файл", "Правка", "Вид", "Поиск"])
                                + items("text", ["Заметки на завтра"]))
    yield "Настройки", items("check box", ["Уведомления", "Звук", "Анимация", "Тёмная тема"])
    yield "Список на 300 строк", items("list item", [f"Строка {i}" for i in range(1, 301)])
    yield "Сохранение", items("entry", ["Имя файла"]) + items("button", ["Сохранить", "Отмена"])
    yield "Ошибка", items("alert", ["Нет места на диске"]) + items("button", ["Закрыть"])
    yield "Пустое окно", []


def measure(name, rows):
    room = Mock(name="экран", look=lambda: rows, picture=lambda: b"")
    room.name, room.role, room.tools = name, work.ROLE, work.TOOLS
    room.seconds, room.rounds, room.tokens = work.SECONDS, 1, work.TOKENS
    opener = Mock()
    opener.open.return_value = io.BytesIO(
        b'{"choices":[{"message":{"tool_calls":[{"function":{"name":"human","arguments":"{}"}}]}}]}')
    with patch.object(talk, "KEY", Mock()), patch.object(talk.urllib.request, "build_opener", return_value=opener):
        work._work(room, "Что видно?", talk.ask)
    return len(opener.open.call_args.args[0].data)


# Замер тем же скриптом до правки work.py. Для повтора укажи старый src в PYTHONPATH.
BEFORE = (8793, 8597, 8643, 8591, 19828, 8500, 8429, 8374)


if __name__ == "__main__":
    print("| Окно | До, байт | После, байт |")
    print("|---|---:|---:|")
    for (name, rows), before in zip(windows(), BEFORE, strict=True):
        print(f"| {name} | {before} | {measure(name, rows)} |")
