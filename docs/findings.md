# Findings

Measurements and deductions from one real project: a Rocq 9.2 development of about 150 kernel modules on top of a bedrock2 base, on a 5-core, 10-thread machine (Ryzen 5 5600G, 28 GB). Status words: **measured** = timed on purpose, **replayed** = scheduling simulated on timings of older logs (within 12 % of the real duration on five logs), **deduced** = static computation, **assumed** = not tested.

## The critical path bounds the build

- Total work of the main chain: about 2 h 49 min; its critical path: 2 h 28 min (87 %). Replayed `make -jN`: 148.5 min at `-j2`, 148.0 min at `-j4`. More than 3 jobs is useless there; on the base library `-j10` saves only 2 minutes over `-j6`.
- Four sentences make 45 % of the critical path (42 min, 14.5 min and two of about 5 min). Speeding up those proofs is worth more than any build flag.

## `-vos` (assumed upper bound, partly measured)

- 77 % of the time of the main chain is in proofs ended by `Qed`, which `-vos` skips: critical path 148 min down to 28 min (deduced; an upper bound, since some statements still cost time).
- A trial on 22 modules: x3.6 with full `-vos`; editing a proof body costs 44 s instead of 271 s (x6.1) (measured).
- `-vos` output is for iteration only: it gives no `.vo` that `rocqchk` can check.

## Parallel `rocqchk` (measured)

`rocqchk` on three libraries (124, 98 and 113 modules), pinned to four logical CPUs:

| Libraries at once | 1 | 2 | 3 |
|---|---|---|---|
| Duration | 387 s | 225 s (x1.7) | 150 s (x2.6) |
| Peak memory per library | | about 1.1 to 1.35 GB | about 1.1 to 1.35 GB |

Summaries and axiom lists are identical to the sequential run; forced failures stay non-zero. The sequential baseline is probably inflated (an earlier run of two libraries took 140 s instead of 280 s), so read x1.5 as the prudent gain and x2.6 as the upper bound. Starting the largest library first matters when libraries differ in size: the longest job never starts last.

## Cores and SMT (measured, single pass, a neighbouring compile was running)

One `rocqchk` per pinned logical CPU, same library, 63 s alone:

| Case | Per copy | Throughput vs one copy |
|---|---|---|
| 2 copies on the two threads of one core | 78.0 s | x1.59 |
| 2 copies on two cores | 64.3 s | x1.93 |
| 3 copies on three cores | 84.9 s | x2.17 (ideal 3) |
| 6 copies on 3 cores x 2 threads | 139.9 s | x2.47 |

- SMT gain, 3 cores to 3 cores x 2 threads: **x1.14**; a pair on one core against two cores: x1.21. The commonly assumed 1.25 was optimistic; the default model gain is 1.15.
- Two cores scale (x1.93), three do not (x2.17): the per-copy time grows from 64 s to 85 s, which points at memory or shared cache (or at the noise of the neighbouring compile). Sizing parallel checks beyond 3 jobs is unlikely to pay. Repeat on an idle machine to separate the two causes.

## Not worth it here

Flat `make` (about -9 min, third-party Makefile to regenerate), one graph for base and kernel (-4 %), GC and transparent-huge-page tuning, `-no-glob`, `-async-proofs` (all within 1 %).
