"""Foreground opt-in worker. Only the local operator sets the model or image."""
import argparse
import asyncio
import contextlib
import getpass
import os
import re
import secrets
import ssl
from urllib.parse import urlsplit

import aiohttp


def compiler(image, name):
    if not re.fullmatch("sha256:[0-9a-f]{64}", image):
        raise ValueError("Укажите локальный ID образа sha256")
    return ["podman", "run", "--pull=never", "--rm", "--name", name,
            "--network=none", "--read-only", "--read-only-tmpfs=false",
            "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=32m", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--user=65534:65534",
            "--pids-limit=24", "--memory=384m", "--memory-swap=384m", "--cpus=1",
            "--ulimit=fsize=1048576:1048576", "--timeout=25", "-i",
            "--entrypoint=/usr/bin/gcc", image, "-std=c17", "-x", "c", "-S", "-o", "-", "-"]


async def compile_c(image, source):
    if os.name != "posix" or os.getuid() == 0:
        raise ValueError("Нужен rootless Podman")
    name = "tropo-" + secrets.token_hex(10)
    p = await asyncio.create_subprocess_exec(*compiler(image, name), stdin=-1, stdout=-1, stderr=-3)
    try:
        async with asyncio.timeout(35):
            p.stdin.write(source.encode())
            await p.stdin.drain()
            p.stdin.close()
            try:
                await p.stdout.readexactly(65537)
            except asyncio.IncompleteReadError as eof:
                if await p.wait() == 0:
                    return eof.partial.decode()
            raise ValueError("Ошибка компиляции или слишком большой результат")
    finally:
        if p.returncode is None:
            p.kill()
            await p.wait()
            cleanup = await asyncio.create_subprocess_exec("podman", "rm", "-f", name, stdout=-3, stderr=-3)
            await cleanup.wait()


async def infer(session, model, text):
    async with session.post("http://127.0.0.1:11434/api/generate", allow_redirects=False,
                            json={"model": model, "prompt": text, "stream": False, "keep_alive": 0,
                                  "options": {"num_predict": 512, "num_ctx": 4096}}) as response:
        if response.status != 200:
            raise ValueError("Модель недоступна")
        return (await response.json())["response"]


async def work(args, token):
    if not token.startswith("worker_"):
        raise ValueError("Нужен временный ключ из раздела «Мой ПК». Не вводите личный ключ.")
    url = urlsplit(args.url)
    if not url.hostname or url.username or url.path.strip("/") or url.query or url.fragment or not (
            url.scheme == "https" or (url.scheme == "http" and url.hostname == "127.0.0.1")):
        raise ValueError("Нужен HTTPS или локальный координатор")
    tls = ssl.create_default_context(cafile=args.ca)
    kind = "ai" if args.model else "c"
    if kind == "c":
        compiler(args.image, "check")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=110)) as session:
        async def api(action, **data):
            async with session.post(args.url.rstrip("/") + "/api/" + action, json=data,
                                    headers={"Authorization": "Bearer " + token}, ssl=tls,
                                    timeout=aiohttp.ClientTimeout(total=10), allow_redirects=False) as response:
                if response.status != 200:
                    raise RuntimeError(f"Координатор вернул {response.status}")
                return await response.json()

        print("Приём включён. Для остановки нажмите Ctrl+C.")
        try:
            remaining = args.limit
            while remaining > 0:
                job = await api("take", kind=kind, model=args.model or "")
                if not job:
                    await asyncio.sleep(3)
                    continue
                remaining -= 1
                try:
                    text = job["payload"]
                    if job["kind"] != kind or not 0 < len(text.encode()) <= (8192 if args.model else 32768):
                        raise ValueError()
                    result = await (infer(session, args.model, text) if args.model else compile_c(args.image, text))
                    if not result.strip() or len(result.encode()) > 65536:
                        raise ValueError()
                except Exception as exc:
                    print("Ошибка обработки:", type(exc).__name__)
                    await api("fail", id=job["id"])
                    break
                try:
                    await api("finish", id=job["id"], result=result)
                except (aiohttp.ClientError, TimeoutError):
                    await api("finish", id=job["id"], result=result)
                print("Готово. Осталось заданий:", remaining)
                await asyncio.sleep(2)
        finally:
            with contextlib.suppress(aiohttp.ClientError,TimeoutError,RuntimeError):
                await api("pause")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("url")
    cli.add_argument("--ca")
    cli.add_argument("--limit", type=int, choices=range(1, 21), default=1)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--model")
    group.add_argument("--image")
    options = cli.parse_args()
    try:
        asyncio.run(work(options, getpass.getpass("Временный ключ исполнителя: ").strip()))
    except (RuntimeError, ValueError, TimeoutError, aiohttp.ClientError) as exc:
        raise SystemExit(f"Сеанс прерван. {exc}") from None
    except KeyboardInterrupt:
        print("Приём остановлен.")
