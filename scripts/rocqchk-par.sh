#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# rocqchk-par.sh: check several Rocq libraries with rocqchk at the same time, within a memory budget.
#
# rocqchk (the independent kernel checker) is single-threaded, and the usual `make validate` runs one process over everything.
# Libraries that do not depend on each other can be checked side by side. This script starts one rocqchk per library,
# largest library first (so the longest job never starts last), keeps at most N running, and starts the next one only when
# enough memory is available. Output and exit status do not depend on N.
#
# Usage:
#   rocqchk-par.sh --out DIR [-j N|auto] [-Q DIR LOGICAL | -R DIR LOGICAL]... --lib NAME=DIR[:PREFIX]...
#
#   --lib NAME=DIR[:PREFIX]  a library to check: every *.vo under DIR (recursively); PREFIX is the logical path of DIR
#                            (empty when DIR is compiled at the root). The library is also bound with -R, so it can load itself.
#   -Q DIR LOGICAL, -R DIR LOGICAL   further load paths (dependencies that are loaded but not checked here), as for rocqchk.
#   --out DIR                one NAME.log, NAME.rc, NAME.axioms per library, then summary.txt.
#   -j N | auto              libraries checked at once (default 1: sequential, the same as a plain loop).
#                            auto = min(number of libraries, physical cores - 1, at least 1).
#   --mem-reserve-kb K       start the next library only if MemAvailable >= K (default 4000000). When nothing runs it always starts.
#   --spacing S              wait at least S seconds between two starts, so that memory usage can show (default 30).
#   --rchk CMD               the checker (default: $RCHK or rocqchk). Called as: CMD -o -silent LOADPATHS MODULES...
#   --order size|given       start order of the parallel runs: size = biggest .vo total first (default), given = command line order.
#
# Summary line per library: NAME : OK | FAILED rc=N - MODULES modules, SECONDS s, AXIOMS axioms[, peak MB]
# The axioms listed are those of the whole loaded context (rocqchk prints them once, for everything it loaded), not those of one theorem.
# Exit status: 0 if every library was checked successfully; 1 if one failed or had no .vo; 2 on a usage error.
set -u

die() { echo "rocqchk-par: $*" >&2; exit 2; }

OUT=""; PAR=1; MEMRES=4000000; SPACING=30; RCHK="${RCHK:-rocqchk}"; ORDER=size
flags=(); libs=()
while [ $# -gt 0 ]; do
  case "$1" in
    --out) [ $# -ge 2 ] || die "--out needs a directory"; OUT="$2"; shift 2;;
    -j) [ $# -ge 2 ] || die "-j needs a number or auto"; PAR="$2"; shift 2;;
    -j[0-9]*) PAR="${1#-j}"; shift;;
    -Q|-R) [ $# -ge 3 ] || die "$1 needs a directory and a logical path"; flags+=("$1" "$2" "$3"); shift 3;;
    --lib) [ $# -ge 2 ] || die "--lib needs NAME=DIR[:PREFIX]"; libs+=("$2"); shift 2;;
    --mem-reserve-kb) [ $# -ge 2 ] || die "--mem-reserve-kb needs a number"; MEMRES="$2"; shift 2;;
    --spacing) [ $# -ge 2 ] || die "--spacing needs a number of seconds"; SPACING="$2"; shift 2;;
    --rchk) [ $# -ge 2 ] || die "--rchk needs a command"; RCHK="$2"; shift 2;;
    --order) [ $# -ge 2 ] || die "--order needs size or given"; ORDER="$2"; shift 2;;
    -h|--help) sed -n '2,/^set -u/p' "$0" | sed '$d;s/^# \{0,1\}//'; exit 0;;
    *) die "unknown argument: $1 (try --help)";;
  esac
done
[ -n "$OUT" ] || die "--out DIR is required"
[ ${#libs[@]} -gt 0 ] || die "at least one --lib NAME=DIR[:PREFIX] is required"
case "$ORDER" in size|given) ;; *) die "--order must be size or given";; esac
for s in "$MEMRES" "$SPACING"; do case "$s" in ''|*[!0-9]*) die "numbers expected for --mem-reserve-kb and --spacing";; esac; done

