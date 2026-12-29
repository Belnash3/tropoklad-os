"""Isolated test only. Accept named ISO files and disposable qcow2 disks, no host devices."""
import argparse,base64,json,os,shutil,socket,subprocess,sys,time
from pathlib import Path
ap=argparse.ArgumentParser()
ap.add_argument("edition",choices=["desktop","server"])
ap.add_argument("boot",choices=["bios","uefi"])
ap.add_argument("--test",default="probe")
ap.add_argument("--patch",default="")
ap.add_argument("--fixture",default="")
ap.add_argument("--seconds",type=int,default=200)
ap.add_argument("--ram",type=int,default=1920)
ap.add_argument("--file-memory",action="store_true",help="Back guest memory with a disposable mapping under tmp/vm")
ap.add_argument("--keep",action="store_true")
ap.add_argument("--install",action="store_true")
ap.add_argument("--ui",action="store_true")
ap.add_argument("--installed",action="store_true")
ap.add_argument("--port",type=int,default=38443)
args=ap.parse_args()
assert not args.install or not args.installed
if not args.test.replace("_","").isalnum() or not 640<=args.ram<=16384:
    ap.error("Invalid test or guest RAM setting")
name=args.edition+"-"+args.boot
vm=Path("tmp/vm")/name
if vm.resolve()!=Path.cwd()/vm:ap.error("Use a private VM directory without symlinks.")
vm.mkdir(parents=True,exist_ok=True)
log=vm/"serial.log"
qmp=vm/"qmp"
def cred(k,v):
    return ["-smbios","type=11,value=io.systemd.credential.binary:"+k+"="+base64.b64encode(v.encode()).decode()]
def drive(path,ro=True):
    path=Path(path)
    assert path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(Path.cwd())
    key="SCRIPT" if path.name=="guest.raw" else "INPUT"
    return ["-drive",f"file={path},id={key},if=none,format="+("raw,readonly=on" if ro else "qcow2"),
            "-device",f"virtio-blk-pci,drive={key},serial=TROPO_TEST_{key}"]
