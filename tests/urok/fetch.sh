#!/bin/bash
set -euo pipefail
mkdir -p runtime
cd runtime
get() {
    if ! echo "$1  $2" | sha256sum -c --status 2>/dev/null; then
        curl -fsSL --retry 3 -o "$2" "$3"
    fi
    echo "$1  $2" | sha256sum -c
}
get 4cd8ffbb0425c49c50b56ff6b3d0a9add9ad1ae469611b9edd038e20d6cdab36 llama.tar.gz \
    https://github.com/ggml-org/llama.cpp/releases/download/b9000/llama-b9000-bin-ubuntu-x64.tar.gz
tar xzf llama.tar.gz
if [[ ${1:-} == tiny ]]; then
    get ac2d97712095a558e31573f62f466a3f9d93990898b0ec79d7c974c1780d524a tiny.gguf \
        https://huggingface.co/unsloth/Qwen3-0.6B-GGUF/resolve/50968a4468ef4233ed78cd7c3de230dd1d61a56b/Qwen3-0.6B-Q4_K_M.gguf
    exit 0
fi
get 00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4 model.gguf \
    https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/e87f176479d0855a907a41277aca2f8ee7a09523/Qwen3.5-4B-Q4_K_M.gguf
