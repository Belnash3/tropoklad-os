# Только в тестовой машине, после lib.sh.
fake_start() {
    python3 /run/test/podstava.py >/run/podstava.log &
    wait_for 15 'curl -fsS -d "{}" http://127.0.0.1:18442/api/generate' || return 1
    sed -i 's|^url = .*|url = "http://127.0.0.1:18442"|' /etc/tropo/agent.toml || return 1
    tropo model podstava
}
