#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# smt-scaling.sh: how much throughput does a build gain from SMT threads and extra cores?
#
# Runs N identical copies of a command at the same time, each pinned to its own logical CPU with taskset, and compares throughput:
#   1 copy | 2 copies on the two threads of ONE core | 2 copies on two cores | 3 copies on three cores | 6 copies on three cores x 2 threads
# The command must be single-threaded and must not write to a shared output (the environment variable COPY holds the copy
# number "<case>-<i>", for a private output directory). Use the real workload, for example one `rocq c` or `rocqchk` run:
# SMT gain depends on the workload, a synthetic loop is not a substitute.
#
# Usage: smt-scaling.sh [--cpus "A B C A' B' C'"] [--out DIR] -- COMMAND [ARGS...]
#   --cpus   six logical CPUs: one thread of each of three cores (A B C), then their sibling threads (A' B' C') in the same
#            order (default "4 6 8 5 7 9", which suits Linux numbering where siblings are adjacent; check with
#            `cat /sys/devices/system/cpu/cpu0/topology/thread_siblings_list`).
#   --out    where per-copy timings are written (default ./smt-scaling.out).
# Prints the throughput of each case and two ratios: scaling from 1 to 3 cores (ideal 3) and the SMT gain from 3 cores to
# 3 cores x 2 threads (1 = no gain, 2 = perfect). Run it on an otherwise idle machine; background load shows up as noise.
set -u
CPUS="4 6 8 5 7 9"; OUT=./smt-scaling.out
while [ $# -gt 0 ]; do
  case "$1" in
    --cpus) CPUS="${2:?--cpus needs six CPU numbers}"; shift 2;;
    --out) OUT="${2:?--out needs a directory}"; shift 2;;
    --) shift; break;;
    -h|--help) sed -n '2,/^set -u/p' "$0" | sed '$d;s/^# \{0,1\}//'; exit 0;;
    *) echo "smt-scaling: unknown argument $1 (the command goes after --)" >&2; exit 2;;
  esac
done
[ $# -gt 0 ] || { echo "smt-scaling: no command given (usage: smt-scaling.sh [options] -- COMMAND ...)" >&2; exit 2; }
command -v taskset >/dev/null 2>&1 || { echo "smt-scaling: taskset not found (Linux only)" >&2; exit 2; }
command -v bc >/dev/null 2>&1 || { echo "smt-scaling: bc not found" >&2; exit 2; }
read -r -a cpu <<< "$CPUS"
[ ${#cpu[@]} -eq 6 ] || { echo "smt-scaling: --cpus needs exactly six numbers" >&2; exit 2; }
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"; : > "$OUT/scaling.txt"
rm -f "$OUT"/*.t
cmd=("$@")

run_case() {   # run_case NAME CPU... : one copy per CPU, all at once
  local name="$1"; shift
  local t0 i=0 c pids=()
  t0=$(date +%s.%N)
  for c in "$@"; do
    ( s=$(date +%s.%N); COPY="$name-$i" taskset -c "$c" "${cmd[@]}" > "$OUT/$name-$i.out" 2>&1; rc=$?
      echo "$(echo "$(date +%s.%N) - $s" | bc) $rc" > "$OUT/$name-$i.t" ) &
    pids+=($!); i=$((i + 1))
  done
  wait "${pids[@]}"
  local total mean
  total=$(echo "$(date +%s.%N) - $t0" | bc)
  mean=$(cat "$OUT/$name"-*.t | awk '{s+=$1; if ($2 != 0) bad++} END{printf "%.1f%s", s/NR, bad ? " (FAILED)" : ""}')
  printf '%-18s copies=%d  mean per copy=%s s  wall=%.1f s  throughput=%.2f copies/h\n' "$name" "$#" "$mean" "$total" \
    "$(echo "$# * 3600 / $total" | bc -l)" | tee -a "$OUT/scaling.txt"
}
run_case one-copy         "${cpu[0]}"
run_case two-same-core    "${cpu[0]}" "${cpu[3]}"
run_case two-cores        "${cpu[0]}" "${cpu[1]}"
run_case three-cores      "${cpu[0]}" "${cpu[1]}" "${cpu[2]}"
run_case six-threads      "${cpu[@]}"
tp() { awk -v k="$1" '$1==k{for(i=1;i<=NF;i++) if ($i ~ /^throughput=/){sub("throughput=","",$i); print $i}}' "$OUT/scaling.txt"; }
t1=$(tp one-copy); t3=$(tp three-cores); t6=$(tp six-threads); t2s=$(tp two-same-core); t2c=$(tp two-cores)
if [ -n "$t1" ] && [ -n "$t3" ] && [ -n "$t6" ] && [ -n "$t2s" ] && [ -n "$t2c" ]; then
  printf 'three cores vs one copy: x%.2f (ideal 3)   two threads of one core vs one copy: x%.2f   SMT gain, 3 cores -> 3 cores x 2 threads: x%.2f\n' \
    "$(echo "$t3 / $t1" | bc -l)" "$(echo "$t2s / $t1" | bc -l)" "$(echo "$t6 / $t3" | bc -l)" | tee -a "$OUT/scaling.txt"
fi
