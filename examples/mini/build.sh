#!/usr/bin/env bash
# Rebuilds the .time files and deps.mk of this example (needs rocq on PATH).
set -eu
cd "$(dirname "$0")"
rocq dep -Q . Mini Base.v Left.v Right.v Top.v | sed "s# [^ ]*rocqworker\$##" > deps.mk
for m in Base Left Right Top; do
  rocq c -Q . Mini -time-file "$m.time" "$m.v"
done
