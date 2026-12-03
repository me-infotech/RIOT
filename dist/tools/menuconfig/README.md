menuconfig without Make (step G2A-3)
====================================

`just menuconfig <app> <board> [VAR=VALUE…]` does what `make menuconfig`
does in the application directory (`makefiles/kconfig.mk:135-137`, base
`1b0c1c1499`), from the configuration data, without Make:

1. it writes the inputs of Kconfig into Make's GENERATED_DIR
   `<BINDIR>/generated` (`Kconfig.dep`, `env.config`,
   `Kconfig.external_modules`, `Kconfig.external_pkgs`), each with
   `lazysponge.py` (only when its content changes), with the recipe lines of
   `kconfig.mk:150-197`;
2. it (re)generates `out.config` and `out.config.d` with `genconfig.py`
   exactly when Make would (`kconfig.mk:215-223`: out.config is missing or
   one of its prerequisites is newer), then repeats step 1 as Make does
   after remaking its included `out.config` (restart);
3. it opens menuconfig (`riot_menuconfig.py`, `KCONFIG_CONFIG=out.config`,
   `kconfig.mk:136`);
4. as Make's sub-make `$(MAKE) <autoconf.h>` (`kconfig.mk:137`) it evaluates
   the data again with the environment the parent exports, repeats steps 1
   and 2 and writes `autoconf.h` and `deps/` when out.config is newer
   (`kconfig.mk:232-239`).

`-n` behaves as `make -n menuconfig`: steps 1 and 2 still run (Make remakes
its included out.config under `-n` too), menuconfig and the header are only
printed. Nothing is built or downloaded. The programs are the ones Make runs
(`lazysponge.py`, `genconfig.py`, `riot_menuconfig.py`), with Make's
command lines and environment.

Files
-----

| File | Purpose |
|---|---|
| `menuconfig.py` | the tool (kconfig.mk's variables and recipes, Make's remake rule, the sub-make) |
| `kconfig_files.py` | the Kconfig files of a configuration from Kconfiglib's API (`kconfig_filenames`) |
| `makefiles/kconfig.build.yaml` | data (schema 5): the fixed values of kconfig.mk (KCONFIG, GENERATED_DIR and its files, the exports, the header text KCONFIG_AUTOHEADER_HEADER as `lines`; section `flags`: `CFLAGS += -imacros …`); Make includes the generated `kconfig.build.mk` once per section |
| `makefiles/tools/kconfiglib.build.yaml` | data: MENUCONFIG, BASE_MENUCONFIG, GENCONFIG; Make includes the generated `kconfiglib.build.mk` |
| `tests/sample.py` | applications, sessions and steps, the pseudo-terminal runner, the golden format |
| `tests/record_golden.py` | records the golden files from GNU Make on the base commit |
| `tests/golden/<app>__nrf52840dk.txt` | Make's output, exit status, generated files and environment |

Kconfiglib (`dist/tools/kconfiglib/kconfiglib.py`, `menuconfig.py`) is not
in git (`dist/tools/kconfiglib/.gitignore`); Make downloads it
(`makefiles/tools/kconfiglib.inc.mk:9-15`). Without it the tool exits 3
(decision M2). In CI it comes from a clone pinned to commit
`110688d78edba9fa7eb09cbe001c62fbbee86abf` of
`https://github.com/RIOT-OS/Kconfiglib` (the pin of
`dist/tools/kconfiglib/Makefile:2-3`), with the SHA-256 of both files, as
`requires: git:` of the register (M8, `run_tests.py --fetch`). Locally the
tests that need it skip with a reason when it is missing; it is never
downloaded by them.

Rules and tests
---------------

Run: `python3 -m unittest discover -s dist/tools/menuconfig/tests -v` or
`dist/tools/migration/run_tests.py --step g2a-03-menuconfig`.

