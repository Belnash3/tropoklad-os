"""Подготовка автоматической диагностики для ответа модели."""

import json
import re
import socket
import time

from . import post
from .base import DIAGNOSTIC_LIMIT, Done, Refused, sh

UUID = r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}'
NEIGH = {'neigh', 'neighbor', 'neighbour'}
WIFI = 'SSID-HEX,SIGNAL,SECURITY,IN-USE,BSSID'


class Confirm(Refused):
    """Неизвестный формат можно показать только с разрешения человека."""


def neighbors(args):
    return args[0] == 'ip' and next(word for word in args[1:] if not word.startswith('-')) in NEIGH


def prepare(args):
    program, *words = args
    if program == 'nmcli':
        words = [word for word in words if word not in ('-t', '--terse')]
        if 'wifi' in words:
            # SSID может содержать даже перевод строки. Не запрашиваем его как текст.
            return [program, '-t', '-f', WIFI, 'device', 'wifi', 'list', '--rescan', 'no']
        if 'general' in words:
            return [program, '-t', '-f', 'STATE,CONNECTIVITY,WIFI', 'general', 'status']
        if words and words[0] in ('con', 'connection'):
            return [program, '-t', '-f', 'UUID,TYPE,STATE', *words]
        return [program, '-t', '-f', 'CON-UUID,TYPE,STATE', 'device', 'status']
    if neighbors(args):
        return [program, '-j', *(word for word in words if word not in ('-j', '-json', '-br', '-brief'))]
    return args


def summary(args, text):
    labels = {}

    def number(key):
        return labels.setdefault(key, len(labels) + 1)

    if args[0] == 'bluetoothctl':
        for line in text.splitlines():
            if match := re.match(r'^(?:Controller|Device) ((?:[\da-fA-F]{2}:){5}[\da-fA-F]{2})\b', line):
                yield f'устройство {number(match[1].lower())}'
            elif re.fullmatch(r'\s*(?:Powered|Discoverable|Pairable|Discovering): (?:yes|no)', line):
                yield line.strip()
    elif args[0] == 'ip':
        rows = json.loads(text)
        if not isinstance(rows, list):
            raise ValueError
        for row in rows:
            key = row.get('lladdr') or row['dst']
            states = ' '.join(row['state'])
            if not re.fullmatch('[A-Z ]+', states):
                raise ValueError
            yield f'сосед {number(key)}: {states}'
    elif 'general' in args:
        state, connectivity, wifi = text.strip().split(':')
        if connectivity not in ('unknown', 'none', 'portal', 'limited', 'full') or wifi not in ('enabled', 'disabled'):
            raise ValueError
        yield f'{state}, интернет: {connectivity}, Wi-Fi: {wifi}'
    elif WIFI in args:
        from .report import _fields

        for line in text.splitlines():
            if not line.strip():
                continue
            key, signal, security, active, address = _fields(line)
            if not (re.fullmatch(r'(?:[0-9a-fA-F]{2}){0,32}|--', key) and re.fullmatch('[0-9]{1,3}', signal)
                    and re.fullmatch('[A-Z0-9. +_-]*', security) and active in ('', '*', ' ')):
                raise ValueError
            hidden = ' (скрытая)' if key in ('', '--') else ''
            if hidden:
                key = address
            status = 'подключено' if active == '*' else 'не подключено'
            yield f'сеть {number(key)}{hidden}: {signal}% {security or "открытая"} {status}'
    else:
        for line in text.splitlines():
            key, kind, state = line.split(':')
            if key not in ('', '--') and not re.fullmatch(UUID, key):
                raise ValueError
            if not re.fullmatch('[a-zA-Z0-9_.-]+', kind) or not re.fullmatch('[a-zA-Z ()-]*', state):
                raise ValueError
            label = f'сеть {number(key)} {key}' if key not in ('', '--') else 'без подключения'
            yield f'{label}: {kind} {state or "неактивно"}'


