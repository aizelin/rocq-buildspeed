# Contributing to rocq-buildspeed

Thank you for your interest in improving `rocq-buildspeed`. Bug reports, test cases and patches are welcome.

## Ground rules

- Be respectful: this project follows the [Code of Conduct](CODE_OF_CONDUCT.md).
- Report security problems privately, as described in [SECURITY.md](SECURITY.md), not in public issues.
- The analysis tool is a single Python file that uses only the standard library, and the shell scripts use only POSIX tools plus
  `taskset`, `bc` and `awk`. Please keep it that way: no third-party runtime dependency.
- A change of behaviour comes with a test, and with an update of the README when it changes what the tool
  checks or does not check. The "limits" sections of the README are part of the contract.

## Development setup

```sh
git clone https://github.com/aizelin/rocq-buildspeed.git
cd rocq-buildspeed
python -m pip install -e .
rocq-buildspeed --version
```

## Running the tests

Python tests (no Rocq needed):

```sh
python -m unittest -v tests.test_rocq_buildspeed
```

Shell-script tests (Linux or WSL; they use stub checkers, no Rocq needed):

```sh
python3 -m unittest -v tests.test_rocqchk_par
```

Continuous integration runs both on every push and pull request (see `.github/workflows/ci.yml`).

## Submitting changes

1. Open an issue first for anything larger than a small fix, so the approach can be discussed.
2. Fork the repository and create a topic branch from `main`.
3. Keep commits focused, with a short imperative subject line in English ("Fix ...", "Add ...").
4. Add an `SPDX-License-Identifier: Apache-2.0` header to new source files; keep `shellcheck` quiet on the scripts.
5. Add a line under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md).
6. Open a pull request and fill in the template; CI must pass.

## License of contributions

By contributing, you agree that your contributions are licensed under the
[Apache License, Version 2.0](LICENSE), as stated in its section 5.
