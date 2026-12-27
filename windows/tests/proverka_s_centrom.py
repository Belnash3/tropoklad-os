"""Проверка узла Windows с настоящим центром и местной имитацией Ollama."""
import json
import select
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
SET = HERE.parents[1] / 'set'
sys.dont_write_bytecode = True
sys.path.insert(0, str(SET))
from tropo_set.link import Link  # noqa: E402

HOST = '127.0.0.1'
MODEL = 'qwen3.5:4b'
started, release, closed, freed = (threading.Event() for _ in range(4))


class Ollama(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def reply(self, data, status=200):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        assert self.path == '/api/tags'
        self.reply({'models': [{'name': MODEL}, {'name': 'other'}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/api/generate':
            assert body == {'model': MODEL, 'keep_alive': 0}
            freed.set()
            self.reply({})
            return
        assert self.path == '/api/chat'
        question = body['messages'][0]['content']
        assert body == dict(model=MODEL, messages=[dict(role='user', content=question)], stream=False,
                            think=False, keep_alive='1m', truncate=False, shift=False,
                            options=dict(num_ctx=8192 if len(question) < 12000 else 24576, num_predict=2048))
        if question == 'стоп':
            started.set()
            self.connection.settimeout(32)
            with suppress(ConnectionResetError):
                assert not self.connection.recv(1)
            closed.set()
            return
        if question == 'перерыв':
            started.set()
            assert release.wait(10)
        if question == 'отказ':
            self.reply({'error': 'too long'}, 400)
            return
        self.reply({'message': {'content': 'Ответ на ' + question}})


def read(process, timeout=10):
    assert select.select([process.stdout], [], [], timeout)[0], 'нет ответа от процесса'
    line = process.stdout.readline().strip().lstrip('\ufeff')
    assert line, 'процесс завершился'
    return line


@contextmanager
def node(address, key, port, expect='ready'):
    exe = HERE / 'bin/Debug/net48/Tests.exe'
    with subprocess.Popen(['mono', exe, address, str(port)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, encoding='utf8') as proc:
        try:
            print(key, file=proc.stdin, flush=True)
            line = read(proc)
            assert key not in line
            assert line.split()[0] == expect, line
            yield proc
        finally:
            proc.kill()


def wrong_pin(pem, key, port):
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(pem)
    with socket.create_server((HOST, 0)) as server:
        server.settimeout(5)
        address = f'{HOST}:{server.getsockname()[1]}#' + '0' * 64
        received = []

        def listen():
            sock, _ = server.accept()
            sock.settimeout(5)
            try:
                with tls.wrap_socket(sock, server_side=True) as conn:
                    received.append(conn.recv(4096))
            except (ssl.SSLError, ConnectionResetError):
                received.append(b'')

        thread = threading.Thread(target=listen)
        thread.start()
        with node(address, key, port, 'pin'):
            thread.join(6)
            assert received == [b'']
    print('ok    чужой отпечаток, запрос не отправлен')


def check(tmp, ollama):
    db = Path(tmp) / 'centre.db'
    cli = [sys.executable, '-B', '-m', 'tropo_set', '--db', db]

    def run(*args):
        return subprocess.check_output(cli + list(args), cwd=SET, text=True).strip()

    def start(port):
        proc = subprocess.Popen([*cli, 'centre', '--listen', HOST, '--port', str(port)], cwd=SET,
                                stdout=subprocess.PIPE, text=True)
        assert proc.stdout.readline().startswith('Центр работает')
        return proc, proc.stdout.readline().split()[-1]

    a, b = (run('person', name) for name in ('Ася', 'Боря'))
    run('give', 'Ася', '100')
    centre, address = start(0)
    port = ollama.server_port
    asya, borya = Link(a, address), Link(b, address)
    number = 0

    def ask(text):
        nonlocal number
        number += 1
        return asya('ask', model=MODEL, prompt=text, ask=str(number))['id']

    def wait(job, state='done'):
        for _ in range(60):
            result = asya('ask/look', id=job)
            if result['state'] == state:
                return result['answer']
            time.sleep(.1)
        raise AssertionError(result['state'])

    try:
        key = borya('me/node', name='Дом')['key']
        wrong_pin(db.with_suffix('.pem'), key, port)
        with node(address, 'wrong-key', port, 'key'):
            print('ok    неверный ключ')
        with node(address, key, port) as proc:
            assert borya('me')['nodes'][0]['models'] == [MODEL]
            question = 'Почему небо синее? ' + 'я' * 12000
            assert wait(ask(question)) == 'Ответ на ' + question
            assert asya('me')['points'] == 96 and borya('me')['points'] == 4
            print('ok    длинный вопрос и ответ, баллы')
            job = ask('перерыв')
            assert started.wait(5)
            centre.kill()
            centre.wait()
            release.set()
            time.sleep(1)
            print('note', file=proc.stdin, flush=True)
            assert 'Центр' in read(proc)
            centre, again = start(address.split('#')[0].split(':')[1])
            assert again == address and wait(job) == 'Ответ на перерыв'
            assert asya('me')['points'] == 92 and borya('me')['points'] == 8
            print('ok    центр перезапущен, ответ оплачен один раз')
            started.clear()
            job = ask('стоп')
            assert started.wait(5)
            print('share', file=proc.stdin, flush=True)
            for _ in range(100):
                if borya('me')['nodes'][0]['share'] == 50:
                    break
                time.sleep(.25)
            else:
                raise AssertionError('центр не узнал новую долю')
            print('ok    доля изменилась во время счёта')
            print('stop', file=proc.stdin, flush=True)
            line = read(proc, 2)
            assert line.startswith('off ') and int(line.split()[1]) < 500, line
            assert closed.wait(3) and freed.wait(3)
            wait(job, 'queued')
            asya('ask/cancel', id=job)
            print('ok    стоп, соединение оборвано, модель выгружена, задание возвращено')
        with node(address, key, port) as proc:
            proc.stdin.close()
            assert proc.wait(6) == 0
            assert not borya('me')['nodes'][0]['on']
            print('ok    при выходе центр получил leave')
        with node(address, key, port) as proc:
            other = Link(key, address)
            session = other('node/enter', models=[MODEL], share=100)['session']
            assert read(proc).startswith('stopped Этот вход закрыт')
            other('node/leave', session=session)
            print('ok    второй вход закрыл первый')
        with node(address, key, port) as proc:
            for _ in range(3):
                ask('отказ')
            assert read(proc).startswith('stopped 3 задания')
            print('ok    три отказа подряд')
        with node(address, key, port) as proc:
            ollama.shutdown()
            ollama.server_close()
            ask('нет связи')
            assert read(proc).startswith('stopped Нейросеть')
        with node(address, key, port, 'dead'):
            print('ok    Ollama недоступна при счёте и при включении')
        assert 'Счёт сходится.' in run('state')
    finally:
        centre.kill()
        centre.wait()


if __name__ == '__main__':
    subprocess.run(['dotnet', 'build', 'Tests.csproj'], cwd=HERE, check=True)
    with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer((HOST, 0), Ollama) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        check(tmp, server)
