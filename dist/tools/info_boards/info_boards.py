#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""`make info-boards-supported` without Make (migration step G2A-1).

  info_boards.py info-boards-supported -C <application> [VAR=VALUE…]

Prints the boards the application can be built for, as Make prints them
(makefiles/info-global.inc.mk, base efe36f7f10):

  candidates     BOARDS (default ALLBOARDS, makefiles/boards.inc.mk:11-17);
                 from the environment or a Make file it is filtered with
                 BOARDS_SUPPORTED and BOARDS_UNSUPPORTED (:14-15); from the
                 command line Make cannot change it, so it is not filtered
                 (decision I3)
  one board      the resolution of the sub-make `info-boards-collect`
                 (:135, :26-75; resolver.board_supported): its BOARDS line
                 is the board if it is supported, or, with BOARDS from the
                 command line, that whole value for every candidate (Make's
                 duplicated entries, decision I3)
  file           $(BINDIRBASE)/.INFO_BOARDS_SUPPORTED: removed, directory
                 created, created empty (:129-132), one line `<BOARDS> ` per
                 board appended (:159-161), kept afterwards (decision I5)
  output         `cat … | sort | xargs echo` (:138): the lines sorted by the
                 locale of LC_ALL, LC_COLLATE or LANG as `sort` does
                 (decision I4), then the words on one line
  board aliases  the data makefiles/board_aliases.inc.yaml, used as Make
                 does (makefiles/board_alias.inc.mk, pipeline.board_alias):
                 the top-level BOARD (default native) and each candidate
                 become the board, Make's message on stderr (decision D1)

Inputs: the YAML data (resolver), the board directories, and the variables
of the environment as Make takes them (dist/tools/cmake_gen/environment.py).
Nothing here runs make or reads a Make file.

