"""Проверка обычных адресов API без ключа и без переходов на другие сайты."""

import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from contextlib import closing
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlsplit

from .finds import in_bot
from .pantry import _stop, domain

PER_ADDRESS = 5
TOTAL = 12
LIMIT = 512 * 1024


def _connect(host, deadline):
    records = socket.getaddrinfo(host + ".", 443, type=socket.SOCK_STREAM)
    for _, _, _, _, addr in records:
        ip = ipaddress.ip_address(addr[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ValueError
    context = ssl.create_default_context()
    for family, kind, proto, _, addr in records:
        if time.monotonic() >= deadline:
            break
        try:
            with socket.socket(family, kind, proto) as sock:
                sock.settimeout(deadline - time.monotonic())
                sock.connect(addr)
                sock.settimeout(deadline - time.monotonic())
                return context.wrap_socket(sock, server_hostname=host)
        except OSError:
            continue
    raise TimeoutError


def _probe(url, deadline):
    target = urlsplit(url)
    with closing(HTTPSConnection(target.hostname)) as conn:
        conn.sock = _connect(target.hostname, deadline)
        if time.monotonic() >= deadline:
            return False
        guard = socket.fromfd(conn.sock.fileno(), conn.sock.family, socket.SOCK_STREAM)
        timer = threading.Timer(deadline - time.monotonic(), _stop, args=(guard,))
        timer.start()
        try:
            conn.request("GET", target.path + "/models")
            with conn.getresponse() as response:
                if response.status not in (200, 401, 403) or (response.length or 0) > LIMIT:
                    return False
                raw = response.read(LIMIT + 1)
        finally:
            timer.cancel()
            guard.close()
    if len(raw) > LIMIT:
        return False
    data = json.loads(raw)
    if response.status != 200:
        return isinstance(data, (dict, list))
    rows = data.get("data") if isinstance(data, dict) else None
    return isinstance(rows, list) and any(isinstance(row, dict) and isinstance(row.get("id"), str)
                                          and row["id"].strip() for row in rows)


def _attempt(url, deadline, found):
    try:
        if _probe(url, deadline) and time.monotonic() <= deadline:
            found.set()
    except (OSError, HTTPException, ValueError, RecursionError, OverflowError):
        pass


def guess(page: str) -> str:
    end = time.monotonic() + TOTAL
    try:
        parsed = urlsplit(page)
        host = (parsed.hostname or "").encode("idna").decode().lower().rstrip(".")
        if parsed.scheme not in ("http", "https") or parsed.username is not None or in_bot(page):
            return ""
        if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]*", host):
            return ""
        if host.endswith((".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".localdomain",
                          ".arpa", ".intranet", ".private")):
            return ""
        site = domain(host)
    except ValueError:
        return ""
    for base in (f"https://api.{site}/v1", f"https://{site}/api/v1", f"https://{site}/v1",
                 f"https://api.{site}/openai/v1"):
        if time.monotonic() >= end:
            break
        # Даже системный DNS может зависнуть дольше таймаута сокета.
        deadline = min(end, time.monotonic() + PER_ADDRESS)
        found = threading.Event()
        worker = threading.Thread(target=_attempt, args=(base, deadline, found), daemon=True)
        worker.start()
        worker.join(max(0, deadline - time.monotonic()))
        if found.is_set():
            return base
    return ""
