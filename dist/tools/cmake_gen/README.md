Build without Make: CMake + Ninja from data (migration step G3-1)
===================================================================

`just build <application> <board>` builds an application - what GNU Make's
target `all` does (ELF, binary, size) - with CMake and Ninja, from **data
only**: no make process, no Make file opened, no Make syntax parsed. Inputs
are the YAML data of the repository and the resolver of step G0-2
(`dist/tools/resolver`). Tool decision D24/D28: CMake with the Ninja
generator. Make keeps working unchanged for everything else.

```sh
just build examples/basic/hello-world nrf52840dk            # build dir: <app>/bin/cmake-nrf52840dk
just build examples/networking/gnrc/networking nrf52840dk WERROR=0 BUILD_DIR=/tmp/riot-build
dist/tools/cmake_gen/cmake_gen.py build -C <app> BOARD=<board> [-B <dir>] [-j 2] [VAR=VALUE…]
```

Scope: `examples/basic/hello-world`, `examples/networking/gnrc/networking`,
`examples/advanced/bindist` on **nrf52840dk** (decision D22). Anything else
stops with exit status 3 and names the file that is not converted (e.g.
`BOARD=native64`: `boards/native64/Makefile.include` has no build data).

How it works
------------

```
riot-app.yaml ─┐  resolver (G0-2): modules, packages, features, CPU
deps.yaml …   ─┤
build.yaml,   ─┼─ plan.py ── plan.json ── emit.py ── riot-build.cmake ── cmake -G Ninja ── ninja
*.build.yaml  ─┤   (build algorithm)        compile_commands.json         (configure)
module.yaml   ─┤   toolchain.py (probes)
pkg.yaml      ─┘   pkg_prepare.py (packages: git, at configure time)
```

1. `cmake_gen.py generate` writes `<dir>/project/CMakeLists.txt`: a project
   without language (`LANGUAGES NONE`) that, at configure time, runs
   `cmake_gen.py plan` and includes the `riot-build.cmake` it writes. The
   data files are `CMAKE_CONFIGURE_DEPENDS`: a change of the data re-runs the
   generator on the next `ninja`.
2. `plan` resolves the application (G0-2), evaluates the build data, runs
   the toolchain probes, prepares the packages (like CMake's FetchContent, at
   configure time) and computes every command of `make all`.
