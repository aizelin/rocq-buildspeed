# Security policy

## Supported versions

| Version | Supported |
|---------|-----------|
| 0.1.x   | yes       |

## Reporting a vulnerability

Please do not open a public issue. Report it privately through GitHub's
[private vulnerability reporting](https://github.com/aizelin/rocq-buildspeed/security/advisories/new) ("Report a vulnerability" in the
Security tab). You should get a first answer within a week. Once a fix is released, the advisory is
published with credit to the reporter, unless you prefer otherwise.

## Scope

`rocq-buildspeed report` only reads `.v`, `.time` and dependency files and prints a report; it runs nothing. `scripts/rocqchk-par.sh` runs the checker you name (`rocqchk` by default) and `scripts/smt-scaling.sh` runs the command you give it, several times at once; both write logs under the directory you choose. Run them only on libraries and commands you trust, as you would the build itself.

A wrong result (a library reported as checked when it was not, or an exit status that hides a failure) is a correctness bug: please report it as an
ordinary issue, with the smallest input that shows it.
