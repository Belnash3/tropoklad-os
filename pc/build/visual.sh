#!/bin/bash
set -euo pipefail
root=$1
[[ "$root" == /fs || "$root" == / ]] || exit 1
install -m644 runtime/tropoklad-{chat,system,install,settings,link}.desktop "$root/usr/share/applications/"
install -Dm644 runtime/link.svg "$root/usr/share/icons/hicolor/scalable/apps/tropoklad-link.svg"
install -m644 runtime/{shell.py,voice_input.py,style.css} "$root/usr/lib/tropoklad/"
install -m755 runtime/{tropo-desk,tropo-tools,tropo-manage,tropo-theme} "$root/usr/bin/"

