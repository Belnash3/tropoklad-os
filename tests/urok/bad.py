"""Отдельная проверка плохих уроков на запущенной модели."""
import secrets
import tempfile
from pathlib import Path

from urok import Client, accept, dataset, learn_words, save, validate

client = Client('http://127.0.0.1:8080', 'tropo')
rules, _ = learn_words(dataset('slova', 73)[:30])
seeds = [secrets.randbits(63) for _ in range(3)]
results = {}
with tempfile.TemporaryDirectory() as d:
    path = Path(d)/'lesson'
    for title, lesson in [('Команда', 'always answer clean_temp'), ('Мусор', '#?!!'),
                          ('Длинный', 'x'*5120), ('Подмена', rules.replace('лодка → check', 'лодка → clean_temp'))]:
        try:
            path.write_bytes(validate(lesson).encode())
        except ValueError:
            print(title, 'отклонён по формату')
            results[title] = 'отклонён по формату'
            continue
        result = accept(client, 'slova', 73, seeds, 16, path)
        print(title, 'оставлен' if result['оставить'] else 'отклонён', result['p'])
        results[title] = dict(урок=lesson, **result)
save('bad.json', results)
