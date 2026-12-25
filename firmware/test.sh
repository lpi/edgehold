#!/bin/bash
# Host tests. ./test.sh: a few minutes less than ./test.sh all, which also cuts the power at every single byte.
set -e
cd "$(dirname "$0")/.."
export PATH=$PATH:$HOME/.local/bin
uv sync -q
uv run -q pytest -q firmware "${@:2}"
if [ "$1" = all ]; then
    mkdir -p firmware/out
    gcc -O2 -Wall -Wextra -Ifirmware/core -o firmware/out/ring_test firmware/host/ring_test.c firmware/core/frame.c
    for i in 0 1 2 3; do firmware/out/ring_test 4 $i > firmware/out/ring_$i.txt & done; wait
    cat firmware/out/ring_?.txt; [ "$(cat firmware/out/ring_?.txt | grep -c ' 0 lost, 0 corrupt')" = 4 ]
fi
