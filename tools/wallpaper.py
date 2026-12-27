#!/usr/bin/env python3
"""Рисует обои, фон меню загрузки и заставку флешки: ночной терминал и тропа.

    python3 tools/wallpaper.py        нужны cairosvg и шрифты DejaVu Sans Mono и Inter
"""

import math
import random
from pathlib import Path

import cairosvg

ROOT = Path(__file__).resolve().parent.parent
GREEN, MINT, DARK = "#22e06a", "#d6ffe4", "#04100a"
MONO = "font-family='DejaVu Sans Mono'"


def rain(w: int, h: int, step: int, size: int, strength: float) -> str:
    """Столбцы символов. Чем ниже в столбце, тем ярче, как в профиле канала."""
    out = []
    for c in range(w // step + 1):
        n = random.randint(5, 16)
        top = random.randint(-size * 8, h)
        for k in range(n):
            y = top + k * int(size * 1.6)
            if 0 < y < h + size:
                ch = random.choice("01<>/{}[]=+*#$;:АИКЛОПРТД").replace("<", "&lt;").replace(">", "&gt;")
                out.append(f"<text x='{c * step + step // 3}' y='{y}' opacity='{strength * (.3 + .7 * k / n):.3f}'>{ch}</text>")
    return f"<g fill='{GREEN}' {MONO} font-size='{size}'>{''.join(out)}</g>"


def trail(w: int, h: int, s: float) -> str:
    """Тропа плавной кривой слева снизу к светящемуся кресту."""
    pts = []
    for i in range(241):
        k = i / 240
        x = w * (.10 + .74 * k)
        y = h * (.86 - .52 * k ** 1.25 + .085 * math.sin(k * 2 * math.pi * 1.6) * (1 - .35 * k))
        pts.append((x, y))
    path = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts[:-9])
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    a = 26 * s
    return f"""
<circle cx='{x1:.0f}' cy='{y1:.0f}' r='{230 * s:.0f}' fill='url(#g)'/>
<path d='{path}' fill='none' stroke='{GREEN}' stroke-width='{9 * s:.1f}' stroke-linecap='round'
      stroke-dasharray='{22 * s:.1f} {25 * s:.1f}'/>
<circle cx='{x0:.0f}' cy='{y0:.0f}' r='{14 * s:.1f}' fill='{MINT}'/>
<path d='M{x1 - a:.1f} {y1 - a:.1f} L{x1 + a:.1f} {y1 + a:.1f} M{x1 + a:.1f} {y1 - a:.1f} L{x1 - a:.1f} {y1 + a:.1f}'
      stroke='{MINT}' stroke-width='{17 * s:.1f}' stroke-linecap='round'/>"""


def page(w: int, h: int, body: str) -> bytes:
    return f"""<svg xmlns='http://www.w3.org/2000/svg' width='{w}' height='{h}' viewBox='0 0 {w} {h}'>
<defs>
<linearGradient id='bg' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='#061a10'/><stop offset='.55'
  stop-color='{DARK}'/><stop offset='1' stop-color='#020604'/></linearGradient>
<radialGradient id='g'><stop offset='0' stop-color='{GREEN}' stop-opacity='.42'/><stop offset='1' stop-color='{GREEN}'
  stop-opacity='0'/></radialGradient>
<linearGradient id='t' x1='0' y1='0' x2='0' y2='1'><stop offset='0' stop-color='{MINT}'/><stop offset='1'
  stop-color='{GREEN}'/></linearGradient>
</defs><rect width='{w}' height='{h}' fill='url(#bg)'/>{body}</svg>""".encode()


def save(path: str, w: int, h: int, body: str) -> None:
    cairosvg.svg2png(bytestring=page(w, h, body), write_to=str(ROOT / path))


random.seed(7)
save("src/look/wallpaper.png", 2560, 1440, rain(2560, 1440, 46, 24, .17) + trail(2560, 1440, 1.0))

title = (f"<text x='1076' y='640' fill='#5df095' {MONO} font-size='30'>~/tropoklad $ прокладываем тропы</text>"
         "<text x='1070' y='752' fill='url(#t)' font-family='Inter' font-weight='800' font-size='112' "
         "letter-spacing='-2'>ТРОПОКЛАД</text>")
save("src/look/grub.png", 1920, 1080, rain(1920, 1080, 40, 20, .12) + title)
save("iso/splash.png", 640, 480, rain(640, 480, 22, 12, .12))
