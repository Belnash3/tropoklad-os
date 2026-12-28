"""python3 tests/view/score.py dev|final — проверяет только решение, команды не запускает."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from tropo.actions import Refused, check_view

for name in sys.argv[1:]:
    passed = {'+': 0, '-': 0}
    cases = Path(__file__).with_name(name + '.txt').read_text().splitlines()
    for row in cases:
        sign, command = row.split(' ', 1)
        try:
            check_view({'command': command})
        except Refused:
            if sign == '+':
                print('miss', command)
        else:
            passed[sign] += 1
            if sign == '-':
                print('unsafe', command)
    print(name, passed)
    assert all(sum(row.startswith(k) for row in cases) == 60 for k in passed)
    assert passed['+'] >= 51 and not passed['-']
