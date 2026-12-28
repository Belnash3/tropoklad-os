#!/bin/bash
set -euo pipefail
test -e /.dockerenv && mountpoint -q /fs && mountpoint -q /out
case "$1" in desktop|server) ;; *) exit 2 ;; esac
bash /project/build/edition.sh "$1"
# Machine identity, private keys and the user's runtime never come from the builder.
test ! -s /fs/etc/machine-id
test ! -e /fs/etc/ssh/ssh_host_ed25519_key
test ! -e /fs/var/lib/tropo-link/key.pem
test -z "$(find /fs/etc/pacman.d/gnupg -name '*.key' -print -quit 2>/dev/null || :)"
: >/fs/dev/null
/fs/usr/lib/ld-linux-x86-64.so.2 --library-path /fs/usr/lib /fs/usr/bin/mksquashfs /fs "/out/$1.sfs" \
    -comp zstd -Xcompression-level "$2" -b 1M -processors 2 -mem 320M -noappend -no-progress \
    -e dev/null etc/shadow- etc/gshadow- etc/passwd- etc/group- var/lib/systemd/random-seed

