Migration tests
===============

Every step of the migration away from GNU Make comes with unit tests. This
directory keeps them organised:

| File | Purpose |
|---|---|
| `steps.yaml` | Register: step → group → migrated targets → test directories → CI requirements |
| `run_tests.py` | Runs the tests of all steps, or of one step, group or target |
| `nomake.py` | The make call detector of the tests (`MAKE_CALL`, `make_calls()`; Make's own message texts that name a make command are left out); tests in `tests/test_nomake.py` |
| `tests/test_steps.py` | Checks the register and the CI organisation |
| `../../../.github/workflows/migration-tests.yml` | CI: one job per step, generated from `steps.yaml` |

Usage
-----

```sh
dist/tools/migration/run_tests.py --list                 # steps and their targets
dist/tools/migration/run_tests.py                        # all steps
dist/tools/migration/run_tests.py --step p3-task-layer-group1
dist/tools/migration/run_tests.py --group 1
dist/tools/migration/run_tests.py --target print-versions
```

In CI, the job `register` checks the register and builds the matrix. Then
one job per step runs, named `<step id> (group <n>)`, so a failure shows
which step and which targets are affected.

Adding a migration step
-----------------------

1. Migrate the target(s) and write unit tests next to the code they test
   (`<tool>/tests/test_*.py`), following the pattern of the group.
2. Document the step in a README (targets, rules, rule → test matrix).
3. Add the step to `steps.yaml`: `id` (`<roadmap phase>-<topic>` or, like
   the branch, `g<group>-<NN>-<topic>`), `group`, `targets` (`name`, `now`,
   `hardware`; `board_test` for hardware targets), `tests`, `requires`,
   `docs`. A step of the foundation (group `G0`: configuration as data,
   resolver) migrates no Make target: `targets: []`, and `provides` lists
   the commands it adds (same keys as a target).
4. Run `dist/tools/migration/run_tests.py --step <id>` and
   `python3 -m unittest discover -s dist/tools/migration/tests`.

Do not add test directories to any workflow. The register tests fail if a
workflow other than `migration-tests.yml` runs migration tests, or if that
workflow lists test directories itself.

Rules enforced by `tests/test_steps.py`
---------------------------------------

| Rule | Fails when |
|---|---|
| O1 consistent register | unknown or missing key, unknown group, duplicate step id or target, missing test directory or test module, hardware target without `board_test`; a `G0` step with targets or without `provides`, `provides` outside `G0` |
| O2 no migrated target without tests | a public `just` recipe is not registered (as a target or under `provides`), or a registered `just` command does not exist |
| O3 one place for CI | another workflow runs a registered test directory, or `migration-tests.yml` lists test directories instead of using the register |

Refusal tests without side effects
----------------------------------

A test that expects a refusal (exit 3, exit 4, nothing removed) must not
act on the host even when the guard under test is removed, as in a
mutation probe. Before step tests-04 some tests relied on a temporary
`HOME` set by hand for the probe; now the tests themselves keep every
effect inside temporary directories:

| Suite | Was at risk | Now |
|---|---|---|
| clean `test_algorithm.py` (S2) | without S2, `-B /`, `-B $HOME`, `-B RIOTBASE`, `BINDIRBASE=/` were real `rm -rf` | values outside the temporary tree are refused with `-n` |
| clean `test_environment.py` (V3) | without the MAKEFLAGS check, `distclean` removed `build/pkg` of the checkout | `BUILD_DIR`, `PKGDIRBASE` and `HOME` in the temporary directory |
| debug `test_algorithm.py` (A2, A3) | without DEBUGDEPS or the programmer check, the host's OpenOCD/J-Link server and gdb could start | exit-3 cases with `-n`; every run with the PATH of `hostenv.py`, a temporary `BINDIRBASE` (no ELF) and `GIT_ALLOW_PROTOCOL=file` |
| cmake_gen `test_scope_exit.py`, `test_kconfig_scope.py` | without the scope check, `<app>/bin/cmake-<board>` and `<app>/bindist` appeared in the tree | the applications run as temporary copies (`RIOTBASE` the real tree), PATH of `hostenv.py`; the tests check that the real application directory is unchanged |
| bindist (mutation A3a) | a recipe run in the working directory wrote `bindist/` and `env.txt` into RIOTBASE | every run of `sample.run` and the in-process recipe test have an empty temporary working directory; `just bindist` of `test_no_make.py` still runs in the justfile's directory (as just does), so A3a is probed only in a temporary clone |
| flash, reset, debug, term | stubs in front of the real PATH: a host J-Link or terminal could be reached | `hostenv.py` (step tests-02): the system PATH without board tools |

Hardware targets
----------------

CI runs only unit tests; the command line of `flash`, `term` or `debug` is
checked with stub tools. Whether the board really works afterwards is a
board test, described per target in `board_test` and run manually on the
nRF52840 board.