Exit status: 0; 2 an error of the configuration (Make's `$(error …)`, e.g. an
unknown board, without Make's `make: ***` line) or a wrong argument; 3 the
data does not cover the request (decision I1: a candidate board without
data, i.e. without the build data boards/<board>/build.yaml (only
nrf52840dk, decision I2), for an alias the board it stands for; BOARDSDIRS
set; DEPENDENCY_DEBUG; MAKEFLAGS, MFLAGS or
MAKEFILES in the environment; an application without data). Nothing is
written before every exit 3 check has passed. Make keeps the target for
everything outside the data (R3).
"""

from __future__ import annotations

import argparse
import locale
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
for _sub in ("resolver", "cmake_gen"):
    if os.path.join(TOOLS, _sub) not in sys.path:
        sys.path.insert(0, os.path.join(TOOLS, _sub))

# pylint: disable=wrong-import-position
import environment as E  # noqa: E402  (dist/tools/cmake_gen)
import pipeline  # noqa: E402
import plan as P  # noqa: E402
import resolver  # noqa: E402
from evaluate import OutOfScope, ResolveError, RIOTBASE, rel  # noqa: E402
from variables import COMMAND_LINE, unique  # noqa: E402

GOAL = "info-boards-supported"
MARKER = ".INFO_BOARDS_SUPPORTED"
HOW = "run `make info-boards-supported`"
# the data of a board: the build data of step G3-1 (decision I2)
BOARD_DATA = "build.yaml"
# the locale `sort` collates with
LOCALE_VARIABLES = ("LC_ALL", "LC_COLLATE", "LANG")


# --- makefiles/boards.inc.mk ---------------------------------------------------------
def all_boards(dirs: list) -> list:
    """ALLBOARDS (boards.inc.mk:8, :11-14): the directories in each of
    BOARDSDIRS except `common`, sorted, without duplicates."""
    names = set()
    for directory in dirs:
        if not os.path.isdir(directory):
            continue
        for name in os.listdir(directory):
            if not name.startswith(".") and name != "common" \
                    and os.path.isdir(os.path.join(directory, name)):
                names.add(name)
    return sorted(names)


# --- exit 3 ---------------------------------------------------------------------------
def check_top(v):
    """What the top-level make does that is not converted to data."""
    if v.defined("BOARDSDIRS"):
        raise OutOfScope(f"BOARDSDIRS is set ({v.get('BOARDSDIRS').strip()}); {HOW}")
    if v.get("DEPENDENCY_DEBUG").strip():
        raise OutOfScope("DEPENDENCY_DEBUG is set: the sub-makes would write the "
                         f"dependency files (info-global.inc.mk:68-70); {HOW}")


def check_board(dirs: list, board: str, aliases: dict):
    """Decisions I1, I2: a candidate board must be in the data; for an alias
    the board it stands for (its sub-make resolves that board,
    makefiles/board_alias.inc.mk). A board without directory is left to the
    resolution (Make's error, exit 2)."""
    name = board
    if board in aliases:
        board = aliases[board]
        name = f"{name} (alias of {board})"
    found = [d for d in dirs if os.path.isdir(os.path.join(d, board))]
    if not found:
        return
    boarddir = os.path.normpath(os.path.join(found[0], board))
    data = os.path.join(RIOTBASE, "boards", board, BOARD_DATA)
    if boarddir != os.path.dirname(data) or not os.path.isfile(data):
        raise OutOfScope(f"board {name} is not in the data ({rel(data)} does not exist); "
                         f"{HOW}")


# --- the top-level make ------------------------------------------------------------------
def evaluate_top(app_dir: str, variables: dict, environ: dict) -> dict:
    """The top-level make: candidates, BOARDS of the command line, BINDIRBASE
    and the environment of the sub-makes."""
    E.check_environment(environ, HOW)              # MAKEFLAGS, MFLAGS, MAKEFILES
    ev = resolver._evaluator(app_dir, variables, environ)  # pylint: disable=protected-access
    v = ev.v
    top = {}

    def build_system():
        pipeline.prelude(ev, board=False)                                     # Makefile.include
        check_top(v)
        dirs = v.words("EXTERNAL_BOARD_DIRS") + v.words("RIOTBOARD")         # boards.inc.mk:3
        if not v.defined("BOARDS"):
            v.set_words("BOARDS", all_boards(dirs))                          # boards.inc.mk:17
        if v.origin("BOARDS") == COMMAND_LINE:   # `BOARDS :=` cannot change it
            top["fixed"] = v.get("BOARDS").lstrip()
            boards = v.words("BOARDS")
        else:
            top["fixed"] = None
            boards = pipeline.candidate_boards(v, v.words("BOARDS"))         # :14-15
            v.set_words("BOARDS", boards)
        top["candidates"] = unique(boards)       # Make builds a prerequisite once (:17, :137)
        top["dirs"] = dirs
        top["aliases"] = pipeline.board_aliases(v)
        P.directories(v)                                                      # :67-68
        top["bindirbase"] = v.get("BINDIRBASE").strip()
    resolver._run_application(ev, build_system)  # pylint: disable=protected-access
    # the sub-makes get the variables of the environment with their value
    # in the top-level make (and the command line variables, `variables`)
    top["environ"] = E.child_environment(environ, E.exported(v, environ),
                                         E.withheld(v, environ))
    top["messages"] = [list(m) for m in ev.messages]
    return top


# --- sort | xargs echo ---------------------------------------------------------------------
def collation(environ: dict) -> str:
    """The locale `sort` collates with (POSIX: LC_ALL, LC_COLLATE, LANG)."""
    for name in LOCALE_VARIABLES:
        if (environ or {}).get(name):
            return environ[name]
    return "C"


def sort_lines(lines: list, name: str) -> list:
    """`sort` of GNU coreutils: strcoll in the locale `name` (C if it is
    not available), equal lines by their bytes (decision I4)."""
    old = locale.setlocale(locale.LC_COLLATE)
    try:
        try:
            locale.setlocale(locale.LC_COLLATE, name)
        except locale.Error:
            locale.setlocale(locale.LC_COLLATE, "C")
        return sorted(lines, key=lambda line: (locale.strxfrm(line),
                                                line.encode("utf-8", "surrogateescape")))
    finally:
        locale.setlocale(locale.LC_COLLATE, old)


def output(lines: list, environ: dict) -> str:
    """`sort | xargs echo`: the words of the sorted lines on one line."""
    return " ".join(word for line in sort_lines(lines, collation(environ))
                    for word in line.split())


# --- the file ----------------------------------------------------------------------------
def reset(path: str):
    """info-global.inc.mk:129-132: rm -rf, mkdir -p, touch."""
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.remove(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8"):
        pass


def append(path: str, line: str):
    """info-global.inc.mk:159-161: `echo '$(BOARDS) ' >> …`."""
    with open(path, "a", encoding="utf-8") as file:
        file.write(line + " \n")


# --- the command ---------------------------------------------------------------------------
def info_boards_supported(app_dir: str, variables: dict, environ: dict, report=None) -> str:
    """`make info-boards-supported`: the line it prints. Writes the file;
    `report` gets the messages of the data."""
    variables = dict(variables)
    top = evaluate_top(app_dir, variables, environ)
    for board in top["candidates"]:
        check_board(top["dirs"], board, top["aliases"])
    lines, error, messages = [], None, list(top["messages"])
    for board in top["candidates"]:                 # the sub-makes, in Make's order
        try:
            supported, notes, real = resolver.board_supported(app_dir, board, variables,
                                                              top["environ"])
        except OutOfScope:                          # nothing is written
            raise
        except ResolveError as err:                 # the sub-make fails: Make stops
            error = err
            break
        messages += notes
        line = top["fixed"] if top["fixed"] is not None else (real if supported else "")
        if line:
            lines.append(line)
    for level, text in messages:
        if report:
            report(text if level == pipeline.RAW else f"{level}: {text}\n")
    path = os.path.join(top["bindirbase"], MARKER)
    reset(path)
    for line in lines:
        append(path, line)
    if error is not None:
        raise error
    with open(path, encoding="utf-8") as file:     # cat
        content = file.read()
    return output(content.split("\n")[:-1], environ)


def parse(argv: list):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=(GOAL,))
    parser.add_argument("-C", dest="app", required=True, help="application directory")
    parser.add_argument("variables", nargs="*", metavar="VAR=VALUE")
    args = parser.parse_intermixed_args(argv)
    variables = {}
    for item in args.variables:
        name = item.split("=", 1)[0]
        if "=" not in item or not E.NAME_RE.match(name):
            parser.error(f"not a variable: {item}")
        variables[name] = item.split("=", 1)[1]
    return args, variables


def main(argv=None) -> int:
    args, variables = parse(sys.argv[1:] if argv is None else argv)
    try:
        line = info_boards_supported(os.path.abspath(args.app), variables, dict(os.environ),
                                     lambda message: sys.stderr.write(message))
    except OutOfScope as err:
        print(f"error: {err}", file=sys.stderr)
        return 3
    except ResolveError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    except OSError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