unit="""[Unit]
After=local-fs.target systemd-udev-trigger.service
[Service]
Type=oneshot
StandardOutput=append:/dev/ttyS0
StandardError=inherit
TimeoutStartSec=1800
ExecStart=/bin/bash -c 'for i in {1..35}; do test -b /dev/disk/by-id/virtio-TROPO_TEST_SCRIPT && break; sleep 1; done; exec bash /dev/disk/by-id/virtio-TROPO_TEST_SCRIPT'
"""
head="""#!/bin/bash
exec 2>&1
export LC_ALL=C.UTF-8
echo @@START
uname -r
cat /etc/tropoklad/edition
test -d /sys/firmware/efi && echo @@UEFI || echo @@BIOS
export XDG_RUNTIME_DIR=/run/user/1000
export DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus
asuser(){ runuser -u tropo -- env HOME=/home/tropo XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS SWAYSOCK="$(find /run/user/1000 -name 'sway-ipc*.sock' -print -quit 2>/dev/null)" WAYLAND_DISPLAY="$(find /run/user/1000 -type s -name 'wayland-*' -printf '%f' -quit 2>/dev/null)" "$@"; }
"""
if args.fixture:
    assert not args.patch
    head+="""mkdir -p /tmp/fixture
bsdtar xf /dev/disk/by-id/virtio-TROPO_TEST_INPUT -C /tmp/fixture
export PATH=/tmp/fixture:$PATH
"""
if args.patch:
    head+="""for i in {1..15};do test -b /dev/vdb && break;sleep 1;done
mkdir -p /run/patch
bsdtar xf /dev/disk/by-id/virtio-TROPO_TEST_INPUT -C /run/patch
bash /run/patch/patch.sh
echo @@PATCHED
"""
script=head+Path("pc/tests",args.test+".sh").read_text()+"\necho @@END\n"+("exit 0\n" if args.keep else "sync; systemctl poweroff -i --no-block;exit 0\n")
data=script.encode()
(vm/"guest.raw").write_bytes(data.ljust(((len(data)+511)//512)*512,b" "))
log.write_text("")
net=f"user,model=virtio-net-pci,restrict=on,hostfwd=tcp:127.0.0.1:{args.port}-:8443,hostfwd=tcp:127.0.0.1:{args.port+1}-:22"
cmd=["qemu-system-x86_64","-machine","q35,accel=kvm","-cpu","host","-smp","2","-m",str(args.ram),
     "-display","none","-no-reboot","-nic",net,"-monitor","none","-serial","file:"+str(log),
     "-qmp",f"unix:{qmp},server=on,wait=off","-device","virtio-rng-pci","-vga","virtio",
     "-sandbox","on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny",
     *cred("systemd.extra-unit.audit-pc.service",unit),*cred("systemd.unit-dropin.multi-user.target","[Unit]\nWants=audit-pc.service\n"),
     *drive(vm/"guest.raw")]
if args.file_memory:
    storage=vm/"memory"
    if storage.is_symlink():ap.error("Invalid guest memory directory")
    storage.mkdir(mode=0o700,exist_ok=True)
    cmd[2]+=",memory-backend=guestmem"
    cmd+=["-object",f"memory-backend-file,id=guestmem,size={args.ram}M,mem-path={storage},share=on,prealloc=off,dump=off"]
if not args.installed:
    iso=Path("out",args.edition+".iso")
    assert iso.is_file() and not iso.is_symlink()
    cmd+=["-drive",f"file={iso},if=none,id=c,format=raw,media=cdrom,readonly=on","-device","ide-cd,drive=c,bootindex=1"]
if args.patch or args.fixture:
    cmd+=drive(args.patch or args.fixture)
if args.install or args.installed or args.ui:
    disk=vm/("wizard.qcow2" if args.ui else "install.qcow2")
    if disk.is_symlink() or (disk.exists() and not disk.is_file()):ap.error("Invalid test disk")
    if args.install or args.ui:subprocess.run(["qemu-img","create","-f","qcow2",str(disk),"128G" if args.ui else "36G"],check=True)
    assert disk.is_file() and not disk.is_symlink()
    cmd+=["-drive",f"file={disk},id=target,if=none,format=qcow2,discard=unmap","-device","virtio-blk-pci,drive=target,serial=TROPO_TEST_VM,bootindex=2"]
if args.boot=="uefi":
    if not args.installed:shutil.copyfile("/usr/share/OVMF/OVMF_VARS_4M.fd",vm/"vars.fd")
    cmd+=["-drive","if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd","-drive",f"if=pflash,format=raw,file={vm}/vars.fd"]
start=time.monotonic()
print("Start",name,args.test,flush=True)
with subprocess.Popen(cmd) as q:
    try:
        shown=0
        while q.poll() is None and time.monotonic()-start<args.seconds:
            time.sleep(2)
            data=log.read_text(errors="replace")
            if "@@START" in data and len(data)>shown:
                if not shown:shown=data.index("@@START")
                print(data[shown:],end="",flush=True)
                shown=len(data)
            if args.keep and (vm/"quit").exists():
                (vm/"quit").unlink()
                break
    finally:
        if q.poll() is None:q.terminate()
        q.wait(timeout=10)
data=log.read_text(errors="replace")
print(name,round(time.monotonic()-start),"s",q.returncode,flush=True)
if "@@START" not in data:print(data[-500:])
required = ["@@END"]
if args.test == "probe":
    required.extend(["@@TERMINAL", "@@PULSE", "@@COMMUNITY", "@@PROBE"])
missing = [marker for marker in required if marker not in data.splitlines()]
if missing:
    print("Missing checks:", ", ".join(missing))
sys.exit(int(bool(missing)))

