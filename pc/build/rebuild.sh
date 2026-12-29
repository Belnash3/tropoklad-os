#!/usr/bin/env bash
# Portable entry point for the source archive. Run as your normal user on Linux x86_64.
set -euo pipefail
cd "$(dirname "$0")/../.."
action=${1:-all}
case "$action" in check|fetch|all|images) ;; *) echo 'Usage: bash pc/build/rebuild.sh [check|fetch|all|images]' >&2;exit 2;; esac
[[ $(uname -m) == x86_64 && -e tro/src/tropo/agent.py && -e om/LICENSE && -d tiny/src ]]
python3 -B -c 'import sys; assert sys.version_info >= (3,11)'
# No dependency on an existing local WSL or Git checkout.
for d in fs out cache tmp files db tiny tiny-model;do
    [[ ! -L "$d" ]] || { echo "Refusing symlinked $d directory";exit 2; }
done
mkdir -p tmp files out cache
sha256sum -c pc/build/inputs.sha256
sha256sum --quiet -c pc/build/upstream.sha256
python3 -B -m unittest discover -s pc/tests
for f in pc/build/*.sh pc/runtime/{screen,start,tropo-manage,tropo-session,tropo-tools} pc/tests/*.sh;do bash -n "$f";done
if [[ $action == check ]];then exit 0;fi
for tool in docker curl xorriso;do command -v "$tool" >/dev/null;done
test -e /var/run/docker.sock || docker info >/dev/null
test -e live.iso || {
    curl -fL --proto '=https' --retry 3 -o live.iso.part \
       https://github.com/tropoklad/tropoklad-os/releases/download/v0.1.1/tropoklad-0.1.1-x86_64.iso
    echo "d51a0cd8890620f650eed21628c9a01cfafb4de14f51618327ff01b68ae2f96e  live.iso.part"|sha256sum -c -
    mv live.iso.part live.iso
}
echo "d51a0cd8890620f650eed21628c9a01cfafb4de14f51618327ff01b68ae2f96e  live.iso"|sha256sum -c -
if [[ $action != images ]];then
    python3 -B pc/build/fetch.py
    python3 -B pc/build/signatures.py
    for f in tiny-model/*.gz;do gzip -dc "$f" >"${f%.gz}";done
    bash pc/build/asr.sh
    if [[ $action == fetch ]];then exit 0;fi
    [[ ! -e fs/etc/os-release ]] || { echo 'A build exists. Reuse it with images or extract a new folder.' >&2;exit 2; }
    bash pc/build/docker.sh root
    bash pc/build/docker.sh base
fi
test -s files/tropo-asr && test -f fs/etc/tropoklad/login.toml
bash pc/build/docker.sh stage
for edition in desktop server;do
    bash pc/build/docker.sh squash "$edition" 8
    bash pc/build/iso.sh "$edition"
done
sha256sum out/{desktop,server}.iso |tee out/SHA256SUMS