| Rule | What | Tests |
|---|---|---|
| R1 same command | `just menuconfig <app> <board> [VAR=VALUE…]`, the parameters of `just flash`, public | `test_transition.JustTest` (T1) |
| R2 no make | no make process, no Make file opened, out.config.d never read (Make syntax), no make in the recipe | `test_no_make` (N1 audit hook in the tool and every Python child, N2 stub make on PATH under `just`, N3 static, N4 recipe, N5 detector samples) |
| R3 Make keeps the target | the rule and recipes of kconfig.mk as in the base, the values through the generated adapters, Makefile.include unchanged; live Make gives the golden output of the base | `test_transition.MakeKeepsMenuconfigTest`, `LiveMakeTest` (T2, T3) |
| R4 callers | not switched (guides still say `make menuconfig`) | `test_transition.CallersTest` (T4) |
| R5 / M7 exit status | 0; 2 a Kconfig program fails (configuration error, no terminal, failing MENUCONFIG), Make's `$(error)`; 3 outside the data; `error:` without `make: ***` | `test_parity` (P5), `test_scope`, `test_algorithm.CommandLineTest`, `RunTest` |
| P files | the generated files byte for byte as Make's, three applications | `test_parity` (P1) |
| P timestamps | unchanged files keep their time (lazysponge, genconfig.py); out.config remade exactly when Make remakes it; an edit in menuconfig is kept until an input changes | `test_parity` (P2), `test_algorithm.RecipeBytesTest`, `OutdatedTest` |
| P output | before and after the menu as Make's, also QUIET=0 (recipe lines, `--debug`, `--verbose`, restart, sub-make) | `test_parity` (P3), `test_algorithm.RecipeTextTest` |
| P -n | the inputs and out.config written, menu and header printed only | `test_parity` (P4), `test_algorithm.RunTest` |
| M2 Kconfiglib missing | exit 3 | `test_scope` (X1, X2) |
| M3 output directory | `<BINDIR>/generated` as Make | `test_algorithm.KconfigMkTest`, `test_parity` |
| M4 file list | Kconfiglib's API, not out.config.d; genconfig.py still writes out.config.d for Make | `test_algorithm.OutdatedTest`, `KconfigFilesTest`, `test_no_make` (N1: out.config.d written, not read) |
| M5 inputs | RIOT_CONFIG_*, QUIET, KCONFIG_IGNORE_CONFIG_ERRORS supported; the others exit 3 | `test_scope`, `test_parity` (sessions riot-config-cmdline, quiet-0, ignore-errors), `test_algorithm.RecipeTextTest` |
| M6 environment | Make's export set (flash.py's rule) for genconfig.py and riot_menuconfig.py, parent and sub-make | `test_environment` (V1-V4, recorder) |
| M8 CI | pinned clone in the register, fetched before the tests | `test_transition.RegisterTest` (T5), `dist/tools/migration/tests/test_steps.py` |
| register | step g2a-03-menuconfig, group 2A, no hardware | `test_transition.RegisterTest` (T5) |
| shared modules | term.py's evaluation and run_line, flash.py's warning, the export rule; the kconfig.mk hook of the resolver pipeline before the features check | `test_algorithm.SharedModulesTest` (A9) |
| schema 5 `lines` | validator (positive and negative samples, schema 5 needed), generator (`define … endef`, body not indented, `export`), evaluator = GNU Make byte for byte (with `when`, in a section) | `dist/tools/config_data/build_tests/test_schema5.py` |
| A1 data | the values come from the two data files (a changed data file changes them), no value in menuconfig.py, both registered as `part` build data; Make reads the same values through the adapters (`generate --check`, owner includes each section once, no second source, Make's values = golden of the base) | `test_algorithm.DataSourceTest`, `test_transition.MakeKeepsMenuconfigTest`, `dist/tools/config_data/build_tests` (`test_adapters`, `test_make_parity` with `golden/g2a-03/`, recorded from `1b0c1c1499`) |
| M3 limit | the build without Make does not read out.config; where `make all` would build with Kconfig (out.config present, SHOULD_RUN_KCONFIG, an application *.config or Kconfig) `just build` exits 3 before CMake | `test_transition.BuildDoesNotReadOutConfigTest` (T6), `cmake_gen/tests/test_kconfig_scope` |

The tests need a pseudo terminal (`pty`, TERM=xterm) for the menu; the keys
are typed once the menu is on screen (`Q`; `/THREAD_NAMES<Enter><Space>Qy`
to toggle and save).

What replaces what (base `1b0c1c1499`)
--------------------------------------

| Algorithm | Make file:line |
|---|---|
| `quiet_variables` (Q, QQ, QUIETER) | `Makefile.include:268-275`, `:375-379` |
| `kconfig_mk`: reads the data (base `kconfig.mk:2`, `:11-56` with the header `define` `:20-24`, `:125`, `kconfiglib.inc.mk:2-4`; in this tree the includes `kconfig.mk:5-6`, `:81-82`, `kconfiglib.inc.mk:4`), keeps as algorithm `SHOULD_RUN_KCONFIG := 1` (`:53-55`, base `:97-99`); `merge_sources` (`:22-28`, base `:66-72`) | `makefiles/kconfig.mk`, `makefiles/tools/kconfiglib.inc.mk` |
| the hook at the include of kconfig.mk | `Makefile.include:291` (`dist/tools/resolver/pipeline.py`, before the features check) |
| `check_scope` | `kconfig.mk:66-72`, `:94-95`, `:119`, `:164-197`; `kconfiglib.inc.mk:9-15` |
| `recipes` | `kconfig.mk:75-76`, `:150-162`, `:170-197`, `:215-223`, `:232-239`, `:135-137` |
| `make_pass` | the remaking of the included out.config (`kconfig.mk:119`) and Make's restart |
| `run`, `sub_make` | `kconfig.mk:135-137` (`$(MAKE) $(KCONFIG_GENERATED_AUTOCONF_HEADER_C)`) |
| FLASHFILE error | `Makefile.include:470-472` (every goal) |

Decisions
---------

| Point | Decision | Who |
|---|---|---|
| M1 | menuconfig stays in group 2A | user, 2026-11-22 |
| M2 | Kconfiglib missing: exit 3, as bootterm; never downloaded | user, 2026-11-22 |
| M3 | output into `<BINDIR>/generated` as Make; a check in `just build` is a separate step | user, 2026-11-22 |
| M3 check | `just build` exits 3 where `make all` would build with Kconfig (step g3-08) | user, 2026-12-03 |
| M4 | out.config's Kconfig files from Kconfiglib's API, lazysponge semantics, genconfig.py keeps writing out.config.d | user, 2026-11-22 |
| M5 | RIOT_CONFIG_*, QUIET, KCONFIG_IGNORE_CONFIG_ERRORS; app config files, external Kconfig, KCONFIG_{CPU,BOARD,ADD}_CONFIG exit 3 | user, 2026-11-22 |
| M6 | Make's full export set, as flash.py computes it, tested with a recorder | user, 2026-11-22 |
| M7 | exit 2 as Make without `make:` lines, exit 3 outside the data, MAKEFLAGS/MFLAGS/MAKEFILES exit 3 | user, 2026-11-22 |
| M8 | Kconfiglib in CI from a pinned clone in the register | user, 2026-11-22 |
| A1 | the fixed values of kconfig.mk (and of kconfiglib.inc.mk) are build data with generated adapters that Make includes where the values were; menuconfig.py reads the data; recipes and algorithm stay code | user, 2026-11-29 |
| A2 | more than one RIOT_CONFIG_* variable: exit 3 (Make writes them in the order of its variable table) | user, 2026-11-29 |
| A3 | the echoed command line of the sub-make (`make <…>/autoconf.h`, base kconfig.mk:137) and `make[1]: '…' is up to date.` are not printed | user, 2026-11-29 (confirmed) |
| A4 | exit 3 also for CONFIG_* in the environment, SHOULD_RUN_KCONFIG on the command line, MERGE_SOURCES given, kconfiglib.py missing | user, 2026-11-29 (confirmed) |
| A5 | Q, QQ, QUIETER of Makefile.include set by menuconfig.py (they are not data) | user, 2026-11-29 (confirmed) |
| A6 | `--print-env` and `-n` as for reset | user, 2026-11-29 (confirmed) |
| A7 | DATA_GAP (36 exported variables not in the data) accepted as a limit, asserted as an exact list | user, 2026-11-29 |
| A8 | the callers (guides) are switched in the R4 step | user, 2026-11-29 (deferred) |
| A9 | the header text KCONFIG_AUTOHEADER_HEADER is data with a new construct, schema 5 `lines` (Make: `define … endef`); kconfiglib.build.yaml confirmed | user, 2026-11-29 |
| A10 | stay code with file:line: MERGE_SOURCES (the blanks of Make's recursive `+=` of empty parts, which the recipe line shows, are not kept by the data's values), SHOULD_RUN_KCONFIG (a condition on the goal) | user, 2026-11-29 |

Deviations from Make
--------------------

* Messages: `error: …` instead of Make's `make: *** …`; the sub-make's
  command line and its `make[1]:` lines are not printed (A3).
* Exit 3 instead of Make's behaviour: Kconfiglib missing (Make downloads
  it; also when only kconfiglib.py is missing, where Make fails with exit 2),
  `*.config` or `Kconfig` in the application, external modules/packages with
  a Kconfig file, KCONFIG_CPU_CONFIG/KCONFIG_BOARD_CONFIG/KCONFIG_ADD_CONFIG,
  more than one RIOT_CONFIG_* variable (A2), CONFIG_* in the environment,
  SHOULD_RUN_KCONFIG on the command line, MERGE_SOURCES given (A4), and what
  is outside reset's data (MAKEFLAGS, MFLAGS, MAKEFILES, pyocd, EMULATE=1,
  IOTLAB_NODE, native64).
