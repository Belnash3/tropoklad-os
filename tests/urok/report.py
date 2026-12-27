"""Сводка для страницы запуска."""
import html
import json
import sys
from pathlib import Path

from rules import learn_files, learn_words
from tasks import dataset

mode, owner = sys.argv[1:]
print(f'### Хозяин {int(owner)}\n')
for subject, title in [('slova', 'Слова'), ('papki', 'Папки')]:
    result = json.loads(Path(f'results/{subject}.json').read_text(encoding='utf8'))
    print(f'#### {title}\n')
    if mode == 'teach':
        print('| Способ | Верно из 10 |\n|---|---:|')
        for k, v in result['оценки'].items():
            print(f'| {k} | {v} |')
        print('\nВыбран способ «'+result['выбран']+'».\n')
        scores = result['оценки']
        if scores['Программа напрямую'] > scores[result['выбран']]:
            print('Программа напрямую обошла модель на поправках.\n')
    else:
        print('| Зерно | Всего | До | После |\n|---|---:|---:|---:|')
        for a, b in zip(result['до'], result['после'], strict=True):
            print(f"| {a['зерно']} | {len(a['ответы'])} | {a['баллы']} | {b['баллы']} |")
        print('\n**'+('Оставлен' if result['оставить'] else 'Отклонён')+f"**, p = {result['p']:.5g}\n")
        # Отдельный контроль после принятия решения. Ученик эти данные не видит.
        learn = learn_words if subject == 'slova' else learn_files
        _, direct = learn(dataset(subject, int(owner))[:30])
        rows = [a for b in result['после'] for a in b['ответы']]
        total = sum(a['балл'] for a in rows)
        score = sum(direct(a['задание']) == a['верно'] for a in rows)
        print(f'Программа напрямую {score} из {len(rows)}, модель с уроком {total}.')
        if score > total:
            print('Программа обошла модель.')
        print()
        lesson = Path(f'lessons/{subject}.txt').read_bytes()
        print(f'Урок, {len(lesson)} байт\n')
        print('<pre>'+html.escape(lesson.decode()).replace('\n', '&#10;')+'</pre>\n')
