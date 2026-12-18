# rocq-buildspeed

Where does the time of a Rocq build go, and what would speed it up?

Three small tools, standard library and POSIX shell only:

| Tool | What it does |
|---|---|
| `rocq-buildspeed report` | From the per-sentence timing files of an earlier build: total work, critical path, share of time in `Qed` proofs, estimate of the `-vos` gain, simulation of `make -jN`, slowest sentences. Builds nothing. |
| `scripts/rocqchk-par.sh` | Runs `rocqchk` (the independent kernel checker) on several libraries at once, largest first, within a memory budget. Same output and exit status as a sequential loop. |
| `scripts/smt-scaling.sh` | Measures, with your own workload, what extra cores and SMT threads really give you (1, 2, 3 cores, 6 threads), so that `-jN` and the parallel checker are sized on data. |

Measured results on a real 150-module project are in [docs/findings.md](docs/findings.md).

## Install

```sh
python -m pip install .        # provides the `rocq-buildspeed` command
```

or run `python rocq_buildspeed.py` directly. Python 3.9 or later, no dependency. The scripts need `bash`; `smt-scaling.sh` also needs Linux `taskset` and `bc`.

## Quick start

Build once with timing files (`M.time` next to `M.v`) and keep the dependency list:

```sh
rocq dep -Q . Mini *.v > deps.mk
rocq c -Q . Mini -time-file Base.time Base.v      # for each module
rocq-buildspeed report . --cores 2 -j 1,2,4
```

`examples/mini` holds a four-module project with real timing files. `rocq-buildspeed report examples/mini --cores 2 -j 1,2,4` prints:

```text
modules: 4   total work: 7.9 s
time by proof terminator: Qed 7 s (83.8 %) ; other 1 s (16.2 %)

critical path: 7.5 s over 3 modules (96 % of the work)
  largest on the path: Left:7 Base:1 Top:0
with -vos (proofs ended by Qed skipped; upper bound):
  work 1.3 s (-83.8 %), critical path 1.0 s
  still slow under -vos on its path: Top:0 Base:0 Right:0

make -jN (list scheduling, longest remaining path first):
      N     normal (s)      with -vos    lower bound
      1            7.9            1.3            7.9
      2            7.5            1.0            7.5
      4            7.5            1.0            7.5
  -j2 -> -j4 gains less than 2 %: the build is bounded by its critical path past -j2.

slowest sentences (seconds, module, characters, terminator of the enclosing proof, sentence << statement):
      3.5 s  Left                     270-274  Qed      Qed.  <<  Lemma left_slow : Z.of_nat (fold_left Nat.add (seq 0 1000) 0) = 499500%Z. Proof. vm_comput
      2.7 s  Left                     245-269  Qed      vm_compute; reflexivity.  <<  Lemma left_slow : Z.of_nat (fold_left Nat.add (seq 0 1000) 0) = 499500%Z. Proof. vm_comput
      0.3 s  Base                     0-49  other    From Stdlib Require Import Ari...  <<  From Stdlib Require Import Arith Lia List ZArith. Definition double (n : nat) := n + n.
      0.3 s  Left                     0-49  other    From Stdlib Require Import Ari...  <<  From Stdlib Require Import Arith Lia List ZArith. Require Import Mini.Base. Lemma left_su
      0.3 s  Top                      0-42  other    From Stdlib Require Import Ari...  <<  From Stdlib Require Import Arith Lia List. Require Import Mini.Base Mini.Left Mini.Right.
      0.2 s  Right                    0-42  other    From Stdlib Require Import Ari...  <<  From Stdlib Require Import Arith Lia List. Require Import Mini.Base. Lemma right_sum : fo
      0.2 s  Base                     304-308  Qed      Qed.  <<  Lemma base_slow : Z.of_nat (fold_left Nat.add (seq 0 300) 0) = 44850%Z. Proof. vm_compute;
      0.1 s  Base                     279-303  Qed      vm_compute; reflexivity.  <<  Lemma base_slow : Z.of_nat (fold_left Nat.add (seq 0 300) 0) = 44850%Z. Proof. vm_compute;
      0.1 s  Right                    43-68  other    Require Import Mini.Base.  <<  From Stdlib Require Import Arith Lia List. Require Import Mini.Base. Lemma right_sum : fo
      0.1 s  Top                      43-89  other    Require Import Mini.Base Mini....  <<  From Stdlib Require Import Arith Lia List. Require Import Mini.Base Mini.Left Mini.Right.
      0.0 s  Right                    139-166  Qed      intros; unfold double; lia.  <<  Lemma right_sum : forall n m, double (n + m) = 2 * n + 2 * m. Proof. intros; unfold double
      0.0 s  Left                     164-237  other    Lemma left_slow : Z.of_nat (fo...  <<  Lemma left_sum : forall n, double n = 2 * n. Proof. intro n; unfold double; lia. Qed. Lem
```

Reading it: the critical path is almost the whole work, so extra jobs do not help (`-j2 -> -j4` gains nothing); 84 % of the time sits in proofs ended by `Qed`, which `-vos` would skip; the slowest sentences point at the proofs to speed up.

Options of `report`: `--deps FILE` (default `deps.mk`, `.depend` or `.Makefile.rocq.d` in the directory), `--top N`, `-j LIST`, `--cores N` and `--smt-gain G` (model N cores with two threads each; default gain 1.15 per second thread), `--json`.

## Parallel `rocqchk`

```sh
scripts/rocqchk-par.sh --out logs -j auto \
    -Q deps/coqutil/src/coqutil coqutil \
    --lib coqutil=deps/coqutil/src/coqutil:coqutil \
    --lib mylib=build/mylib:MyLib
```

One `NAME.log`, `NAME.rc`, `NAME.axioms` per library and a `summary.txt` in the order of the command line. `-j auto` is min(libraries, physical cores - 1). A library starts only when `MemAvailable` allows it (`--mem-reserve-kb`), at least `--spacing` seconds after the previous start. `scripts/rocqchk-par.sh --help` lists everything.

## Measuring SMT on your machine

```sh
scripts/smt-scaling.sh --cpus "2 4 6 3 5 7" --out scaling -- sh -c 'cd work && rocqchk -o -silent ... '
```

Pick a real, single-threaded job of a minute or more; a synthetic loop says nothing about your workload. Run it on an idle machine and treat a single pass as indicative.

## Limits

- Every number from `report` is derived from timings of an earlier build: it is a model, not a measurement. The list scheduler ignores memory bandwidth and I/O.
- `-vos` skips `Qed` proofs, so the estimate is an upper bound; it also yields no `.vo` that `rocqchk` can check.
- `report` needs `-time-file` output (Rocq 9.x format `Chars A - B [text] S secs`) and the sources next to it, to tell proof terminators apart.
- Sentence classification is textual (comments are stripped, `Qed`/`Defined`/`Admitted`/`Abort`/`Save` recognised); unusual proof styles may be misclassified. Modules whose offsets do not match are listed as a warning.
- The checker script does not know which libraries depend on which: give it libraries that can be checked independently (each is loaded with all `-Q`/`-R` paths).

## Tests

```sh
python -m unittest -v tests.test_rocq_buildspeed
python3 -m unittest -v tests.test_rocqchk_par     # bash, no Rocq needed (stub checker)
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Licensed under the [Apache License 2.0](LICENSE).
