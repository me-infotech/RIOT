Reset without Make (migration step G2A-2)
==========================================

`just reset <application> <board> [VAR=VALUE…]` resets the board as `make
reset` does: it runs the reset command of the programmer with the
environment Make gives it. Nothing is built or flashed (Make's rule has no
prerequisites). Group 2A, hardware target; base commit `c9ba998c71`.

```sh
just reset examples/basic/hello-world nrf52840dk                    # default programmer
just reset examples/basic/hello-world nrf52840dk PROGRAMMER=openocd
just reset examples/basic/hello-world nrf52840dk USE_PROGRAMMER_WRAPPER_SCRIPT=1
dist/tools/reset/reset.py -n -C examples/basic/hello-world BOARD=nrf52840dk     # commands only
dist/tools/reset/reset.py --print-env -C examples/basic/hello-world BOARD=nrf52840dk
```

Exit status, as Make: 0; 2 the reset program is missing (check_cmd text
kept: `Reset program … is required but not found in PATH.  Aborting.`) or
fails, or an error of the configuration (Make's `$(error)`: unknown
programmer → `FLASHFILE is not defined …`, missing features → `There are
unsatisfied feature requirements …`), printed without `make: ***`; 3 the
request is outside the data (see below).

What Make did (base c9ba998c71)
-------------------------------

| What | Make file:line |
|---|---|
| the rule: `reset:` + `$(call check_cmd,$(RESET),Reset program)` + `$(PROGRAMMER_RESET)` | `Makefile.include:718-720`, check_cmd `:571-575` |
| PROGRAMMER_RESET (wrapper or `$(RESET) $(RESET_FLAGS)`) | `makefiles/tools/programmer.inc.mk:5-11` (included at `Makefile.include:621`) |
| RESET, RESET_FLAGS of jlink, openocd, bmp | `makefiles/tools/{jlink,openocd,bmp}.debug.inc.mk`, generated from `*.debug.yaml` (step G2B-1) |
| OPENOCD_CMD_RESET_RUN exported only to `reset` | `openocd.debug.yaml` (G2B-1) |
| JLINK_TARGETS, OPENOCD_TARGETS name `reset` (JLINK_SERIAL, JLINK_DEVICE, OPENOCD_CONFIG, … exported) | `jlink.flash.yaml:15-19`, `openocd.flash.yaml:33-47` (G3-2) |
| default programmer: jlink if JLinkExe is found, else openocd | board data of nrf52840dk (G3-2) |
| unsupported programmer warning; FLASHFILE stop for every goal | `Makefile.include:336`, `:470-472` |
| missing features stop at parse time | `Makefile.include:835` (`$(error)` of features_check) |

Data and algorithm
------------------

Decisions of the user (2026-11-22, R1-R7) and where they are implemented:

| Decision | Implementation |
|---|---|
| R1 RESET/RESET_FLAGS from the `*.debug.yaml` of G2B-1, single source | unchanged `makefiles/tools/{jlink,openocd,bmp}.debug.yaml` (`RESET`, `RESET_FLAGS` set there only), read by the term evaluator |
| R2 PROGRAMMER_RESET as data with generated adapter | new `makefiles/tools/programmer.debug.yaml` (term data format, schema 4) → generated `programmer.debug.inc.mk` (`just generate-term-data`); `programmer.inc.mk` now only includes its two adapters (flash, then reset) |
| R3 shared modules, no duplication | `reset.py` is thin (four functions): evaluation `term.evaluate` (flash evaluator of `dist/tools/flash` plus the debugger data, environment, MAKEFLAGS/MFLAGS/MAKEFILES check), programmer check `debug.check_programmer`, warning `flash.supported_warning`, colours and export rule `term.colours`/`term.terminal_environment`, run `term.run` (each line with /bin/sh -c, stop at the first failure with exit 2, signals as Make). Changed in term.py: `evaluate` reads every data file of `programmer.inc.mk` (flash, then reset), where Make includes it (`dist/tools/term/term.py:295-300`) |
| R4 `just reset <app> <board>` with full resolution | `justfile` recipe `reset` (parameters of `just flash`); resolution with the resolver (G0-2) and the build data, so missing features stop with exit 2 |
| R5 messages and exit like Make, exit 3 outside the data | see exit status above and "outside the data" below |
| R6 USE_PROGRAMMER_WRAPPER_SCRIPT, PROGRAMMER_QUIET | in `programmer.debug.yaml` (the wrapper line starts with `@`, so Make and reset.py do not echo it); PROGRAMMER_QUIET/QUIET → `--verbose` from `programmer.flash.yaml` |
| R7 caller `dist/pythonlibs/testrunner/spawn.py` not switched | still `make reset` (`spawn.py:64`); `test_transition.CallersTest` |

