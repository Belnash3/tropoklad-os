#!/bin/bash
set -euo pipefail
case "$1" in desktop|server) edition=$1 ;; *) exit 2 ;; esac
sfs=out/$edition.sfs
iso=out/$edition.iso
test -s "$sfs"
test -s live.iso
test -d fs/usr/lib/modules/7.3.11-arch1-2
mkdir -p tmp/$edition
( cd out; sha512sum "$edition.sfs" | sed -E 's/  .*/  airootfs.sfs/' ) >tmp/$edition/airootfs.sha512
echo "0.5.1-preview-$edition" >tmp/$edition/version
python3 - "$edition" <<'PY'
from pathlib import Path
import sys
entries=[]
for d in Path("fs/var/lib/pacman/local").glob("*/desc"):
    desc=d.read_text()
    n=desc.split("%NAME%\n")[1].splitlines()[0]
    v=desc.split("%VERSION%\n")[1].splitlines()[0]
    entries.append(n+" "+v)
Path(f"tmp/{sys.argv[1]}/pkglist.txt").write_text("\n".join(sorted(entries))+"\n")
PY
# Preserve the ISO creation stamp. Both the BIOS and the appended ESP look it up.
test ! -e "$iso.part"
xorriso -abort_on FAILURE -indev live.iso -outdev "$iso.part" \
    -map "$sfs" /arch/x86_64/airootfs.sfs -map tmp/$edition/airootfs.sha512 /arch/x86_64/airootfs.sha512 \
    -map tmp/$edition/pkglist.txt /arch/pkglist.x86_64.txt -map tmp/$edition/version /arch/version \
    -volume_date uuid 2026122713422000 -boot_image any replay -commit -end >tmp/$edition/xorriso.log 2>&1 || { tail -20 tmp/$edition/xorriso.log;exit 1; }
mv -f "$iso.part" "$iso"
xorriso -indev "$iso" -report_el_torito as_mkisofs 2>/dev/null | grep -E 'modification-date|^-V|^-b |^-e '
sha256sum "$iso"