3. `riot-build.cmake` has one `add_custom_command` per object (output,
   source, `DEPFILE` written by gcc's `-MD`, working directory = module
   directory as for `make -C`), the header steps, link, objcopy and size.
   The build directory is out of tree (`BINDIR` = CMake's binary directory).

Why custom commands and not CMake's C language support: RIOT's compile and
link lines are data (flags from the board, CPU, modules); CMake's language
model would rewrite them (full compiler path, its own object names and
dependency flags, de-duplication of options, working directory) and needs a
working compiler at configure time. With custom commands the commands are
RIOT's, word by word, so they can be compared with Make, and configuring
works without the toolchain. CMake still provides the build graph,
regeneration, out-of-tree builds, header dependencies (depfiles) and Ninja.
`compile_commands.json` is written by the generator.

Data model
----------

Everything the new build reads is YAML in the format of steps G0-1/G0-2
(`dist/tools/config_data/README.md`), **schema 3**. Schema 3 adds
(validator, generator, translator, normal form, evaluator; every schema 1/2
file stays valid):

| Construct | Meaning | Make (generated) |
|---|---|---|
| `{files: {match: [G…], except?: [P…]}}` | names that exist (relative to the module directory, each pattern sorted) | `$(filter-out P,$(wildcard G))` |
| `{subdirs: {select: SEL, file: F}}` | `word/` for each selected word with `word/F` | `$(dir $(wildcard $(addsuffix /F,SEL)))` |
| select `pattern: {from, to}` | pattern substitution | `$(patsubst from,to,…)` |
| select `macro: true` | `uppercase_and_underscore` | `$(call uppercase_and_underscore,…)` |
| select `unique: true` | duplicates removed, first kept (Makefile.include `uniq`) | build data only |
| `{arith: {expr, format?: dec\|hex}}` | `$((…))` of integers, `+ - * ()`, `NK` | build data only |
| condition `at_least: {var, version}` | `version_is_greater_or_equal` | `ifeq (1,$(call version_is_greater_or_equal,…))` |
| condition `nonempty: [VAR…]` | one of them is not blank | `ifneq (,$(A)$(B))` |

The files of the step (all new files are listed by `git status`):

| Kind | Files | Make file | Choice |
|---|---|---|---|
| module data | `module.yaml` in 87 module directories, `makefiles/periph.module.yaml`, `pkg/mpaland-printf/mpaland-printf.module.yaml`, `drivers/periph_common/module.yaml`; `makefiles/application.inc.yaml`, `makefiles/auto_init.inc.yaml` | **generated** from the YAML (`just generate-config-data`) | the Make file only describes the module build: one source, Make reads the adapter |
| build data | `build.yaml` next to 22 `Makefile.include`, `makefiles/*.build.yaml` (cflags, vars, git_version, bindist, default-radio-settings, pseudomodules, arch/cortexm, toolchain/gnu, libc/newlib), `pkg/pkg.build.yaml` | **generated** since step G0-3: the whole Make file, or its build part as `<data>.mk` that the Make file includes (scope.yaml `build`) | these Make files also hold what is not migrated yet (flashing, terminal, debugger, Docker, Kconfig); that part stays Make. The `$(shell)` probes are `makefiles/build_providers.inc.mk` for Make. The Doxygen documentation of `makefiles/pseudomodules.inc.mk` is kept in the data (`dist/tools/config_data/README.md`, step G0-3) |
| package data | `pkg/cmsis/pkg.yaml`, `pkg/mpaland-printf/pkg.yaml`, `cpu/nrf5x_common/nrfx.pkg.yaml` | **generated** part since step G0-3 (`pkg.mk`, `nrfx.pkg.mk`) | package Makefiles are recipes of `pkg/pkg.mk` (clone, patch); their values (URL, version, sparse paths, patches, build) are data |

Until step G0-3 the board, CPU and package Make files stayed unchanged next
to their data, a second source kept in agreement by the parity tests
(P1-P4); since G0-3 they are generated from the data: Make's commands are recorded in golden files and compared
with the commands computed from the data.

Names: `Makefile.include` → `build.yaml`, `<x>.inc.mk`/`<x>.mk` →
`<x>.build.yaml`, module `Makefile` → `module.yaml`, `<x>.mk` (module rules)
→ `<x>.module.yaml`, package `Makefile` → `pkg.yaml`, `Makefile.<x>` →
`<x>.pkg.yaml`. Build and package data are not found by their name like the G0-1 data;
scope.yaml `build` names the Make file of each (step G0-3).

Hand-written module data (scope.yaml `restructured`): the original
`drivers/periph_common/Makefile` and `makefiles/auto_init.inc.mk` built
their source lists with `$(subst)`/`$(addprefix)`/`$(addsuffix)`; the YAML
says the same with `pattern`. Their generated Make files give Make the same
commands (P4).

Algorithm, not data (`plan.py`, each function names the Make lines it
replaces): directories (`Makefile.include:67-77`, set in the resolver's
prelude before the dependency resolution), the order of the build
data (`build.yaml` follows `Makefile.include:209-1047`), Makefile.base
(sources, SUBMODULES, automatic sources, objects, compile command, DIRS
recursion), the exported variables of sub-makes (list in
`makefiles/vars.build.yaml`), modules.inc.mk (MODULE_* defines, real
modules), `version_tuple`, the package step (`pkg_prepare.py`, recipes of
`pkg/pkg.mk` and `Makefile.nrfx`), link (`find … | sort` = objects of the
linked modules sorted in byte order), binary, size, module check. Toolchain
probes (`toolchain.py`): the `$(shell …)` questions of the Make files
(compiler version, `-std=c11`, link tests, newlib nano, objcopy, git
describe) run the same commands and are read by the data as `PROBE_*`
variables; without the toolchain they give Make's answers.

Rule R3: what happens to Make's `all`
--------------------------------------

Rule R3 removes a migrated target from Make. `all` cannot be removed: every
application and board outside the scope still builds with it, and Make's
`flash`, `term`, … depend on it. Transitional rule:

* Make keeps `all` unchanged (`Makefile.include`: `all: link`) for all
  applications; its module Makefiles in scope are generated from the data,
  so both builds read the same module description.
* For the scope applications on nrf52840dk the documented entry point is
  `just build <app> <board>` (registered as target `all` of step
  `g3-01-all`); tests check that they build without Make (N1-N5) and with
  Make's commands (P1-P4).
* `all` leaves Make when the data covers every application and board (or the
  remaining ones are dropped); until then a request outside the data stops
  the build without Make with exit status 3 instead of falling back to Make.
* The scope is checked before anything is created (step g3-05):
  `cmake_gen.py build` runs `plan.check_scope` (the plan up to the package
  step: evaluation, package specs, modules of the application and of RIOT,
  ARCHIVES and build files) before the build directory, BUILD_DIR, a
  package download or CMake. Outside the data it prints the plan's message
  and ends with exit 3; `just flash` and `just bindist` build first and pass
  this exit status 3 on. Without the check the plan stopped only inside
  CMake's configure step, which ended with exit 1 and left
  `<app>/bin/cmake-<board>` behind. The modules of a package's sources
  (known only after the package step) are still checked in the plan.

Parity (2026-11-21, base commit 984ebddbbe, golden files `tests/golden/`)
--------------------------------------------------------------------------

Golden files: `make -n -k` of the base commit (git archive, unchanged), once
with an empty BUILD_DIR (package clone commands), once with prepared
packages and riotbuild.h (all build commands), and the headers Make
generates; header with command, commit, date, versions; last line `## end`
(`tests/record_golden.py`). arm-none-eabi-gcc is not installed on the
recording host, so the probes fail in Make and in the build without Make
alike (no `-std=c11`, no `-fdebug-prefix-map`, no `-z noexecstack`, host
`objcopy`).

Normalisation: paths → `@RIOTBASE@`, `@BUILD_DIR@`, `@BINDIR@`; RIOT_VERSION
masked (from `git describe`, names the checkout); commands compared as
argument vectors (Make's `\` continuations and blanks of empty variables);
the link's `$(find <module dirs> -name "*.o" | sort)` replaced by the
objects of Make's compile commands in those directories, sorted in the C
locale (the goldens are recorded with `LC_ALL=C`; other locales: step g3-06
below).

| nrf52840dk | hello-world | gnrc_networking | bindist |
|---|---|---|---|
| objects (Make = plan = Ninja) | 44 | 153 | 45 |
| compile command per object identical | 44/44 | 153/153 | 45/45 |
| link, objcopy, size identical | yes | yes | yes |
| riotbuild.h / preprocessor_successor.h commands identical | yes | yes | yes |
| riotbuild.h content (Ninja-built vs. Make-built, version masked) | identical | identical | identical |
| preprocessor_successor.h (SHA-256, 10016 lines) | identical | identical | identical |
| package clone commands (3 packages) | identical | identical | identical |
| live Make with the generated module Makefiles (P4) | = golden | = golden | = golden |

Differences that remain, by design:
* the riotbuild.h `sed` command: Make writes `1i\` with a line break
  inside the quotes, the build without Make uses GNU sed's one-line form
  `1i text`; the generated header is identical (P3);
* the dependency file: Make's `-MD -MQ` command is used unchanged; CMake is
  told the file name (`DEPFILE`), policy CMP0116 OLD keeps CMake from adding
  a `cmake -E cmake_transform_depfile` step (CMake prints a deprecation
  warning for it);
* packages are prepared at configure time (Make: before the first compile
  of every build); Make's timestamps of its own Make files are replaced by
  those of the package data files; the trailing blanks Make keeps in
  `PKG_VERSION` of pkg/cmsis are not part of the data;
* the version: from `git describe` in both builds (masked in the goldens).

Prepared package trees, opt-in test K3 (network, run on 2026-11-21): Make's
`fetch_nrfx_vendor_headers pkg-prepare` and `pkg_prepare.py` give the same
files for cmsis, mpaland-printf and the nRF vendor headers.

Firmware (P5): not run here - arm-none-eabi-gcc is not installed and no
toolchain or image is downloaded in this step. The test builds each
application with Make (`make all`) and with `cmake_gen.py build` and
compares the `.bin` byte by byte and `size -A`/`nm -n` of the ELF. Expected:
identical binaries (same commands, same order); the ELF files differ in the
debug sections only where paths differ (BINDIR of riotbuild.h, working
directory of the link). In CI, with the pinned riotbuild image (digest in
`makefiles/docker.inc.mk`, has the toolchain, make, git, cmake and ninja -
check `cmake --version` there first):

```sh
docker run --rm -v "$PWD":/data/riotbuild -w /data/riotbuild -e RIOT_G3_NETWORK=1 \
  docker.io/riot/riotbuild@sha256:<DOCKER_TESTED_IMAGE_REPO_DIGEST> \
  python3 -m unittest discover -s dist/tools/cmake_gen/tests -v
```

With the toolchain present the probes answer differently (e.g. `-std=c11`,
`-fdebug-prefix-map`, `-specs=nano.specs`), so P1, P2 and P4 skip with a
reason unless the goldens are recorded on a host with the toolchain
(`record_golden.py` inside the image; the header says which toolchain).

Rules and tests
---------------

```sh
python3 -m unittest discover -s dist/tools/cmake_gen/tests -v
dist/tools/migration/run_tests.py --step g3-01-all
```

116 tests in 10 modules (about 22 s; step g3-04 added `test_environment`; 2 skipped without toolchain/network).

| Rule | Test classes | How |
|---|---|---|
| S1 schema 3 validator | `test_schema3.ValidatorTest` | 12 positive, 16 negative samples, schema 3 needed, schema 1/2 still valid |
| S2 generator | `test_schema3.GeneratorTest` | exact Make text per construct; build-only constructs refused |
| S3 translator | `test_schema3.TranslatorTest` | Make forms of the module Makefiles, round trip, unsupported forms stop |
| S4 names | `test_schema3.NamesTest` | module/build/package data names; build data is no adapter source |
| D1 data files | `test_schema3.DataFilesTest` | all 35 build/package files valid, each next to its Make file |
| E1-E4 evaluation | `test_evaluation.*` | `files`/`subdirs` (sorted, hidden, except, lazy), patsubst/macro/unique, arith, `at_least`/`nonempty`, providers lazy and once, include → build data, LAST_MAKEFILEDIR, unconverted Make file → OutOfScope |
| A1-A5 algorithm | `test_algorithm.*` | Makefile.base (auto sources, SUBMODULES, NO_AUTO_SRC, SRC_NOLTO, LTO, static analysis, DIRS), DIRS recursion with exported variables only, MODULE_* defines, real modules, version tuple, link order (C locale), module check, headers |
| L1-L5 link order by locale (g3-06) | `test_link_locale.*` | see "Link order in the locale of the environment" below |
| T1-T2 probes | `test_toolchain.*` | stub toolchain on PATH: Make's commands and answers; no toolchain: Make's answers |
| G1-G2 CMake code | `test_emit.*` | quoting, per-object custom command with DEPFILE and working directory, headers, link, reconfigure on data change, project runs the generator |
| K1-K3 packages | `test_pkg_prepare.*` | clone commands = Make's (goldens); local repository: fetch, patch, copy, states, up to date, re-patch, re-clone, CI apply, failure, source directory outside BUILD_DIR (PKGDIRBASE anywhere, as Make); K3 (opt-in) same trees as Make |
| P1-P5 parity | `test_parity.*` | table above; P5 opt-in with toolchain |
| N1-N5 no Make | `test_no_make.*` | audit-hook trace of the generator (3 apps) and of the Python processes CMake/Ninja start; stub `make`/`gmake` on PATH never called; CMake's make program is ninja; generated files without make call (detector with positive and negative samples); only toolchain/pkg_prepare/cmake_gen start processes, no module names make |
| R1, R3 | `test_transition.*` | `just --dry-run build`, recipe parameters, Make keeps `all`, register entry, outside the data → exit 3 |
| R3b exit 3 before anything (g3-05) | `test_scope_exit.*` | build, flash, bindist with a board without data (samr21-xpro), an application without data (blinky) and ARCHIVES: exit 3, the plan's message, no build directory, BUILD_DIR, `bindist/` or HOME entry, stub cmake/ninja/make on PATH never called; `-B`; inside the data the build still runs (negative sample); `check_scope`, `check_files` |
| O1 register | `dist/tools/migration/tests` | step `g3-01-all` (group 3, target `all`, hardware false) |

Also changed for the step: `dist/tools/config_data` (schema 3, module data,
scope.yaml `modules`/`restructured`; its tests: schema number and one
message), `dist/tools/resolver/variables.py`/`evaluate.py` (evaluation of the
schema 3 constructs), the justfile (`build`). Their suites stay green
(config_data 79, resolver 67, migration 27, task_layer 18).

Mutation probe (each file copied before the change, restored from the copy)
---------------------------------------------------------------------------

| Part | Deliberate defect | Failing tests |
|---|---|---|
| S1 | validator accepts any file pattern | cmake_gen 1 |
| S2 | generator swaps the patsubst arguments | cmake_gen 3, config_data 2 |
| S3 | translator drops the `except` of a wildcard | cmake_gen 2, config_data 5 |
| E1 | wildcard not sorted | cmake_gen 8 failures, 6 errors |
| E2 | patsubst replaces words that do not match | cmake_gen 1 |
| E3 | `at_least` strictly greater | cmake_gen 2 |
| A1 | SUBMODULES ignored | cmake_gen 9 |
| A2 | sub-makes get every variable, not only the exported ones | cmake_gen 4 failures, 10 errors |
| A4 | link objects not sorted | cmake_gen 8 |
| A5 | module check off | cmake_gen 1 |
| T1 | probe `-std=c11` always succeeds | cmake_gen 10 |
| G1 | no DEPFILE for objects | cmake_gen 1 |
| G2 | object command without working directory | cmake_gen 1 |
| K1 | clone without `--depth=1` | cmake_gen 9 |
| K2 | patches not applied | cmake_gen 3 |
| D1 | build.yaml: `-Werror` replaced | cmake_gen 7 |
| D2 | cortexm.build.yaml: `-Os` -> `-O2` | cmake_gen 7 |
| D3 | pkg/cmsis/pkg.yaml: other version | cmake_gen 3 |
| D4 | sys/ztimer/module.yaml without util.c, Makefile regenerated | cmake_gen 4 (incl. live Make P4), config_data 2 |
| N1 | generator starts `make --version` (probe) | cmake_gen 12 |
| N2 | generator opens Makefile.include | cmake_gen 3 |
| R1 | just recipe calls make | cmake_gen 2, task_layer 1 |
| O1 | register: `all` marked as hardware | cmake_gen 2, migration 2 |

23/23 defects detected (2026-11-21; each file restored from its copy, compared byte by byte afterwards; the regenerated sys/ztimer/Makefile regenerated again from the restored YAML).

Mutation probe of step g3-05 (2026-11-29; each file copied before the
change, restored from the copy, SHA-256 compared: all identical; HOME and
BUILD_DIR temporary, GIT_ALLOW_PROTOCOL=file; suite `test_scope_exit`):

| | File | Deliberate defect | Failing tests |
|---|---|---|---|
| M1 | cmake_gen.py | build without `check_scope` | cmake_gen failures=8 |
| M2 | cmake_gen.py | `check_scope` after the build directory is created | cmake_gen failures=8 |
| M3 | plan.py | `check_scope` without `check_files` (ARCHIVES) | cmake_gen failures=3 |
| M4 | flash/flash.py | exit 1 instead of the build's exit 3 | cmake_gen failures=3 |
| M5 | bindist/bindist.py | exit 1 instead of the build's exit 3 | cmake_gen failures=1 |

5/5 defects detected.

Variables of the environment (step g3-04)
------------------------------------------

`just build` (and `just flash`, `just bindist`, `just clean`, `just
distclean`, `just term`, `just debug`, `just test`) take the variables of the
environment as GNU Make 4.3 does without `-e`
(`CFLAGS=-DX just build …` = `CFLAGS=-DX make …`). One module,
`environment.py`, used by all of them:

| Make's rule | `environment.py` / caller |
|---|---|
| every variable of the environment is a variable of origin `environment` (recursive): `?=` keeps it, `=`/`:=` replace it, `+=` appends | `import_environment`, before the command line variables |
| a command line variable wins | `Variables.command_line` (unchanged) |
| not taken: SHELL, MAKEFLAGS, MFLAGS, MAKELEVEL, MAKEFILES, MAKEOVERRIDES, CURDIR, MAKECMDGOALS, MAKE_TERMOUT, MAKE_TERMERR, names that are no Make names | `NOT_IMPORTED`, `NAME_RE` |
| exported to recipes and sub-makes with Make's value, also when a Make file replaced it | `exported`; sub-makes: `plan.passed_on` (build, clean's packages) |
| `unexport` (makefiles/vars.build.yaml RCFLAGS, Makefile.base:14 DIRS) wins, also for the environment: not passed on, removed from a recipe's environment | `BUILD_UNEXPORTED` (resolver/evaluate.py), `withheld`, `child_environment` |
| MAKEFLAGS/MFLAGS in the environment (a call from inside make: Make merges their options and variables) | `check_makeflags`: exit 3, as decided for `just test` (2026-11-22), for term and debug too (2026-11-28) |
| MAKEFILES in the environment (Make reads those Make files first) | `check_makefiles`: exit 3 with a hint (decision 2026-11-28) |

Order of build.yaml (step g3-04, decision A): Make includes build.mk's
`flags` section at Makefile.include:266, before the dependency resolution
(:303), the other sections after it. `plan.early_sections` runs `flags`
between the resolver's prelude and its dependency resolution,
`plan.late_sections` the rest where build.yaml was run before (build, flash,
bindist, clean, distclean, term, debug, test); `buildeval.select_sections`
picks the rules of a section. The resolver's own CLI (`info-*`, G0-2) is
unchanged.

`cmake_gen.py plan` reads its environment when CMake runs it at configure
time; `just build` configures on every call, so each call sees its own
environment, as Make does.

Parity: `tests/golden/environment__nrf52840dk.txt`
(`tests/record_environment.py`, `git archive 07f71e61f8`, GNU Make 4.3,
packages stood in by empty files) holds per case Make's exit status, the
number of objects, the SHA-256 of the normalised commands
(`makeparity.digest`, the parts `compare()` compares) and the application's
compile commands. The digest of the case `default` equals the one of the
full golden file of G3-1.

| Case (environment) | Make's rule | plan = Make |
|---|---|---|
| `CFLAGS=-DG3_ENV_CFLAGS` (hello-world, gnrc_networking) | `+=` appends to it, sub-makes get it | yes (2/2) |
| same, `CFLAGS=-DG3_CLI_CFLAGS` on the command line | command line wins | yes |
| `DEVELHELP=0` | `?=` of the application keeps it | yes |
| `VERBOSE_ASSERT=1 DEVELHELP=0` | `:=` (build.mk flags section) replaces it, before the dependency resolution (mpu_stack_guard) | yes |
| `CCACHE=ccache` | passed on to the sub-make of every module | yes |
| `RCFLAGS=-DG3_ENV_RCFLAGS` | unexported: no module sees it (= default) | yes |

Tests: `tests/test_environment.py` (V1-V7: assignments, command line,
not imported, export/unexport, MAKEFLAGS exit 3, parity, the command line
tool and CMake read the environment); per command `test_environment.py`
in `dist/tools/flash`, `bindist`, `clean`, `distclean`
(`test_distclean_environment.py`) against their own golden files, and
`dist/tools/term/tests/test_algorithm.py` (unexported variable withheld).
Mutation probe: see the table of step g3-04 below.

Mutation probe of step g3-04 (2026-11-28; M20-M22 for the order of decision A; each file copied before the change, restored
from the copy, SHA-256 compared: all identical; suites: the environment tests of
cmake_gen, flash, bindist, clean, distclean and test_algorithm of term and test):

| | File | Deliberate defect | Failing tests |
|---|---|---|---|
| M1 | environment.py | environment not imported | cmake_gen failures=16; flash failures=3; bindist failures=2; clean failures=2; distclean failures=3; term failures=2, errors=1; test failures=1 |
| M2 | environment.py | environment imported as command line (wins over =, :=) | cmake_gen failures=10; flash failures=2; bindist failures=1; clean failures=1; term failures=4; test failures=1 |
| M3 | plan.py | environment after the command line (build) | cmake_gen failures=6 |
| M4 | environment.py | export with the environment's value, not Make's | cmake_gen failures=1; flash failures=1; term failures=1; test failures=1 |
| M5 | environment.py | unexport ignored for the environment | cmake_gen failures=1; term failures=1 |
| M6 | environment.py | withheld empty (unexported stays in the recipe environment) | cmake_gen failures=1; flash failures=1; term failures=1 |
| M7 | environment.py | child_environment keeps unset | cmake_gen failures=1; flash failures=1; term failures=1 |
| M8 | plan.py | sub-makes get only the exported variables | cmake_gen failures=2; clean failures=1; distclean failures=1 |
| M9 | plan.py | Makefile.base without unexport DIRS | cmake_gen failures=1 |
| M10 | resolver/evaluate.py | unexport rule not recorded | cmake_gen failures=2; flash failures=1; term failures=1 |
| M11 | environment.py | MAKEFLAGS not checked | cmake_gen failures=5; flash failures=2; bindist failures=2; clean failures=4; test failures=3 |
| M12 | environment.py | NOT_IMPORTED empty | cmake_gen failures=1; term failures=1 |
| M13 | cmake_gen.py | cmake_gen plan without the environment | cmake_gen failures=2 |
| M14 | flash/flash.py | flash.py without the environment | flash failures=1 |
| M15 | bindist/bindist.py | bindist.py without the environment | bindist failures=2 |
| M16 | clean/clean.py | clean.py without the environment | clean failures=2; distclean failures=3 |
| M17 | clean/clean.py | clean: package sub-makes without the environment | clean failures=1; distclean failures=1 |
| M18 | flash/flash.py | flasher environment without the variables of the environment | flash failures=1 (after adding the case env-replaced-passed-on; first run: not detected) |
| M19 | bindist/bindist.py | bindist recipe environment without the variables of the environment | bindist errors=1 |

| M20 | plan.py | `flags` section after the dependency resolution (the former order) | cmake_gen 2 |
| M21 | plan.py | `flags` section run again after the resolution | cmake_gen 15 |
| M22 | buildeval.py | `select_sections` ignores the section marks | cmake_gen 17, flash 6, term 3 |
| M23 | environment.py | MAKEFILES not checked | cmake_gen 5, flash 1, bindist 1, clean 2, term 2, debug 3, test 1 |
| M24 | term/term.py | term/debug without the environment check | term 6, debug 9 |

24/24 defects detected.

Decisions and deviations of step g3-04 (for review; file:line in this branch):

| # | Decision / deviation | Where |
|---|---|---|
| D1 | the environment is taken as GNU Make 4.3 without `-e` takes it | `environment.py:46` `import_environment`, called before the command line variables (`plan.py`, `flash.py`, `bindist.py`, `clean.py`, `term.py` `evaluate`) |
| D2 | not imported: SHELL, MAKEFLAGS, MFLAGS, MAKELEVEL, MAKEFILES, MAKEOVERRIDES, CURDIR, MAKECMDGOALS, MAKE_TERMOUT, MAKE_TERMERR, non-Make names | `environment.py:37-39` |
| D3 | exported with Make's value; `unexport` wins and removes it from the recipe | `environment.py:54`, `:62`, `:69`; `resolver/evaluate.py:39`, `:154`; `plan.py:176` (sub-makes), `plan.py:213` (Makefile.base:14 `unexport DIRS`) |
| D4 | MAKEFLAGS/MFLAGS → exit 3 (build, flash, bindist, clean, distclean, term, debug, test) | `environment.py:96`; callers `cmake_gen.py:131`, `flash.py:378`, `bindist.py:261`, `clean.py:435`, `term.py:276` (term, debug, test), `test.py:208` |
| D5 | MAKEFILES → exit 3 with a hint (same callers) | `environment.py:86` |
| D6 | build.mk `flags` section before the dependency resolution (decision A) | `plan.py:128-143`, `buildeval.py:76`; callers in `plan.py`, `flash.py`, `bindist.py`, `clean.py`, `term.py` |
| D7 | clean data read at Makefile.include:211, before `flags` | `clean.py:131` |
| D8 | deviation: `$(…)` in a value of the environment is not expanded (only `${…}`) | `environment.py:46`; Limits below |
| D9 | `BINDIR`/`BINDIRBASE` from the environment as on the command line: the build directory of `just build` stays `<app>/bin/cmake-<board>` (unchanged decision of G3-1) | `cmake_gen.py` `builddir`, `flash.py` `builddir` |
| D10 | not part of this step: the resolver's own CLI (`info-*`) ignores the environment (group 2A) | `dist/tools/resolver/README.md` Limits |

Link order in the locale of the environment (step g3-06)
--------------------------------------------------------

Make links `$$(find $(BASELIBS:%.module=$(BINDIR)/%/) -name "*.o" 2>
/dev/null | sort)` (`Makefile.include:504-506`). `sort` (GNU coreutils)
collates in the locale of the link recipe's environment: with
`en_US.UTF-8` punctuation counts only at a later level, so `core_lib/…`
sorts between `core/…` objects and the firmware differs from the C order
(measured 2026-11-30 on the nrf52840dk host). Decision of 2026-11-30: the
build sorts as `sort` does, in the locale of the environment.

| Rule | Where |
|---|---|
| the objects in the order of `sort` in the link recipe's environment | `plan.py:400` `link_order`, used at `plan.py:420` |
| the recipe's environment: the environment with Make's values, without unexported variables, plus exported and command line variables (`make LC_ALL=C …` and `just build … LC_ALL=C` win over the environment) | `plan.py:389` `recipe_environment` |
| the locale of `sort`: LC_ALL > LC_COLLATE > LANG (set and not empty), else C; C when any category of the C library names a locale that is not installed (`setlocale(LC_ALL, "")` fails and `sort` runs in C; checked with the GNU C library's composite locale name, other C libraries check LC_COLLATE only) | `locale_sort.py:31` `category_locale`, `:45` `sort_locale` |
| strcoll in that locale (`locale.strxfrm`), equal lines by their bytes; the same code as info-boards-supported (decision I4) | `locale_sort.py:65` `sort_lines`; `info_boards.py:159-160`, `:165` |

When the order is decided: Make sorts when it links; the plan sorts when
CMake configures (`cmake_gen.py plan` at configure time, in CMake's
environment). `just build` runs `cmake -G Ninja -S … -B …` on every call
(`cmake_gen.py:127-129`), which configures again, so the locale of the
`just build` call applies, as for `make all`. A bare `ninja` or `cmake
--build` in the build directory keeps the order of the last configure
(unless a data file changed and Ninja re-runs the configure step in its own
environment).

Deviation for review: GNU `sort` (coreutils 9.4) does not compare lines
byte by byte when strcoll finds them equal; it keeps their input order
(measured with U+0378/U+0379 and `LC_ALL=en_US.UTF-8`), and Make's input
is the order of `find` (directory order). `sort_lines` orders such lines by
their bytes (decision I4), which is deterministic. Ties need characters such
as unassigned code points: no two different strings of up to three
printable ASCII characters are equal in en_US.UTF-8 or de_DE.UTF-8 (checked
exhaustively), so object paths of RIOT are not affected.

| Test | What |
|---|---|
| L1 `SortTest` | `sort_lines` = GNU `sort` on object paths (core/ vs core_lib/, `-`, `_`, `.`, case, digits) in C, en_US.UTF-8, de_DE.UTF-8 (skipped when `locale -a` does not list it); C = byte order; en_US.UTF-8 differs from C |
| L2 `SortLocaleTest` | 14 environments against GNU `sort` (precedence, empty LC_ALL, a locale not installed in LC_ALL, LANG or another category → C); `collation` names |
| L3 `TieTest` | strcoll-equal lines by their bytes (U+0378/U+0379 in en_US.UTF-8) |
| L4 `AssembleTest` | link objects and command in the environment's locale; a command line variable wins, also alone; no environment → C |
| L5 `HelloWorldTest` | hello-world on nrf52840dk: the plan's link objects = GNU `sort` (C, en_US.UTF-8) of the 44 objects of Make's compile commands in the `find` directories (golden file); en_US.UTF-8 differs from C (plan only, no compiler) |

The golden link order in the C locale is unchanged (`test_algorithm`
`test_link_is_sorted_like_find_sort_in_c_locale`, L5 for C).

Firmware (2026-11-30, arm-none-eabi-gcc 13.2.1, packages from a local copy,
BUILD_DIR and BINDIRBASE temporary): with `LC_ALL=en_US.UTF-8`, `make -C
examples/basic/hello-world BOARD=nrf52840dk all` and `just build
examples/basic/hello-world nrf52840dk` give byte-identical `.bin` files
(SHA-256 `8b3f7f92…60970cac`); `LC_ALL=C just build …` afterwards in the same
build directory relinks and differs from Make's en_US.UTF-8 `.bin`;
`LC_ALL=en_US.UTF-8 just build …` again is identical.

Mutation probe of step g3-06 (2026-11-30; each file copied before the
change, restored from the copy, SHA-256 compared: all identical; suites
cmake_gen `test_link_locale`, `test_algorithm`, `test_environment` and
info_boards; GIT_ALLOW_PROTOCOL=file):

| | File | Deliberate defect | Failing tests |
|---|---|---|---|
| M1 | plan.py | link objects sorted in the C locale again | cmake_gen failures=3 |
| M2 | locale_sort.py | equal lines by reversed bytes | cmake_gen failures=1 |
| M3 | locale_sort.py | only LC_COLLATE checked (other categories ignored) | cmake_gen failures=2 |
| M4 | plan.py | recipe environment without the command line variables | cmake_gen failures=1, errors=1 |
| M5 | locale_sort.py | sorted by bytes, not by locale | cmake_gen failures=13; info_boards failures=2 |

5/5 defects detected.

Limits
------

* Scope: three applications on nrf52840dk. Another board, CPU, module or
  package needs its build/module/package data (the files are named in the
  error). native64 is not converted (D22).
* Not part of the data (stop with exit 3 when used): C++, assembler,
  generated sources, blobs, ARCHIVES, LTO is computed but untested, Kconfig,
  riotboot/MCUboot images, git-cache-rs, PKG_SOURCE_LOCAL, CMSIS-DSP/NN,
  llvm, binary distributions (Makefile.distcheck), `EVENT_THREAD_*_STACKSIZE_MIN`.
* The firmware comparison needs arm-none-eabi-gcc (P5, CI image); the
  goldens were recorded without it.
* Make's `..compiler-check` and `..build-message` are not reproduced (a
  missing compiler fails at the first compile).
* **Environment, deviation (decision of 2026-11-28, point 2):** a value
  from the environment is expanded with the data's `${NAME}` syntax only
  (`dist/tools/cmake_gen/environment.py:46` `import_environment`); GNU Make
  also expands `$(NAME)` and functions such as `$(shell …)` in it when the
  variable is used. `X='$(Y)' just …` differs from `X='$(Y)' make …`.
* **Environment, exit 3 (decisions of 2026-11-22 and 2026-11-28, points 3
  and 4):** MAKEFLAGS or MFLAGS (`environment.py:96`) and MAKEFILES
  (`environment.py:86`) in the environment stop with exit 3 and a hint;
  Make would merge their options/variables or read the Make files named.
