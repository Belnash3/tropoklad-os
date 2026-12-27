"""Связь с центром: вызовы, шифрование и проверка, что на том конце именно наш центр.

Адрес центра выглядит так: 192.168.1.5:8737#отпечаток. Отпечаток сертификата заменяет подпись платного центра:
человек переносит его вместе с адресом, а программа сверяет до того, как отправит ключ. Без шифрования разговариваем
только внутри одного компьютера.
"""

from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import re
import ssl
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .book import Refused

PORT = 8737
LOCAL = f"127.0.0.1:{PORT}"


class Offline(Exception):
    """Центр не ответил. Это пройдёт, надо повторить."""


class Link:
    """Вызовы центра с одним ключом."""

    def __init__(self, key: str, centre: str = LOCAL) -> None:
        got = re.fullmatch(r"([\d.]+):(\d{1,5})(?:#([0-9a-f]{64}))?", centre.strip())
        if not got:
            raise Refused("centre", "Адрес центра выглядит так: 192.168.1.5:8737#отпечаток. Скопируй его из окна центра целиком.")
        self._host, self._port, self._pin = got[1], int(got[2]), got[3]
        if not self._pin and not local(self._host):
            raise Refused("centre", "В адресе центра нет отпечатка после решётки. Без него ключ мог бы уйти чужому.")
        if not key.isascii():    # вставили не то; в заголовок такое не положить
            raise Refused("key", "Это не похоже на ключ.", 401)
        self._key = key

    def __call__(self, call: str, timeout: float = 10, **body: Any) -> dict[str, Any]:
        con = self._connect(timeout)
        try:
            con.request("POST", f"/v1/{call}", json.dumps(body, ensure_ascii=False).encode(),
                        {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"})
            r = con.getresponse()
            got = json.loads(r.read())
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise Offline(f"Центр не отвечает: {e}") from e
        finally:
            con.close()
        if r.status >= 500:
            raise Offline(got.get("text", ""))
        if r.status != 200:
            raise Refused(got["error"], got["text"], r.status)
        return got

    def _connect(self, timeout: float) -> http.client.HTTPConnection:
        if not self._pin:
            return http.client.HTTPConnection(self._host, self._port, timeout=timeout)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE    # вместо этого сверяем отпечаток, двумя строками ниже
        con = http.client.HTTPSConnection(self._host, self._port, timeout=timeout, context=tls)
        try:
            con.connect()
            pin = hashlib.sha256(con.sock.getpeercert(binary_form=True)).hexdigest()
        except OSError as e:
            con.close()
            raise Offline(f"Центр не отвечает: {e}") from e
        if pin != self._pin:
            con.close()
            raise Refused("pin", "По этому адресу отвечает не твой центр: отпечаток другой. Ключ ему не отправлен.")
        return con


def local(host: str) -> bool:
    try:
        return ipaddress.IPv4Address(host).is_loopback
    except ValueError:
        return False


def certificate(file: Path) -> str:
    """Сертификат центра: сделать, если его ещё нет, и вернуть отпечаток. Живёт рядом с книгой, меняться не должен."""
    if not file.exists():
        with tempfile.TemporaryDirectory(dir=file.parent) as tmp:    # папка открыта только хозяину, ключ в ней не подсмотреть
            key, cert, both = (Path(tmp) / n for n in ("key", "cert", "both"))
            try:
                subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                                "-days", "3650", "-subj", "/CN=tropo-set", "-keyout", key, "-out", cert],
                               check=True, capture_output=True, timeout=60)
            except FileNotFoundError as e:
                raise Refused("openssl", "Для связи с другими компьютерами центру нужна программа openssl.") from e
            both.touch(mode=0o600)
            both.write_bytes(key.read_bytes() + cert.read_bytes())
            both.replace(file)
    pem = file.read_text()
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem[pem.index("-----BEGIN CERTIFICATE"):])).hexdigest()
