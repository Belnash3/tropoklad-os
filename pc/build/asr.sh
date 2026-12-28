#!/bin/bash
set -euo pipefail
mkdir -p tiny/src files
if [[ ! -f tiny/Cargo.toml ]];then tar xf tiny.tar -C tiny;fi
cp pc/asr/main.rs tiny/src/main.rs
docker run --rm --network none --user "$(id -u):$(id -g)" -v "$PWD/tiny:/tiny" -w /tiny -e CARGO_HOME=/tmp/cargo -e HOME=/tmp -e CARGO_BUILD_JOBS=2 rust@sha256:47145dcd375f5f2a29b245a79009b5a341c6001cf42e9bff5f5e5ab9f4abf16a cargo build --frozen --offline --release --bin tinyasr || docker run --rm --network none --user "$(id -u):$(id -g)" -v "$PWD/tiny:/tiny" -w /tiny -e CARGO_HOME=/tmp/cargo -e HOME=/tmp -e CARGO_BUILD_JOBS=2 rust@sha256:47145dcd375f5f2a29b245a79009b5a341c6001cf42e9bff5f5e5ab9f4abf16a cargo build --offline --release --bin tinyasr
install -m755 tiny/target/release/tinyasr files/tropo-asr
docker run --rm -i --network none -v "$PWD/files:/opt/test:ro" -v "$PWD/tiny-model:/usr/share/tropoklad/asr:ro" archlinux@sha256:ff915a70e9b20e35d4bd0b596df4d5955ad252c3df03b9fcc8f71890ea5ae334 /opt/test/tropo-asr ru </dev/null

