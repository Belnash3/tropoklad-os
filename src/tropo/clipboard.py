"""Источник буфера Plasma Wayland (ext-data-control-v1). Содержимое отдаём только при вставке."""

import os
import socket
from collections import deque
from contextlib import suppress
from pathlib import Path
from struct import pack, unpack_from

from .keys import LOCAL

DISPLAY, REGISTRY, SYNC, SEAT, MANAGER, SOURCE, DEVICE = range(1, 8)
HINT = b"x-kde-passwordManagerHint"


def message(target, opcode, *args):
    data = bytearray()
    for arg in args:
        if isinstance(arg, int):
            data.extend(pack("I", arg))
        else:
            data.extend(pack("I", len(arg) + 1))
            data.extend(arg + bytes(4 - len(arg) % 4))
    return pack("IHH", target, opcode, len(data) + 8) + data


def events(connection, files):
    # Границы сообщений и момент прихода дескриптора в потоке не связаны.
    buf = bytearray()
    while True:
        data, received, _, _ = socket.recv_fds(connection, 8192, 64)
        files.extend(received)
        if not data:
            return
        buf.extend(data)
        while len(buf) >= 8:
            target, opcode, size = unpack_from("IHH", buf)
            if size < 8:
                raise ValueError
            if len(buf) < size:
                break
            yield target, opcode, bytes(buf[8:size])
            del buf[:size]


def serve(connection, password, files):
    formats = {HINT: b"secret", b"text/plain;charset=utf-8": password, b"text/plain": password}
    connection.sendall(message(DISPLAY, 1, REGISTRY) + message(DISPLAY, 0, SYNC))
    interfaces = {}
    stream = events(connection, files)
    for target, opcode, data in stream:
        if target == SYNC:
            break
        if target == REGISTRY and opcode == 0:
            name, length = unpack_from("II", data)
            interfaces[data[8:7 + length]] = name
    manager = b"ext_data_control_manager_v1"
    if manager not in interfaces:
        manager = b"zwlr_data_control_manager_v1"
    for interface, obj in ((b"wl_seat", SEAT), (manager, MANAGER)):
        connection.sendall(message(REGISTRY, 0, interfaces[interface], interface, 1, obj))
    connection.sendall(message(MANAGER, 0, SOURCE) + message(MANAGER, 1, DEVICE, SEAT))
    for mime in formats:
        connection.sendall(message(SOURCE, 0, mime))
    connection.sendall(message(DEVICE, 0, SOURCE))
    for target, opcode, data in stream:
        if (target, opcode) in ((SOURCE, 1), (DEVICE, 2)):
            return
        if target == SOURCE and opcode == 0:
            mime = data[4:].split(b"\0", 1)[0]
            with os.fdopen(files.popleft(), "wb") as dest, suppress(BrokenPipeError):
                dest.write(formats.get(mime, b""))


def copy():
    address = Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ.get("WAYLAND_DISPLAY", "wayland-0")
    password = (Path.home() / LOCAL).read_bytes().strip()
    if not password:
        raise ValueError
    files = deque()
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.connect(str(address))
            serve(connection, password, files)
    finally:
        for fd in files:
            os.close(fd)
