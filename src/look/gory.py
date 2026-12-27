#!/usr/bin/env python3
"""Рисует обои с горами: python src/look/gory.py | rsvg-convert -o src/look/gory.png

Первый вариант владелец собрал с Codex. Зерно постоянное, поэтому картинка всегда одна и та же.
"""

from math import sqrt
from random import Random

W, H = 3840, 2160
X, Y, MOON = 1650, 900, 300                 # середина луны и её радиус
r = Random(77)  # noqa: S311

RIDGES = [                                  # цвет, высоты хребта слева направо, высота ёлок
    ("#227261", [960, 760, 1060, 890, 1130, 1100, 870, 1070, 820, 1070, 950], 0),
    ("#185445", [820, 1030, 840, 1100, 1220, 1140, 960, 760, 1050, 1170, 980], 0),
    ("#103f35", [1110, 1290, 1080, 1210, 1350, 1290, 1130, 1260, 1010, 940, 1170], 30),
    ("#092e28", [1240, 1090, 1300, 1470, 1430, 1360, 1430, 1250, 1260, 1130, 970], 78),
    ("#061f1c", [1180, 1330, 1410, 1520, 1630, 1590, 1500, 1530, 1390, 1260, 1330], 160),
    ("#031411", [1390, 1480, 1610, 1710, 1770, 1720, 1670, 1550, 1500, 1370, 1210], 300),
]


def ridge(a: tuple[float, float], b: tuple[float, float], rough: float) -> list[tuple[float, float]]:
    """Ломаная линия хребта: середину каждого отрезка сдвигаем, пока отрезки не станут мелкими."""
    if b[0] - a[0] < 9:
        return [a]
    m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + r.uniform(-rough, rough))
    return ridge(a, m, rough * .6) + ridge(m, b, rough * .6)


def main() -> None:
    p = print
    p(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}"><defs>'
      '<radialGradient id="sky" cx="43%" cy="46%" r="60%"><stop stop-color="#286657"/>'
      '<stop offset=".48" stop-color="#0d302b"/><stop offset="1" stop-color="#031210"/></radialGradient>'
      '<linearGradient id="moon" x2="0" y2="1"><stop stop-color="#c2ffe0"/><stop offset="1" stop-color="#35e391"/>'
      f'</linearGradient></defs><rect width="{W}" height="{H}" fill="url(#sky)"/>')
    for _ in range(1100):
        p(f'<circle cx="{r.randrange(W)}" cy="{r.randrange(1300)}" r="{r.uniform(.7, 2.6):.1f}" '
          f'fill="#cbffe7" opacity="{r.uniform(.1, .7):.2f}"/>')
    for k in (1.15, 1.2, 1.7, 2.36, 3.23):
        p(f'<circle cx="{X}" cy="{Y}" r="{MOON * k:.0f}" fill="none" stroke="#8fffc2" stroke-width="2" opacity=".19"/>')
    p(f'<circle cx="{X}" cy="{Y}" r="{MOON}" fill="url(#moon)"/>')
    for y in range(Y - 6, Y + MOON, 21):    # полосы на нижней половине луны, книзу толще
        half = sqrt(max(0, MOON ** 2 - (y - Y) ** 2))
        p(f'<rect x="{X - half:.0f}" y="{y}" width="{2 * half:.0f}" height="{(y - Y + 32) / 21:.1f}" fill="#20594b"/>')
    step = W / 10
    for i, (color, tops, tree) in enumerate(RIDGES):
        line = [q for k in range(10) for q in ridge((step * k, tops[k]), (step * (k + 1), tops[k + 1]), 70 - i * 8)]
        line.append((W, tops[-1]))
        p(f'<g fill="{color}"><polygon points="0,{H} ' + " ".join(f"{x:.0f},{y:.0f}" for x, y in line) + f' {W},{H}"/>')
        for x, y in line if tree else ():
            h = r.uniform(.12, 1) * tree
            p(f'<path transform="translate({x:.0f} {y + 10:.0f}) scale({h * .18:.1f} {h:.1f})" '
              'd="M0-1 .5-.54H.27L.77-.25H.45L1 .05H-1L-.45-.25H-.77L-.27-.54H-.5Z"/>')
        p("</g>")
    p(f'<g transform="translate({X} 2050)" fill="#72c09b">'
      '<path d="M-300 0h80m440 0h80" stroke="#408463" stroke-width="2"/>'
      '<text text-anchor="middle" y="11" font-family="JetBrains Mono" font-size="34" letter-spacing="13">'
      'ТРОПОКЛАД</text></g></svg>')


main()
