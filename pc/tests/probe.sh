for i in {1..38};do test -S "$XDG_RUNTIME_DIR/tropo-shell.sock" && test -S "$XDG_RUNTIME_DIR/tropo-vnc.sock" && break;sleep 1;done
sleep 3
echo @@SYSTEM
systemctl --failed --no-pager -l
systemctl is-active sshd greetd tropo-web
id tropo
asuser systemctl --user is-active tropoklad-server tropo-shell tropo-display pipewire pipewire-pulse wireplumber
ls -l /run/user/1000/ | head -23
echo @@SHELL
asuser swaymsg -r -t get_outputs | jq -c '.[]|[.name,.active,.rect]'
asuser pactl list short sinks
asuser pactl list short sources
asuser tropo --version
asuser tropo voice
asuser /usr/lib/tropo/malysh --json ask 'РѕС‚РєСЂРѕР№ С‚РµСЂРјРёРЅР°Р»'
sleep 1
asuser swaymsg -r -t get_tree | jq -r '..|objects|select(.app_id)|[.app_id,.name]|@tsv' |head
# The assistant may decline to open the terminal. Close only our disposable window.
asuser swaymsg 'exec foot --app-id=tropo-probe' >/dev/null
for i in {1..30}; do
    if asuser swaymsg -r -t get_tree | jq -e '..|objects|select(.app_id=="tropo-probe")' >/dev/null; then
        asuser swaymsg '[app_id="tropo-probe"] kill' && echo @@TERMINAL
        break
    fi
    sleep .25
done
asuser systemctl --user is-active pipewire-pulse.service && echo @@PULSE
asuser python3 -I - <<'PY'
import json, subprocess, tempfile, time, urllib.request, uuid

with tempfile.TemporaryDirectory() as tmp:
    cmd = ["tropo-community", "hub", "--db", tmp+"/probe.sqlite"]
    def add(name):
        return subprocess.check_output(cmd+["--add", name], text=True).strip()
    a, b = add("alice"), add("boris")
    def api(key, op, **data):
        req = urllib.request.Request("http://127.0.0.1:18765/api/"+op,
            json.dumps(data).encode(), {"Authorization":"Bearer "+key,"Content-Type":"application/json"})
        with urllib.request.urlopen(req, timeout=4) as reply:
            return json.load(reply)
    with subprocess.Popen(cmd+["--port","18765"]) as hub:
        try:
            for i in range(60):
                if hub.poll() is not None:
                    raise RuntimeError("Coordinator stopped")
                try:
                    api(a,"chat")
                    break
                except urllib.error.URLError:
                    time.sleep(.2)
            for peer, body in [("", "public"), ("boris", "private")]:
                api(a,"send",peer=peer,body=body,nonce=uuid.uuid4().hex)
            for peer, body in [("", "public"), ("alice", "private")]:
                assert [m["body"] for m in api(b,"chat",peer=peer)["messages"]] == [body]
            print("@@COMMUNITY")
        finally:
            hub.terminate()
PY
asuser tropo-desk menu
sleep 2
echo @@LOGS
tail -24 /home/tropo/.local/state/tropoklad/sway.log
journalctl -b --no-pager --output=cat -u greetd -u tropo-web -u 'user@1000.service' | grep -E 'failed|[Ee]rror|[Ww]arn|tropo|Gtk|Traceback|^  ' | tail -32
journalctl -b --no-pager --output=cat _SYSTEMD_USER_UNIT=tropo-shell.service | tail -24
journalctl -b --no-pager --output=cat _SYSTEMD_USER_UNIT=tropo-display.service | tail -10
echo @@PROBE