* Environment of the Kconfig programs (`tests/test_environment.py`): Make's
  own MAKEFLAGS, MFLAGS, MAKELEVEL, MAKE_TERMOUT, MAKE_TERMERR are not passed
  (as term, debug, reset); 36 variables Make exports are not held by the data
  (DATA_GAP: e.g. PYTHONPATH, RIOTKCONFIG, DOCKER_*; no Kconfig file and no
  Kconfig program reads them); FEATURES_REQUIRED and INCLUDES differ in
  blanks only. Every other variable has Make's value, also in the sub-make
  (duplicated flags as Make).
* The Kconfig files of out.config come from parsing the current Kconfig
  tree (M4), Make takes those of the last genconfig.py run (out.config.d):
  a Kconfig file that was in the last list and is gone now makes Make
  regenerate out.config, the tool only if the tree no longer parses (then
  out.config is regenerated and genconfig.py reports the error).
* A value from the environment is expanded with `${NAME}` only (shared,
  decision g3-04 point 2).

Limits
------

* Scope: nrf52840dk and the three applications; everything else stays with
  `make menuconfig` (R3).
* Make with the adapters gives the golden output of the base for every
  session of the three applications (checked live, 2026-11-29); the golden
  files were not recorded again.
* out.config is read by `make all` (kconfig.mk:119), not by `just build`;
  `just build` exits 3 when it exists (step g3-08, decision M3).