NETWORK_UNITS = {'networkmanager', 'wpa_supplicant', 'iwd'}
MAC = re.compile(r'(?i)(?<![\da-f])(?:[\da-f]{2}[:-]){5}[\da-f]{2}(?![\da-f])')
FIELD = re.compile(
    r'''(?ix)(?P<key>\bssid\s*[=:]\s*|\b(?:connection|ssid)\s+(?=['"])|['"]ssid['"]\s+value\s+|'''
    r'''Activation:\s*\(wifi\)\s+(?:(?:access\s+point|ap|network|connection)\s+|(?=['"])))'''
    r'''(?:(?P<q>['"])(?:\\.|[^\\])*?(?P=q)(?=[\s,;.)\]]|$)|'''
    r'''.*?(?=,\s*[-\w]+[=:]|;|\s+[-\w]+=|$|'''
    r'''\s+(?:not found|failed|timed out|has security|requires|reason:|disappeared|is unavailable|auth\w* failed)\b))''')


def network_filter(unit):
    if unit.lower().split('@')[0].removesuffix('.service') not in NETWORK_UNITS:
        return str
    from . import report

    # Один срок на все профили и кэш точек доступа.
    end = time.monotonic() + 3

    def local(*args, **kwargs):
        left = end - time.monotonic()
        if left <= 0:
            return Done(124, '')
        return sh(*args, timeout=left, max_bytes=DIAGNOSTIC_LIMIT, env={'PATH': '/usr/bin'}, **kwargs)

    known = set()
    visible = local('nmcli', '-g', 'SSID-HEX', 'device', 'wifi', 'list', '--rescan', 'no', errors=False)
    if visible.ok:
        for line in visible.out.splitlines():
            if re.fullmatch(r'(?:[0-9a-fA-F]{2}){1,32}', line):
                known.add(bytes.fromhex(line).decode(errors='replace'))
    known.update(report.networks(local))
    known.update(name.replace('\n', r'\n') for name in tuple(known))
    words = '|'.join(map(re.escape, sorted(known, key=len, reverse=True)))
    pattern = re.compile(rf'(?<!\w)(?:{words})(?!\w)') if words else None

    def hide(text):
        if pattern:
            text = pattern.sub('<сеть>', text)
        text = MAC.sub('<точка>', text)
        return FIELD.sub(lambda m: m['key'] + (m['q'] or '') + '<сеть>' + (m['q'] or ''), text)

    return hide


def clean(text, program):
    def secret(match):
        if program in ('lsblk', 'findmnt', 'swapon', 'nmcli') and re.fullmatch(UUID, match[0]):
            return match[0]
        if program == 'journalctl' and match.string.startswith(('Key negotiation completed', 'key may be incorrect'),
                                                             match.start()):
            return match[0]
        return '[скрыто]'

    text = post.SECRET.sub(secret, text)
    return text if program in ('nmcli', 'bluetoothctl') else names(text)


def names(text):
    from . import report

    known = report.people() | report.hostname()
    host = socket.gethostname()
    known.update(dict.fromkeys((host, host.partition('.')[0]), '<компьютер>'))
    for name, mark in sorted(known.items(), key=lambda item: -len(item[0])):
        if name.lower() in report.STOCK or re.fullmatch('systemd(?:-.*)?', name, re.I):
            continue
        if not name or (len(name) < 3 and mark != '<компьютер>'):
            continue
        text = re.sub(rf'(?<!\w){re.escape(name)}(?!\w)', mark, text, flags=re.I)
    text = re.sub(r'(/(?:home|run/media)/)[^/\s]+', r'\1<человек>', text)
    login = r'(?i)\b((?:user(?:name)?|login)\s*[=:]\s*)(?!systemd\b)[\w.@-]+'
    text = re.sub(login, r'\1<человек>', text)
    return re.sub(r'(?i)\b(host(?:name)?\s*[=:]\s*)[\w.-]+', r'\1<компьютер>', text)


def output(args, done):
    program = args[0]
    if done.code == 125 and not done.out:
        hint = {'pacman': 'Укажи один пакет, например pacman -Qi linux.',
                'journalctl': 'Запроси меньше строк, например добавь -n 10.'}.get(program, 'Запроси короче, убери подробности.')
        return 'Вывод слишком длинный. ' + hint
    text = done.out
    if program in ('bluetoothctl', 'nmcli') or neighbors(args):
        if not done.ok:
            why = ': NetworkManager не запущен' if program == 'nmcli' and done.code == 8 else ''
            return f'Ошибка {program}, код {done.code}{why}'
        try:
            rows = list(summary(args, text))
            if text.strip() and not rows and program != 'ip':
                raise ValueError
            text = '\n'.join(rows)
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
            raise Confirm('Не удалось безопасно разобрать вывод') from None
    return clean(text, program)
