#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Resolve modules, packages, features and the CPU of a RIOT application
from the configuration data alone (migration step G0-2).

Reads only YAML: the application's riot-app.yaml, the dependency and
feature rules (deps.yaml, provides.yaml), the rule files of the build
system pipeline (makefiles/*.inc.yaml) and features.yaml. It never opens a
Make file and never runs make; the algorithm of Make's pipeline files is
pipeline.py.

  resolver.py [-C APPDIR] [VAR=VALUE…] TARGET…

TARGET: info-modules, info-packages, info-features-used,
info-features-missing, info-features-provided, info-cpu (output as
`make TARGET`), info-debug-variable-NAME, info-boards-supported (as `make
info-boards-supported`, step G2A-1: dist/tools/info_boards), json (the
resolved state for later steps). VAR=VALUE are command line variables as
for make, e.g. BOARD=nrf52840dk; the variables of the environment are
Make's variables of the environment (dist/tools/cmake_gen/environment.py,
decision 5 of correction g3-04).

Exit status: 0; 1 usage; 2 an error of the configuration (Make's
`$(error …)`); 3 the data does not cover the request (also MAKEFLAGS,
MFLAGS or MAKEFILES in the environment).
"""

from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
CMAKE_GEN = os.path.join(os.path.dirname(HERE), "cmake_gen")
if CMAKE_GEN not in sys.path:
    sys.path.append(CMAKE_GEN)

# pylint: disable=wrong-import-position
import environment as E  # noqa: E402  (dist/tools/cmake_gen)
import pipeline  # noqa: E402
from evaluate import Evaluator, OutOfScope, ResolveError, RIOTBASE, rel  # noqa: E402
from variables import Variables  # noqa: E402

STATE_SCHEMA = 1
APP_FILE = "riot-app.yaml"
INFO_TARGETS = ("info-modules", "info-packages", "info-features-used", "info-features-missing",
                "info-features-provided", "info-cpu")


def _evaluator(app_dir: str, variables: dict, environ: dict = None) -> Evaluator:
    """`environ`: the variables of the environment, taken as Make takes
    them (origin environment, before the command line)."""
    v = Variables()
    E.import_environment(v, environ)
    for name, value in variables.items():
        v.command_line(name, value)
    curdir = os.path.abspath(app_dir)
    v.set("CURDIR", curdir, "simple")
    ev = Evaluator(v, curdir)
    ev.hooks["makefiles/features_check.inc.mk"] = lambda: pipeline.features_check(v)
    return ev


def _run_application(ev, build_system):
    """Evaluate riot-app.yaml; its include of Makefile.include runs
    `build_system` (the pipeline)."""
    path = os.path.join(ev.curdir, APP_FILE)
    if not os.path.isfile(path):
        raise OutOfScope(f"{rel(path)} does not exist: the application is not converted "
                         "to data")
    included = []

    def hook():
        included.append(True)
        build_system()
    ev.hooks["Makefile.include"] = hook
    ev.run_file(path)
    if not included:
        raise ResolveError(f"{rel(path)} does not enter the build system (`build_system: riot`)")


def resolve(app_dir: str, variables: dict = None, info_goal: bool = True,
            environ: dict = None) -> dict:
    """The resolved state of an application. `variables` are command line
    variables (BOARD, …); `info_goal`: as for Make's info-% goals (the
    warnings about insecure modules are not errors then); `environ`: the
    variables of the environment (none by default)."""
    ev = _evaluator(app_dir, dict(variables or {}), environ)
    passes = []

    def build_system():
        pipeline.prelude(ev)
        passes.append(pipeline.application(ev, info_goal))
    _run_application(ev, build_system)
    return state(ev, passes[0])


def state(ev, passes: int) -> dict:
    v = ev.v
    words = v.words
    return {
        "schema": STATE_SCHEMA,
        "application": v.get("APPLICATION"),
        "app_dir": rel(ev.curdir),
        "board": v.get("BOARD"),
        "boarddir": rel(v.get("BOARDDIR")),
        "cpu": v.get("CPU"),
        "cpu_model": v.get("CPU_MODEL"),
        "cpu_core": v.get("CPU_CORE"),
        "cpu_fam": v.get("CPU_FAM"),
        "cpu_arch": v.get("CPU_ARCH"),
        "modules": sorted(set(words("USEMODULE"))),
        "packages": sorted(set(words("USEPKG"))),
        "default_modules": words("DEFAULT_MODULE"),
        "disabled_modules": words("DISABLE_MODULE"),
        "features_provided": sorted(set(words("FEATURES_PROVIDED"))),
        "features_required": sorted(set(words("FEATURES_REQUIRED"))),
        "features_used": words("FEATURES_USED"),
        "features_missing": words("FEATURES_MISSING"),
        "features_optional_used": words("FEATURES_OPTIONAL_USED"),
        "features_optional_missing": words("FEATURES_OPTIONAL_MISSING"),
        "features_conflicting": words("FEATURES_CONFLICTING"),
        "features_used_blacklisted": words("FEATURES_USED_BLACKLISTED"),
        "pkg_paths": [rel(p) + "/" for p in words("PKG_PATHS")],
        "passes": passes,
        "messages": [list(m) for m in ev.messages],
        "data_files": sorted(set(ev.read)),
        "make_only_skipped": sorted(set(ev.skipped)),
        "variables": {k: val for k, val in v.snapshot().items() if k != "CURDIR"},
    }


def board_supported(app_dir: str, board: str, variables: dict = None,
                    environ: dict = None) -> tuple:
    """The sub-make `info-boards-collect` of makefiles/info-global.inc.mk
    (:135, :26-75) for one board: (supported, messages, the board after its
    alias, makefiles/board_alias.inc.mk). As in Make, a missing board
    directory is no error of its own (:28): Makefile.features stops."""
    ev = _evaluator(app_dir, {**dict(variables or {}), "BOARD": board}, environ)
    ev.defer_missing = True
    result = []

    def one():
        pipeline.prelude(ev, board=False)
        pipeline.info_boarddir(ev.v)
        result.append(pipeline.board_supported(ev))
        ev.check_missing()
    _run_application(ev, one)
    return result[0], [list(m) for m in ev.messages], ev.v.get("BOARD").strip()


def boards_supported(app_dir: str, boards: list, variables: dict = None,
                     environ: dict = None) -> list:
    """`make info-boards-supported` for the given boards
    (makefiles/info-global.inc.mk): the boards the application can be
    built for, sorted. The command itself (BOARDS from the environment or
    the command line, the file bin/.INFO_BOARDS_SUPPORTED, the data check of
    the boards) is dist/tools/info_boards (step G2A-1)."""
    variables = dict(variables or {})
    ev = _evaluator(app_dir, variables, environ)
    candidates = []

    def top():
        pipeline.prelude(ev, board=False)
        candidates.extend(pipeline.candidate_boards(ev.v, boards))
    _run_application(ev, top)
    results = [board_supported(app_dir, board, variables, environ) for board in candidates]
    return sorted(real for supported, _, real in results if supported)


def info(result: dict, target: str) -> list:
    """The lines `make TARGET` prints for the resolved state."""
    if target == "info-modules":
        return result["modules"]
    if target == "info-packages":
        return result["packages"]
    if target == "info-features-used":
        return result["features_used"]
    if target == "info-features-missing":
        return result["features_missing"]
    if target == "info-features-provided":
        return result["features_provided"]
    if target == "info-cpu":
        return [" ".join(result["cpu"].split())]
    if target.startswith("info-debug-variable-"):
        name = target[len("info-debug-variable-"):]
        return [" ".join(result["variables"].get(name, "").split())]
    raise ValueError(f"unknown target {target}")


def _info_boards():
    """dist/tools/info_boards (step G2A-1), imported when it is needed: it
    builds on this module."""
    tool = os.path.join(os.path.dirname(HERE), "info_boards")
    if tool not in sys.path:
        sys.path.insert(0, tool)
    import info_boards  # noqa: E402  pylint: disable=import-outside-toplevel
    return info_boards


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    app_dir, variables, targets = ".", {}, []
    while args:
        arg = args.pop(0)
        if arg == "-C" and args:
            app_dir = args.pop(0)
        elif arg in ("-h", "--help"):
            print(__doc__)
            return 0
        elif "=" in arg and not arg.startswith("-"):
            name, value = arg.split("=", 1)
            variables[name] = value
        elif arg.startswith("-"):
            print(f"error: unknown option {arg}", file=sys.stderr)
            return 1
        else:
            targets.append(arg)
    if not targets:
        print("error: no target (see --help)", file=sys.stderr)
        return 1
    for target in targets:
        if target not in INFO_TARGETS + ("json", "info-boards-supported") \
                and not target.startswith("info-debug-variable-"):
            print(f"error: unknown target {target}", file=sys.stderr)
            return 1
    if not os.path.isabs(app_dir):
        app_dir = os.path.join(os.getcwd(), app_dir)
    environ = dict(os.environ)
    out = []
    try:
        E.check_environment(environ, "run make " + " ".join(targets))
        result = None
        for target in targets:
            if target == "info-boards-supported":
                out.append(_info_boards().info_boards_supported(
                    app_dir, variables, environ,
                    lambda message: sys.stderr.write(message)))
                continue
            if result is None:
                result = resolve(app_dir, variables, environ=environ)
                for level, text in result["messages"]:
                    print(f"{level}: {text}", file=sys.stderr)
            if target == "json":
                out.append(json.dumps(result, indent=1, sort_keys=True))
            else:
                out += info(result, target)
    except OutOfScope as err:
        print(f"error: outside the data: {err}", file=sys.stderr)
        return 3
    except ResolveError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    except OSError as err:          # the file of info-boards-supported
        print(f"error: {err}", file=sys.stderr)
        return 2
    for line in out:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())


__all__ = ["resolve", "board_supported", "boards_supported", "info", "RIOTBASE"]