* The symbols of out.config are Make variables in Make (kconfig.mk:119);
  the data evaluation does not read them. In the scope only CFLAGS could
  differ (makefiles/usb-codes.inc.mk with USB_VID/USB_PID set).
* The menu itself (curses screen) is not compared, only the text before and
  after it and the files; a terminal is needed (without one menuconfig
  fails with exit 2, as with Make).
* bindist: Make's sub-make sees USEMODULE with BIN_USEMODULE twice, so
  Kconfig.dep changes in every run and out.config is regenerated, losing an
  edit made in menuconfig (golden session main); the tool does the same.

Parity (golden files from `1b0c1c1499`, GNU Make 4.3, 2026-11-29)
------------------------------------------------------------------

Per application the sessions of `tests/sample.py` (main: fresh, again,
edit, edit kept, RIOT_CONFIG_THREAD_NAMES=n, removed; dry-run; for
hello-world also QUIET=0, `-n` with QUIET=0, RIOT_CONFIG on the command
line with an edit, a configuration error with and without an existing
out.config, KCONFIG_IGNORE_CONFIG_ERRORS=1, no terminal, a failing
MENUCONFIG) and the environment sessions: all equal (files byte for byte,
timestamps, output without Make's own lines, exit status).

Recording the golden files:

```sh
git archive 1b0c1c1499 | tar -x -C <dir>
cp dist/tools/kconfiglib/kconfiglib.py dist/tools/kconfiglib/menuconfig.py <dir>/dist/tools/kconfiglib/
python3 dist/tools/menuconfig/tests/record_golden.py --root <dir> --commit 1b0c1c1499
```

Mutation probe
--------------

Each rule broken once (file copied, changed, the tests run with HOME and
TMPDIR in a temporary directory, the file restored and checked by
SHA-256; `git status` unchanged afterwards). Full probe on the final state
of the step (all mutations of this table, one run, 2026-11-29): 36 of 36
detected (1-24, D1-D7, L1-L5).

| # | Mutation | Failing tests |
|---|---|---|
| 1 | Kconfig.dep without upper case | `RecipeBytesTest.test_dependencies` |
| 2 | lazysponge replaced by `cat >` (always written) | `RecipeBytesTest.test_lazysponge_keeps_timestamp` |
| 3 | out.config prerequisites ignored | `OutdatedTest`, `ParityTest` (3 applications) |
| 4 | Kconfiglib's file list not used (M4) | `OutdatedTest` (2) |
| 5 | no restart after remaking out.config | `MakePassTest.test_restart_after_remaking_out_config` |
| 6 | kconfig.mk exports missing (M6) | `InProcessTest`, `LiveTest` |
| 7 | sub-make not evaluated with the parent's exports | `InProcessTest` |
| 8 | Kconfiglib check removed (M2) | `ScopeTest.test_kconfiglib_missing`, `CommandTest.test_outside` |
| 9 | two RIOT_CONFIG_* accepted | `ScopeTest.test_riot_config_variables`, `CommandTest.test_outside` |
| 10 | exit 1 instead of 2 for a failed recipe | `MakePassTest.test_failure` |
| 11 | sub-make command line `make <autoconf.h>` printed (M7) | `ParityTest` (3) |
| 12 | `-n` runs the header recipe | `RunTest.test_dry_run` |
| 13 | QUIET=0 without `--debug` | `RecipeTextTest.test_verbose` |
| 14 | KCONFIG_IGNORE_CONFIG_ERRORS ignored | `RecipeTextTest.test_ignore_errors_only_for_the_word_1` |
| 15 | RIOT_CONFIG_* not written to env.config | `RecipeBytesTest.test_env_config` |
| 16 | pipeline hook of kconfig.mk not called | `InProcessTest`, `LiveTest`, `KconfigFilesTest`, `SharedModulesTest` |
| 17 | a `make --version` call | `TraceTest`, `ChainTest`, `StaticTest` |
| 18 | out.config.d read by kconfig_files.py | `TraceTest` (first form of the mutation read a path below the not yet existing deps/ and was not detected; strengthened mutation detected) |
| 19 | Make's kconfig.mk changed (R3; on the final state a line of the kept part, `MERGE_SOURCES += …env.config`, since its first line moved into the data) | `MakeKeepsMenuconfigTest.test_rule_and_recipes_unchanged` |
| 20 | just recipe calls make | `RecipeTest`, `ChainTest`, `JustTest.test_recipe` |
| 21 | Kconfiglib pin changed in the register (M8) | `RegisterTest.test_step` |
| 22 | CI fetch flag dropped (M8) | `test_steps.SelectionTest.test_matrix_fetch_for_pinned_sources` |
| 23 | CONFIG_* in the environment accepted | `ScopeTest.test_config_in_the_environment`, `CommandTest.test_outside` |
| 24 | menuconfig line without KCONFIG_CONFIG | `RecipeTextTest.test_quiet`, `LiveTest` |
| D1 | a value set in menuconfig.py besides the data | `DataSourceTest` (2) |
| D2 | the data not read (section values) | `KconfigMkTest`, `RecipeTextTest`, `RunTest`, … (25) |
| D3 | data changed, adapter not regenerated | `test_adapters.OneSourceTest.test_up_to_date` |
| D4 | adapter edited by hand | `test_adapters.OneSourceTest.test_up_to_date` |
| D5 | kconfig.mk keeps a moved value (second source) | `test_adapters.OneSourceTest.test_split_make_file_holds_no_line_of_its_generated_part` |
| D6 | kconfiglib.inc.mk no longer includes its adapter | `test_make_parity.LiveMakeTest`, `test_adapters` (sections), `MakeKeepsMenuconfigTest`, `LiveMakeTest` |
| D7 | a recipe of kconfig.mk changed (R3) | `MakeKeepsMenuconfigTest.test_rule_and_recipes_unchanged`, `LiveMakeTest` |
| L1 | `define` body indented by the generator | `test_schema5` (generator, Make = evaluator) |
| L2 | evaluator drops the final newline of `lines` | `test_schema5`, `InProcessTest`, `LiveTest` |
| L3 | validator accepts `lines` with flavor simple | `test_schema5.ValidatorTest.test_invalid` |
| L4 | `define` without `export` | `test_schema5.GeneratorTest`, `test_adapters.OneSourceTest.test_up_to_date` |
| L5 | header text changed in the data | `KconfigMkTest` (2), `test_adapters.OneSourceTest.test_up_to_date` |
