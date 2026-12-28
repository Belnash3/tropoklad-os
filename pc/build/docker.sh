#!/bin/bash
set -euo pipefail
mkdir -p fs
IMAGE=archlinux@sha256:ff915a70e9b20e35d4bd0b596df4d5955ad252c3df03b9fcc8f71890ea5ae334
docker run --rm --network none --name tro-gzpx-$$ -v "$PWD/out:/out" -v "$PWD/fs:/fs" -v "$PWD/pc:/project:ro" -v "$PWD/om:/om:ro" -v "$PWD/tro:/tro:ro" -v "$PWD/cache:/cache:ro" -v "$PWD/db:/db:ro" -v "$PWD/tmp:/plan:ro" -v "$PWD/files:/files:ro" -v "$PWD/tiny-model:/asr:ro" -v "$PWD/tiny:/tiny:ro" "$IMAGE" bash "/project/build/$1.sh" "${@:2}"

