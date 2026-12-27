# Как менять под себя

Всё, что видно на экране, это картинки и короткие текстовые файлы. Собирать систему заново не нужно: положи свою версию в домашнюю папку, и она заменит нашу. Удалил свою, вернулась наша.

Домашняя папка в снимки не входит, `tropo undo` её не вернёт. Перед правкой сделай копию файла.

## Где что лежит

| Что | В репозитории | В установленной системе | Куда класть своё |
|---|---|---|---|
| Обои | `src/look/gory.py`, `wallpaper.png` | `/usr/share/wallpapers/` | любая папка, выбери в «Параметрах системы» |
| Цвета | `src/look/Tropoklad.colors` | `/usr/share/color-schemes/` | `~/.local/share/color-schemes/` |
| Значки | `src/look/icons/`, `src/desktop/icons/` | `/usr/share/icons/` | `~/.local/share/icons/` |
| Рамка окна | `src/look/window/` | `/usr/share/kwin/decorations/` | `~/.local/share/kwin/decorations/` |
| Малыш Тропо | `src/desktop/pet/` | `/usr/share/plasma/plasmoids/org.tropoklad.pet/` | `~/.local/share/plasma/plasmoids/org.tropoklad.pet/` |
| Окно «Тропо» | `src/desktop/window/` | `/usr/share/tropo/window/` | только через сборку пакета |

## Обои

Горы рисует скрипт. Поменяй в `src/look/gory.py` цвета в `RIDGES` или место луны в `X, Y, MOON` и собери картинку. Программа `rsvg-convert` лежит в пакете `librsvg`:

```
python src/look/gory.py | rsvg-convert -o moi_oboi.png
```

## Малыш Тропо

Скопируй его к себе, меняй копию:

```
mkdir -p ~/.local/share/plasma/plasmoids
cp -r /usr/share/plasma/plasmoids/org.tropoklad.pet ~/.local/share/plasma/plasmoids/
```

Он нарисован в `contents/ui/hero.png`. Это таблица кадров, каждый 40 на 72 точки. Ряд это настроение, кадры идут слева направо:

| Ряд сверху | Кадров | Когда |
|---|---|---|
| 1 | 8 | работает за клавиатурой |
| 2 | 6 | ждёт или двигает мышь |
| 3 | 6 | спрашивает, слушает |
| 4 | 8 | радуется |
| 5 | 2 | проголодался: нужен ключ или нейросеть |
| 6 | 6 | засыпает |
| 7 | 1 | спит |

Рисуй в любом редакторе без сглаживания и с прозрачным фоном. Размер картинки не меняй. Нужна шляпа, дорисуй её в каждом кадре. Скорость и число кадров задаёт список `moves` в `contents/ui/Desk.qml`.

Показать новое: `systemctl --user restart plasma-plasmashell`. Рабочий стол мигнёт, открытые программы останутся. Вернуть нашего малыша: убери папку `org.tropoklad.pet` из `~/.local/share/plasma/plasmoids` и повтори команду.

## Своя игра

Игра это один файл QML. Готовый пример: [primer/monetka.qml](primer/monetka.qml), 50 строк, поймай монетку мышью. Запусти, потом меняй цвета, размеры и правила:

```
qml6 docs/primer/monetka.qml
```

Чтобы игра появилась в меню программ, положи её в `~/.local/share/tropo-igry/` и создай файл `~/.local/share/applications/monetka.desktop`. Вместо `ИМЯ` напиши своё имя пользователя:

```
[Desktop Entry]
Type=Application
Name=Поймай монетку
Exec=qml6 /home/ИМЯ/.local/share/tropo-igry/monetka.qml
Icon=applications-games
Categories=Game;
```

## Приколюшка

Одно улучшение системы одним файлом TOML: поставить пакет, поменять настройку. Ставит её Тропо, поэтому она отменяется. Как написать и прислать: [CONTRIBUTING.md](../CONTRIBUTING.md).

## Поделиться

Пришли запрос с одним изменением и снимком экрана «было и стало». Картинки и звуки только свои или с лицензией, которая разрешает раздавать. Напиши в запросе, откуда они. Персонажей из чужих игр и мультфильмов взять не сможем.