Outside the data (exit 3, decision R5): a programmer without debugger data
(pyocd; Make would run `pyocd.sh reset`), `IOTLAB_NODE` (Make: IoT-LAB),
`EMULATE=1` (Make runs the programmer's reset anyway), a board without
terminal data (native64; Make runs `boards/common/native/dist/reset.sh`),
`MAKEFLAGS`, `MFLAGS` or `MAKEFILES` in the environment (decision g3-04).

Rule R3: what happens to Make's target
--------------------------------------

Make keeps the rule `reset` (`Makefile.include:718-720`, text unchanged)
for everything outside the data; its PROGRAMMER_RESET now comes from the
generated adapter, and live Make gives the golden output of the base for
every case (`test_transition.LiveMakeTest`).

Deviations from Make and limits
-------------------------------

* Messages: `warning:`/`error:` instead of Make's `<file>:<line>:`, no
  `make: ***` line (as term, debug; D7 of G2B-2).
* Exit 3 instead of Make's behaviour for pyocd, IOTLAB_NODE, EMULATE=1,
  native64, MAKEFLAGS/MFLAGS/MAKEFILES (R5, decision g3-04 points 3, 4).
* Environment of the reset program: parity for the 23 variables the reset
  actions of jlink.sh, openocd.sh, bmp.py and programmer.py read
  (`tests/reset_sample.py` RESET_READS) and the variables Make exports
  (vars.build.yaml, command line, environment, target exports); like
  term/debug (decision option B of G2B-3) MAKEFLAGS and MAKELEVEL, which
  Make adds for its recipes, are not passed on (no reset script reads them).
* A value from the environment is expanded with `${NAME}` only, not Make's
  `$(…)` (decision g3-04 point 2).
* No combined `make flash reset` or `make reset term`: two calls.
* The scripts run with stub tools here (JLinkExe, openocd, pipx); the board
  test is pending (`board_test` in `dist/tools/migration/steps.yaml`; bmp is
  not applicable without a Black Magic Probe).

Parity (2026-11-28, golden files from c9ba998c71, `tests/golden/`)
-------------------------------------------------------------------

Golden files (`tests/record_golden.py`, git archive of the base, GNU Make
4.3, `env -i PATH HOME LC_ALL=C USER TMPDIR GIT_ALLOW_PROTOCOL=file
BUILD_DIR G2A_*`): per case `make -n reset`, the reset environment (a
recorder in place of jlink.sh, openocd.sh, bmp.py, programmer.py; the tree is
restored and checked by SHA-256) and `make reset` with the real scripts and
stub tools (output with the wrapper's spinner and duration normalised, exit
status, each stub call with its arguments, the J-Link command file and the
variables of RESET_READS, ttys.py calls).

| nrf52840dk | hello-world | gnrc_networking | bindist |
|---|---|---|---|
| cases (jlink, openocd, bmp, default x2, wrapper x2, DEBUG_ADAPTER_ID x2; hello-world also verbose wrapper x2, OPENOCD_CMD_RESET_RUN, BMP_OPTIONS, MOST_RECENT_PORT, environment x3, run errors x5, `$(error)` x2, outside x6) | 30 | 9 | 9 |
| `make -n` lines identical | 22/22 | 9/9 | 9/9 |
| reset environment identical (reset-missing: no reset program runs) | 21/21 | 9/9 | 9/9 |
| run identical (output, exit status, stub calls) | 22/22 | 9/9 | 9/9 |
| configuration error: exit 2 with Make's texts | 2/2 | - | - |
| outside the data: exit 3 with a message | 6/6 | - | - |
| live Make with the adapters = golden (`-n` and run; `-n` status outside) | 28/28 | 9/9 | 9/9 |

MAKEFLAGS and MAKEFILES are not recorded (Make would merge them).

Rules and tests
---------------

```sh
python3 -m unittest discover -s dist/tools/reset/tests -v
dist/tools/migration/run_tests.py --step g2a-02-reset
```

| Rule | Test classes | How |
|---|---|---|
| R1 single source of RESET | `test_data.ResetSourceTest` | RESET/RESET_FLAGS only in the three debug data, adapters hold the base statements and are up to date, no Make file of the scope assigns them |
| R2 PROGRAMMER_RESET as data | `test_data.ProgrammerResetDataTest`, `BaseTextTest`, `EvaluationTest` | valid, exact adapter, owner includes it after the flash adapter, stale adapter found; same value as the base's lines (GNU Make, both branches); wrapper, verbose, `?=` |
| R3 shared modules | `test_algorithm.SharedModulesTest` | reset.py defines only recipe/plan/parse/main and calls term, debug, flash |
| R3 Make keeps the target | `test_transition.MakeKeepsResetTest`, `LiveMakeTest` | rule text of the base, live Make = golden |
| R4 call | `test_transition.JustTest`, `test_algorithm.ErrorTest` | `just --dry-run`, parameters as flash; missing features exit 2 |
| R5 messages, exit | `test_algorithm.RecipeTest`, `OutsideTest`, `ErrorTest`; `test_parity` | check_cmd text and colours, exit 3 cases (nothing run), exit 2 cases, warning before error |
| R5 environment | `test_algorithm.ExportTest`, `test_parity` P2 | OPENOCD_CMD_RESET_RUN only for reset, JLINK_TARGETS, golden reset environment |
| R6 wrapper | `test_data.EvaluationTest`, `test_algorithm.RecipeTest`, `test_parity` | wrapper line hidden, `-n` without `@`, verbose |
| R7 caller | `test_transition.CallersTest` | spawn.py keeps `make reset`; no caller runs `just reset` yet |
| default programmer | `test_algorithm.DefaultProgrammerTest` | JLinkExe on PATH or not |
| no Make | `test_no_make.*` | audit-hook trace (3 applications x 6 runs), `just reset` with a stub make, static check, recipe check, detector samples (`@make`, `$(MAKE)`, … / `just`, `cmake`, …) |
| register | `test_transition.RegisterTest` | group 2A, hardware, board test |
| parity | `test_parity.*` | table above, golden headers |

Also changed: `dist/tools/term/term.py` (programmer.inc.mk's data),
`dist/tools/term/tests/test_data.py` (the new data file in the list),
`makefiles/tools/programmer.inc.mk`, the justfile, the register.

Mutation probe
--------------

| Part | Rule | Deliberate defect | First failing module (fast to slow) |
|---|---|---|---|
| D1 | R1 | jlink.debug.yaml: RESET_FLAGS `reset-x` (adapter regenerated) | test_data: FAILED (failures=1) |
| D2 | R2 | programmer.debug.yaml: wrapper action `Flashing` | test_data: FAILED (failures=4) |
| D3 | R2 | programmer.inc.mk does not include the reset adapter | test_data: FAILED (failures=1) |
| G1 | R2 | programmer.debug.inc.mk edited by hand | test_data: FAILED (failures=2) |
| R6 | R6 | programmer.debug.yaml: wrapper condition never true | test_data: FAILED (failures=4) |
| A1 | R5 | check_cmd text `Flash program` | test_algorithm: FAILED (failures=3) |
| A2 | R3 | term evaluator reads only the flash data of programmer.inc.mk | test_data: FAILED (failures=2, errors=1) |
| A3 | R3, R5 | programmer check of debug.py not called | test_algorithm: FAILED (failures=1) |
| A4 | R5 | FLASHFILE error left out | test_algorithm: FAILED (failures=2) |
| A5 | R5 | unsupported-programmer warning left out | test_algorithm: FAILED (failures=1) |
| A6 | R1, R5 | target exports for the goal flash instead of reset | test_parity: FAILED (failures=36) |
| A7 | R5 | failing reset program: exit 1 | test_algorithm: FAILED (failures=1) |
| A8 | R5 | outside the data: exit 1 | test_algorithm: FAILED (failures=7) |
| A9 | R4 | resolution without Make's expected-errors stop (dist/tools/resolver/pipeline.py:321) | test_algorithm: FAILED (failures=1) |
| E1 | R5 | environment not passed to the evaluation | test_algorithm: FAILED (failures=3) |
| N1 | no make | reset.py starts make | test_no_make: FAILED (failures=22) |
| N2 | no make | reset.py opens Makefile.include | test_no_make: FAILED (failures=21) |
| J1 | R4, no make | just recipe `reset` calls `@make … reset` | test_no_make: FAILED (failures=4) |
| T2 | R3 | Makefile.include loses the reset rule | test_transition: FAILED (failures=81) |
| T4 | R7 | spawn.py switched to `just reset` | test_transition: FAILED (failures=1) |
| T5 | register | register: reset not hardware | test_transition: FAILED (failures=1) |

21/21 defects detected (2026-11-29; each file copied before the change,
restored from the copy and compared by SHA-256; data mutations regenerate
the adapters, which are restored from their copies too; HOME a temporary
directory, GIT_ALLOW_PROTOCOL=file). The modules run from fast to slow
(`test_data`, `test_algorithm`, `test_no_make`, `test_transition`,
`test_parity`) and stop at the first that fails; the count is that
module's. A first variant of A9 (the `features_check` hook of
Makefile.include made empty) was not detected: it is an equivalent mutant,
the pipeline runs features_check again before the stop
(`pipeline.py:311`), so the stop came anyway; A9 targets the stop itself.
