info-boards-supported without Make (migration step G2A-1)
=========================================================

`info_boards.py` answers `make info-boards-supported` from the configuration
data (resolver, step G0-2): the boards an application can be built for. It
never runs make and never opens a Make file. Make keeps the target for
everything outside the data (R3, decision I1).

```sh
just info-boards-supported examples/basic/hello-world BOARDS=nrf52840dk
BOARDS=nrf52840dk just info-boards-supported examples/basic/hello-world
dist/tools/info_boards/info_boards.py info-boards-supported -C <app> [VAR=VALUE…]
dist/tools/resolver/resolver.py -C <app> [VAR=VALUE…] info-boards-supported   # the same code
```

Like `make -C <app> info-boards-supported`, it

1. takes BOARDS from the environment, a Make file or the command line;
   without BOARDS all boards (ALLBOARDS);
2. filters it with BOARDS_SUPPORTED and BOARDS_UNSUPPORTED, unless BOARDS
   comes from the command line (Make cannot change it there);
3. resolves each candidate once, as the sub-make `info-boards-collect`;
4. writes `$(BINDIRBASE)/.INFO_BOARDS_SUPPORTED` (default `<app>/bin`): rm
   -rf, mkdir -p, touch, then one line `<BOARDS> ` per board: the board if
   it is supported, or, with BOARDS from the command line, the whole value
   for every candidate (Make's duplicated entries);
5. prints the lines sorted as `sort` does in the locale of LC_ALL,
   LC_COLLATE or LANG, joined on one line (`xargs echo`).

Board aliases (`makefiles/board_alias.inc.mk`) are applied as Make does,
from the data `makefiles/board_aliases.inc.yaml` (the single source; Make
includes the adapter `board_aliases.inc.mk` generated from it): the default
`BOARD ?= native` of the applications becomes `native64` with Make's message
`using BOARD="native64" as "native" on a 64-bit system` on stderr, and
BOARDS_SUPPORTED, BOARDS_UNSUPPORTED, TEST_ON_CI_BLACKLIST get `native64`
where they name `native`; a deprecated alias (`feather-nrf52840`) prints
Make's warning (red on a terminal unless CC_NOCOLOR=1). A candidate that is
an alias is resolved as the board it stands for (its sub-make does so).

Exit status: 0; 2 an error of the configuration (e.g. an unknown board:
Make's text `<board>: CPU must be defined by board / board_common
Makefile.features` of `Makefile.features:22`, as `error: provides.yaml:
<text>`, without Make's `make: ***` line; the lines of the boards before it
stay in the file, as with Make) or a wrong argument; 3 outside the data,
nothing is written:

- a candidate board without data, i.e. without `boards/<board>/build.yaml`
  (the build data of step G3-1; today only nrf52840dk), for an alias the
  board it stands for (`native` → native64: exit 3); without BOARDS this is
  always the case (ALLBOARDS has 298 boards);
- BOARDSDIRS set, DEPENDENCY_DEBUG set (the sub-makes would write files);
- MAKEFLAGS, MFLAGS or MAKEFILES in the environment (as `just build`);
- an application without `riot-app.yaml`, or a module/package without data
  (resolver).

Then run `make info-boards-supported`.

The just recipe uses positional arguments (as `just test`): each argument is
one `VAR=VALUE`, so `BOARDS="a b"` stays one variable.

| File | Purpose |
|---|---|
| `info_boards.py` | the command (top-level make, data check, file, sort) and its CLI |
| `../resolver/resolver.py` | `board_supported` (one sub-make), Make's variables of the environment (`_evaluator`), the resolver CLI delegates `info-boards-supported` here |
| `../resolver/pipeline.py` | `board_alias` (makefiles/board_alias.inc.mk on the alias data), `info_boarddir` (info-global.inc.mk:28) |
| `../../../makefiles/board_aliases.inc.yaml` | the board aliases (data); `board_aliases.inc.mk` is generated from it (`just generate-config-data`, register `pipeline`/`restructured` in `config_data/scope.yaml`) |
| `../cmake_gen/environment.py` | the variables of the environment as Make takes them (shared with build, flash, term, …) |
| `tests/` | unit, parity, no-Make and transition tests; golden file |

Decisions (user, 2026-11-22 and 2026-11-28) and where they are
--------------------------------------------------------------------

| Decision | Make (base efe36f7f10) | Here |
|---|---|---|
| I1 exit 3 as soon as a candidate has no data; Make keeps the target | `makefiles/info-global.inc.mk:17`, `:137` | `info_boards.py:103-116` (`check_board`), `:207-208` before any write |
| I2 only nrf52840dk is in the data; native64 stays a resolver test case | – | `info_boards.py:69` (`BOARD_DATA = "build.yaml"`) |
| I3 BOARDS from the command line: Make's duplicated entries | `info-global.inc.mk:14-15` (`:=` cannot change a command line variable), `:72-74`, `:158-161` (`echo '$(BOARDS) '`) | `info_boards.py:133-140` (`fixed`), `:220` |
| I4 sorting by locale like `sort` | `info-global.inc.mk:138` (`sort`) | `info_boards.py:159-160`, `:165`; shared with the link order of the build (step g3-06): `../cmake_gen/locale_sort.py:45` `sort_locale`, `:65` `sort_lines` |
| I5 the file `$(BINDIRBASE)/.INFO_BOARDS_SUPPORTED` | `info-global.inc.mk:123`, `:129-132`, `:159-161`; `Makefile.include:67-68` | `info_boards.py:184-199`, `:142` (`plan.directories`) |
| I6 info-boards-features-missing/-blacklisted/-conflicting stay in Make | `info-global.inc.mk:140-147` | no recipe (tested) |
| I7 the callers are not switched | `.murdock:263`, `compile_like_murdock.py:157`, `compile_and_test_for_board.py:315`, `create_makefile.ci.sh:46`, `app_dirs.inc.mk:32` | unchanged (tested) |
| g3-04 point 5: the resolver CLI reads the environment like Make, MAKEFLAGS/MFLAGS/MAKEFILES exit 3 | – | `resolver.py:53-57`, `:231`; `info_boards.py:122`, `:147-148` (the sub-makes get the environment with Make's value) |
| ALLBOARDS | `makefiles/boards.inc.mk:3`, `:8`, `:11-14`, `:17` | `info_boards.py:75-87` |
| D1 (2026-11-28) board aliases as data, applied as Make, Make's message; G0-2 rule "aliases refused" kept only for the board goals (resolver `info-*`, build, flash, term, …) | `makefiles/board_alias.inc.mk:5-6` (base `:1-8`: the aliases, now `board_aliases.inc.yaml`), `:13-33`; `Makefile.include:76` | `pipeline.py:194-250` (`board_aliases`, `board_alias`), `:265`, `:275` (refused if `board`); `info_boards.py:103-116`, `:146` (candidate alias) |
| D2 (2026-11-28) unknown board: Make's message of `Makefile.features:22` | `info-global.inc.mk:28` (empty BOARDDIR, no error), `Makefile.features:18`, `:22` (Make reports the missing include only after reading) | `pipeline.py:282-290` (`info_boarddir`); `evaluate.py:90`, `:224-232` (`defer_missing`); `resolver.py:143` |
| one sub-make per board | `info-global.inc.mk:26-75`, `:134-135` | `resolver.board_supported` (`pipeline.board_supported`, G0-2) |

Rules and tests
---------------

```sh
python3 -m unittest discover -s dist/tools/info_boards/tests -v
dist/tools/migration/run_tests.py --step g2a-01-info-boards-supported
```

| Rule | Test | What |
|---|---|---|
| R1 same command | `test_transition.JustTest` | `just info-boards-supported <app> [VAR=VALUE…]` (dry run, parameters, positional arguments, one argument = one variable) |
| R2 no make | `test_no_make.TraceTest`, `JustChainTest`, `StaticTest`, `RecipeTest` | audit hook over 3 applications x 5 runs x 2 CLIs (no Make file opened, no process started); stub make on PATH never called via just; no process module, no make program; recipe detector with positive/negative samples |
| R3 Make keeps the target | `test_transition.MakeKeepsTheTargetTest`, `LiveMakeTest` | rules unchanged; live Make = golden for all 26 cases |
| R4 callers (I7) | `test_transition.CallersTest` | the five callers still call make |
| R5 same result | `test_parity.ParityTest` | 26 cases: exit status, stdout, stderr, file as Make |
| I1 exit 3 | `test_parity.OutsideTheDataTest`, `OutsideTheDataToolOnlyTest`, `test_algorithm.NothingWrittenTest` | 5 cases where Make answers (also `alias-candidate`, `alias-supported-native64`), 6 causes without Make reference, application without data; nothing written |
| I2 data of a board | `test_algorithm.BoardDataTest` | build.yaml, alias, other directory, unknown board, only nrf52840dk |
| I3 command line / environment | `test_algorithm.TopTest`, `test_parity.ParityTest` (`cmd-*`, `env-*`) | filtered or not, once per board, command line over environment |
| I4 locale | `test_algorithm.SortTest` | against GNU `sort` in C, en_US.UTF-8, de_DE.UTF-8, C.UTF-8 (skipped if not installed); LC_ALL > LC_COLLATE > LANG; a locale that is not installed in any category → C (`../cmake_gen/tests/test_link_locale.py` L2) |
| I5 file | `test_algorithm.FileOpsTest`, `test_parity` (`stale-file`, `directory-in-the-way`, `appdir`, `known-then-unknown`) | rm -rf of file/directory/link, mkdir -p, touch, append; lines before an error stay |
| I6 features targets | `test_transition.JustTest.test_features_targets_stay_in_make`, `MakeKeepsTheTargetTest` | no recipe; Make rules there |
| G7 environment | `test_algorithm.TopTest`, `test_parity.OutsideTheDataToolOnlyTest`, `../resolver/tests/test_environment.py` | environment of the sub-makes; MAKEFLAGS/MFLAGS/MAKEFILES exit 3; resolver CLI vs. golden `environment.txt` |
| G8 exit 2 | `test_parity.ParityTest` (`unknown-board`, `known-then-unknown`), `OutsideTheDataToolOnlyTest.test_wrong_argument_exits_2` | `error: …`, no `make: ***` line |
| D1 board aliases | `test_algorithm.AliasTest`, `TopTest.test_default_board_of_the_application_is_an_alias`, `BoardDataTest`, `test_parity` (`alias-*`), `test_transition.LiveMakeTest`, `config_data/tests` (adapter up to date, round trip, live Make parity with `board_aliases.inc.mk`), `../resolver/tests` (`info-*` still refuse an alias; SameWorkTest reads the alias data) | data = source, adapter included where the aliases were, override of BOARD, BOARDS_SUPPORTED/UNSUPPORTED/TEST_ON_CI_BLACKLIST, command line kept, Make's messages (native; deprecated, red on a terminal), alias candidate = its board |
| D2 unknown board | `test_parity.ParityTest` (`unknown-board`, `known-then-unknown`) | `error: provides.yaml: <Make's text>` |
| O1 register | `test_transition.RegisterTest` | step g2a-01-info-boards-supported, group 2A, hardware false |

Golden files: `tests/golden/info-boards-supported.txt`
(`tests/record_golden.py`) and `../resolver/tests/golden/environment.txt`
(`../resolver/tests/record_environment.py`), both recorded on `git archive
efe36f7f10` with `env -i PATH HOME LC_ALL=C GIT_ALLOW_PROTOCOL=file`,
BINDIRBASE and HOME in temporary directories (nothing is written into the
tree, nothing can be downloaded). Header: generator, commit, date, Make and
sort version; last line `## end`.

Mutation probe (2026-11-28)
---------------------------

Each rule broken on purpose in a copy of the file, the tests of this
directory (and for M12 those of the resolver) run with a temporary HOME and
GIT_ALLOW_PROTOCOL=file, the file restored and checked by SHA-256; `git
status` unchanged afterwards. 27/27 mutations detected (M1-M19 before
the alias decision, M20-M27 after it).

| # | Rule | Mutation | Failing tests |
|---|---|---|---|
| M1 | I3, R5 | BOARDS of the command line treated as from the environment | 7 (`TopTest` x2, `ParityTest`, `JustTest.test_one_argument_is_one_variable`, `JustChainTest`) |
| M2 | I3 | candidates not made unique | 6 (`TopTest` x2, `ParityTest`, `JustTest`, `JustChainTest`) |
| M3 | I1 | no data check of the candidates | 11 (`OutsideTheDataTest`, `OutsideTheDataToolOnlyTest`, `TraceTest`) |
| M4 | I2 | `deps.yaml` counts as board data (native64 in the data) | 11 (`BoardDataTest` x2, `OutsideTheDataTest`, `TraceTest`) |
| M5 | I4 | sorted by bytes, not by locale | 2 (`SortTest.test_utf8`) |
| M6 | I5 | an existing file is not removed | 2+1 error (`ParityTest` stale-file, `FileOpsTest`) |
| M7 | I1, I5 | the file is reset before the exit 3 checks | 6 (`OutsideTheDataTest`, `OutsideTheDataToolOnlyTest`, `NothingWrittenTest`) |
| M8 | I5, G8 | exit 2 before the lines of the earlier boards are written | 2 (`ParityTest` known-then-unknown) |
| M9 | R2 | the tool runs `make --version` | 8 (`TraceTest`, `StaticTest`, `JustChainTest`) |
| M10 | R1, R2 | the recipe calls make | 3 (`JustTest.test_recipe`, `RecipeTest`, `JustChainTest`) |
| M11 | R3 | `@rm -rf $@` removed from `info-global.inc.mk` | 5 (`MakeKeepsTheTargetTest`, `LiveMakeTest`) |
| M12 | G7 | the resolver ignores the environment | 32 + 5 resolver (`TopTest`, `test_environment`, `TraceTest`, parity) |
| M13 | G7 | no MAKEFLAGS/MFLAGS/MAKEFILES check | 6 (`OutsideTheDataToolOnlyTest`, `TopTest.test_checks`) |
| M14 | G7 | the sub-makes get the original environment | 1 (`TopTest.test_environment_of_the_sub_makes`) |
| M15 | R4 | `.murdock` switched to just | 1 (`CallersTest`) |
| M16 | I6 | a recipe `info-boards-features-missing` | 1 (`JustTest.test_features_targets_stay_in_make`) |
| M17 | O1 | register: hardware true | 1 (`RegisterTest`) |
| M18 | I1 | the top-level alias is not checked | 4 (`TopTest` x2, `OutsideTheDataTest`) |
| M19 | R5 | the words joined by two blanks | 4 (`ParityTest`, `OutputTest`, `JustTest`, `JustChainTest`) |
| M20 | D1 | the alias data says `native:native32` | 8 (`AliasTest` x2, `TopTest`, `ParityTest`, `OutsideTheDataTest`) |
| M21 | D1 | no `override BOARD` | 5 (`AliasTest.test_native`, `test_deprecated_alias`) |
| M22 | D1 | BOARDS_(UN)SUPPORTED do not get the board | 4 (`AliasTest`, `TopTest`, `ParityTest` alias-unsupported, `OutsideTheDataTest` alias-supported-native64) |
| M23 | D1 | the native message without `a` | 6 (`AliasTest`, `TopTest`, `ParityTest`) |
| M24 | D1 | the deprecated warning never red | 1 (`AliasTest.test_deprecated_alias`) |
| M25 | D1 | the alias applied for the board goals too | 1 resolver (`CommandLineTest.test_requests_outside_the_data`) |
| M26 | D2 | missing includes not deferred | 2 (`ParityTest` unknown-board, known-then-unknown) |
| M27 | D1, R3 | `board_alias.inc.mk` does not include the adapter | 8 (`AliasTest.test_adapter`, `LiveMakeTest`) |

Deviations from Make
--------------------

- D1 (board aliases) and D2 (message of an unknown board) of the first
  version are solved (user decisions 2026-11-28, see the table above).
- **D3** Error messages are `error: <data file>: <text>` without Make's
  `<file>:<line>: *** … Stop.` and `make: *** [...] Error 2` lines (as E6 of
  `term`).
- **D4** A wrong argument (not `VAR=VALUE`) exits 2 with argparse's usage
  message; Make says `No rule to make target` (also exit 2).
- **D5** Messages of the data (`$(info)`, `$(warning)`) go to stderr as
  `info: …`/`warning: …`, after the resolution of all boards (Make prints
  them while the sub-makes run, `$(info)` on stdout). None occur in the
  scope. The alias messages are Make's, as they are.
- **D10** The texts of the alias messages and `getconf LONG_BIT` (Python:
  the size of a C `long`) are algorithm in `pipeline.board_alias`, next to
  the Make lines they replace; only the aliases are data. Whether the
  deprecated alias is red follows color.inc.mk with isatty(1) and isatty(2)
  (Make: MAKE_TERMOUT, MAKE_TERMERR).
- **D6** BOARDS from the command line: Make's shell `echo` would interpret
  backslashes and stop at a `'` in the value; the tool writes the value
  as it is (board names have neither).
- **D7** `xargs` would treat quotes and backslashes in the file specially;
  the tool splits at blanks.
- **D8** Exit 3 for BOARDSDIRS and DEPENDENCY_DEBUG (Make: BOARDSDIRS
  searched by `info-global.inc.mk:28`; dependency files written by the
  sub-makes, `:68-70`).
- **D9** A value of the environment is expanded with the data's `${NAME}`
  only, not `$(NAME)` (deviation of correction g3-04, shared).

Limits
------

- Only boards with build data (nrf52840dk); more boards via the guide
  (roadmap, step 2: convert their data, then they count automatically).
- Only applications with `riot-app.yaml` (the three of the scope).
- `-j`, `-k` and other Make options are not available (`MAKEFLAGS` exit 3).
- The callers still use make (I7).