physical_cores() {
  local c=""
  command -v lscpu >/dev/null 2>&1 && c=$(lscpu -p=Core,Socket 2>/dev/null | grep -v '^#' | sort -u | wc -l)
  [ -n "$c" ] && [ "$c" -gt 0 ] 2>/dev/null || c=$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 1)
  echo "$c"
}
if [ "$PAR" = auto ]; then
  PAR=$(( $(physical_cores) - 1 )); [ "$PAR" -ge 1 ] || PAR=1
  [ "$PAR" -le ${#libs[@]} ] || PAR=${#libs[@]}
fi
case "$PAR" in ''|*[!0-9]*|0) die "-j must be an integer >= 1 or auto (got '$PAR')";; esac

mkdir -p "$OUT" || die "cannot create $OUT"; OUT="$(cd "$OUT" && pwd)"
name_of() { echo "${1%%=*}"; }
dir_of()  { local r="${1#*=}"; echo "${r%%:*}"; }
prefix_of() { local r="${1#*=}"; [[ "$r" == *:* ]] && echo "${r#*:}" || echo ""; }
for s in "${libs[@]}"; do
  [[ "$s" == *=* ]] || die "bad --lib '$s' (expected NAME=DIR[:PREFIX])"
  flags+=(-R "$(dir_of "$s")" "$(prefix_of "$s")")
done
fsize() { stat -c %s "$1" 2>/dev/null || stat -f %z "$1" 2>/dev/null || echo 0; }
have_gtime=0; /usr/bin/time -f %M true >/dev/null 2>&1 && have_gtime=1

# check_one SPEC: check one library; write NAME.log/.rc/.axioms; print its summary line; return 0 on success.
check_one() {
  local s="$1" n d p f rel m rc t0 peak="" extra=""
  n=$(name_of "$s"); d=$(dir_of "$s"); p=$(prefix_of "$s")
  local mods=()
  while IFS= read -r f; do
    rel=${f#"$d"/}; rel=${rel%.vo}; m=${rel//\//.}
    [ -n "$p" ] && m="$p.$m"
    mods+=("$m")
  done < <(find "$d" -name '*.vo' 2>/dev/null | sort)
  if [ ${#mods[@]} -eq 0 ]; then echo "$n : FAILED - no .vo under $d"; echo 1 > "$OUT/$n.rc"; return 1; fi
  t0=$(date +%s)
  if [ "$have_gtime" = 1 ]; then
    /usr/bin/time -f %M -o "$OUT/$n.peak" "$RCHK" -o -silent "${flags[@]}" "${mods[@]}" > "$OUT/$n.log" 2>&1; rc=$?
    # when the checker is killed, time may write nothing useful: keep only a plain number
    peak=$(tail -n 1 "$OUT/$n.peak" 2>/dev/null | grep -E '^[0-9]+$' || true)
  else
    "$RCHK" -o -silent "${flags[@]}" "${mods[@]}" > "$OUT/$n.log" 2>&1; rc=$?
  fi
  echo "$rc" > "$OUT/$n.rc"
  awk '/^\* Axioms:/{a=1;next} a&&/^$/{a=0} a{gsub(/^ +/,"");print}' "$OUT/$n.log" | sort -u > "$OUT/$n.axioms"
  [ -n "$peak" ] && extra=", peak $((peak / 1024)) MB"
  echo "$n : $([ "$rc" -eq 0 ] && echo OK || echo "FAILED rc=$rc") - ${#mods[@]} modules, $(( $(date +%s) - t0 )) s, $(wc -l < "$OUT/$n.axioms" | tr -d ' ') axioms$extra"
  if [ "$rc" -ne 0 ]; then
    echo "  first error: $(grep -m1 -i -E 'error|anomaly|not found|cannot|killed' "$OUT/$n.log" || echo '(none found in the log)')"
    return 1
  fi
}

mem_available_kb() {   # large number when /proc/meminfo is absent (the check is then skipped)
  awk '/^MemAvailable:/{print $2; f=1} END{if(!f) print 999999999999}' /proc/meminfo 2>/dev/null || echo 999999999999
}

: > "$OUT/summary.txt"
bad=0
if [ "$PAR" -eq 1 ]; then
  for s in "${libs[@]}"; do
    check_one "$s" | tee -a "$OUT/summary.txt"
    [ "${PIPESTATUS[0]}" -eq 0 ] || bad=$((bad + 1))
  done
else
  start_order=("${libs[@]}")
  if [ "$ORDER" = size ]; then
    mapfile -t start_order < <(for s in "${libs[@]}"; do
      t=0; while IFS= read -r f; do t=$(( t + $(fsize "$f") )); done < <(find "$(dir_of "$s")" -name '*.vo' 2>/dev/null)
      printf '%s\t%s\n' "$t" "$s"
    done | sort -t "$(printf '\t')" -k1,1nr -s | cut -f2-)
  fi
  last=0
  for s in "${start_order[@]}"; do
    n=$(name_of "$s"); rm -f "$OUT/$n.status" "$OUT/$n.part"
    while :; do
      run=$(jobs -rp | wc -l)
      [ "$run" -eq 0 ] && break
      if [ "$run" -lt "$PAR" ] && [ $(( $(date +%s) - last )) -ge "$SPACING" ] && [ "$(mem_available_kb)" -ge "$MEMRES" ]; then break; fi
      sleep 1
    done
    ( check_one "$s" > "$OUT/$n.part"; echo $? > "$OUT/$n.status" ) &
    last=$(date +%s)
  done
  wait
  for s in "${libs[@]}"; do      # report in command-line order, whatever the start order was
    n=$(name_of "$s")
    tee -a "$OUT/summary.txt" < "$OUT/$n.part"
    [ "$(cat "$OUT/$n.status" 2>/dev/null || echo 1)" = 0 ] || bad=$((bad + 1))
  done
fi
[ "$bad" -eq 0 ]
