# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-18

First release.

### Added
- `rocq-buildspeed report`: critical path, `Qed` share, `-vos` estimate, `make -jN` simulation with an optional SMT model, slowest sentences, JSON output.
- `scripts/rocqchk-par.sh`: parallel `rocqchk` over independent libraries, largest first, memory-aware admission, deterministic summary.
- `scripts/smt-scaling.sh`: throughput of 1, 2, 3 cores and 6 threads for a user-supplied command.
- Example project in `examples/mini` and measured results in `docs/findings.md`.
