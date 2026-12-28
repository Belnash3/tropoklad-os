"""WCAG 2.1 AA. Только постоянные цвета, без системной палитры и PNG."""
import re
from pathlib import Path

source = (Path(__file__).resolve().parents[1] / 'terminal/malysh/Pet.cs').read_text(encoding='utf-8')
source += (Path(__file__).resolve().parents[1] / 'terminal/Pointer.cs').read_text(encoding='utf-8')
colors = dict(re.findall(r'(\w+) = Color.FromArgb\(([^)]+)\)', source))


def luminance(rgb):
    def linear(channel):
        c = int(channel, 0) / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = map(linear, rgb.split(','))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


failed = []
for foregrounds, backgrounds, minimum in [
    ('Pale Mint Dim Amber Hot LoadInk', 'Glass', 4.5),
    ('Light', 'Dark', 4.5),
    ('ArrowInk', 'Dark', 3),
    ('Pale', 'ButtonFill Hover', 4.5),
    ('Dim Mint Amber Pale', 'Back Glass', 3),
    ('ScrollInk Amber', 'Unlit Glass', 3),
    ('Mint', 'ButtonFill Hover', 3),
]:
    for fg in foregrounds.split():
        for bg in backgrounds.split():
            a, b = sorted(luminance(colors[name]) for name in (fg, bg))
            ratio = (b + 0.05) / (a + 0.05)
            print(f'{fg:12} {bg:12} {ratio:5.2f} >= {minimum}')
            if ratio < minimum:
                failed.append((fg, bg))
if failed:
    raise SystemExit(f'Низкий контраст: {failed}')
