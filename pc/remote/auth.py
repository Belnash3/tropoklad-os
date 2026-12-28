#!/usr/bin/python3 -I
"""One local PAM request per socket. Fixed account. Never log the supplied passwords."""
import fcntl,json,subprocess,sys,pam

def valid(s):
    return isinstance(s,str) and 0<len(s.encode("utf-8"))<=192 and not any(ord(ch)<32 for ch in s)
def check():
    raw=sys.stdin.buffer.readline(2049)
    if len(raw)>2048:return "denied"
    req=json.loads(raw)
    old=req.get("password")
    if req.get("user")!="tropo" or not valid(old):return "denied"
    auth=pam.PamAuthenticator()
    if auth.authenticate("tropo",old,service="tropo-web",resetcreds=False):
        return "ok"
    # pam_acct_mgmt reaches NEW_AUTHTOK_REQD only after authentication succeeds.
    if auth.code!=pam.PAM_NEW_AUTHTOK_REQD:return "denied"
    new=req.get("new")
    if not new:return "expired"
    if not valid(new) or len(new)<12 or ":" in new or new==old or new.strip()!=new:return "weak"
    # Serialise the initial password transition and recheck after acquiring the lock.
    with open("/run/tropo-first-login.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        auth=pam.PamAuthenticator()
        auth.authenticate("tropo",old,service="tropo-web",resetcreds=False)
        if auth.code!=pam.PAM_NEW_AUTHTOK_REQD:return "denied"
        p=subprocess.run(["/usr/bin/chpasswd"],input=("tropo:"+new+"\n").encode(),
                        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=12)
        return "ok" if p.returncode==0 else "weak"
if __name__=="__main__":
    try:reply=check()
    except Exception:reply="denied"
    print(reply,flush=True)

