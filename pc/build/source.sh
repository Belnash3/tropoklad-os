#!/usr/bin/env bash
# An explicit allowlist keeps credentials, browser profiles, machine state and VM disks out.
set -euo pipefail
cd "$(dirname "$0")/../.."
bash pc/build/rebuild.sh check
test -d out
tar --format=posix --sort=name --numeric-owner --owner=0 --group=0 \
    --exclude='.git' --exclude='*.sqlite*' --exclude='*.db-wal' --exclude='*.db-shm' --exclude='*.pem' --exclude='.env' --exclude=.brain --exclude=__pycache__ --exclude=node_modules --exclude='*.key' \
    --exclude='*.p12' --exclude='*.jks' --exclude='*.pyc' --exclude='*.apk' --exclude='*.iso' \
    -czf out/Tropoklad-PC-0.5.1-preview-source.tar.gz \
    pc tro om tiny/{src,include,Cargo.toml,Cargo.lock,README.md,LICENSE} tiny-model/*.gz \
    files/{web,legal} db/{core,extra}.db tmp/{plan,wanted,pacman.conf}
sha256sum out/Tropoklad-PC-0.5.1-preview-source.tar.gz
