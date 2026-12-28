import socket,json,sys
from pathlib import Path
p=Path("tmp/vm",sys.argv[1])
s=socket.socket(socket.AF_UNIX)
s.connect(str(p/"qmp"))
stream=s.makefile("rb")
stream.readline()
def send(name,**items):
    s.sendall(json.dumps({"execute":name,"arguments":items}).encode()+b"\n")
    while True:
        response=json.loads(stream.readline())
        if "error" in response:raise RuntimeError(response)
        if "return" in response:return response["return"]
send("qmp_capabilities")
if sys.argv[2]=="shot":
    file=str(p.resolve()/(sys.argv[3]+".png"))
    send("screendump",filename=file,format="png")
elif sys.argv[2]=="key":
    send("send-key",keys=[{"type":"qcode","data":x} for x in sys.argv[3:]])
elif sys.argv[2]=="quit":send("quit")

