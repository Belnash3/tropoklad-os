#!/bin/bash
set -euo pipefail
mkdir -p tmp cache files out
if [ ! -e tro/src/tropo/agent.py ];then mkdir -p tro; tar xf mainLF.tar -C tro; fi
# An existing source bundle already provides tro/, db/ and the locked package plan.
for d in db/*.db;do tar tf "$d"|sed -n 's|^\(.*\)-[^/]*-[^/]*/desc$|\1|p' ;done > allpkgs
grep -v '^#' pc/build/packages|tr ' ' '\n'|sort -u|grep -v '^$' > tmp/list
echo 'missing:'
grep -Fvx -f allpkgs tmp/list || true
grep -Fx -f allpkgs tmp/list > tmp/wanted
cat >tmp/pacman.conf <<'EOF'
[options]
Architecture = auto
SigLevel = Required DatabaseOptional
ParallelDownloads = 5
DisableSandbox
[core]
Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch
[extra]
Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch
EOF
docker run --rm --network none -v "$PWD/db:/db:ro" -v "$PWD/tmp:/stage:ro" archlinux@sha256:ff915a70e9b20e35d4bd0b596df4d5955ad252c3df03b9fcc8f71890ea5ae334 bash -ec 'mkdir -p /rootfs/var/lib/pacman/sync;cp /db/*.db /rootfs/var/lib/pacman/sync;pacman --root /rootfs --config /stage/pacman.conf -Sp --noconfirm --print-format "%n %l %h %s" $(cat /stage/wanted)' > tmp/plan
wc -l tmp/plan
head -n2 tmp/plan
awk '{s+=$4}END{print s/1048576" MB"}' tmp/plan

