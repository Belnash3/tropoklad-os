#!/bin/bash
set -euo pipefail
list=(runtime remote)
if [[ -d pc/install ]];then list+=(install);fi
tar -cf tmp/delta.tar -C "$PWD/pc" "${list[@]}" -C "$PWD/files" web -C "$PWD/pc/tests" patch.sh

