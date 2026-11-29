#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Reset the board of an application without Make, from data only (step
G2A-2).

  reset.py -C <app> BOARD=<board> [-n] [--print-env] [VAR=VALUE…]
      run the reset command of the programmer (PROGRAMMER_RESET: RESET with
      RESET_FLAGS, or through dist/tools/programmer/programmer.py when
      USE_PROGRAMMER_WRAPPER_SCRIPT=1) with the environment Make gives it, as
      `make reset` does. -n: print the commands, run nothing (as `make -n`);
      --print-env: print the variables the reset program gets from the build
      system. Nothing is built, nothing is flashed.

Inputs: the YAML data of the repository (resolver G0-2, build data G3-1,
flash data G3-2, terminal and debugger data G2B-1 with RESET and RESET_FLAGS
of each programmer, the reset command of this step in
makefiles/tools/programmer.debug.yaml) and, as for Make, the variables of
the environment. This program is thin: the evaluation is the one of
dist/tools/term/term.py (flash evaluator of dist/tools/flash plus the
debugger data), the export rule, check_cmd, the colours and the run are
term.py's, the programmer check debug.py's, the warning of an unsupported
programmer flash.py's. Nothing here runs make, opens a Make file or parses
Make syntax. Exit status (as Make): 0; 2 the reset program is missing or
fails, or an error of the configuration (Make's `$(error)`, e.g. missing
features, an unknown programmer); 3 the request is outside the data (a
programmer without debugger data such as pyocd, IOTLAB_NODE, EMULATE=1, a
board without terminal data such as native64, MAKEFLAGS, MFLAGS or
MAKEFILES in the environment).

What is algorithm (this file) and what it replaces (Make file:line, base
c9ba998c71):

  plan_reset          Makefile.include:718-720 (`reset:` without
                      prerequisites, check_cmd :571-575, `$(PROGRAMMER_RESET)`),
                      :470-472 (`$(error FLASHFILE is not defined …)` for every
                      goal), :336 (unsupported programmer warning)
"""

from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "debug"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "term"))

# pylint: disable=wrong-import-position
import term as TM  # noqa: E402  (sets up the import path)
import debug as DB  # noqa: E402
import flash as FL  # noqa: E402
import environment as E  # noqa: E402
from buildeval import OutOfScope, ResolveError  # noqa: E402

GOAL = "reset"
WHAT = "the reset program"     # the messages of exit 3: "… with make"


def recipe(v, isatty=os.isatty) -> tuple:
    """The two lines of `reset` (Makefile.include:718-720) as Make runs them
    (`@` hides a line, as the `@` of the wrapper's PROGRAMMER_RESET) and the
    shell that runs them."""
    red, reset, echo, sh = TM.colours(v, isatty)
    prog = v.get("RESET")
    check = (f"@command -v {prog} >/dev/null 2>&1 || {{ {echo} '{red}Reset program {prog} "
             f"is required but not found in PATH.  Aborting.{reset}'; exit 1;}}")
    return [check, v.get("PROGRAMMER_RESET")], sh


def plan_reset(app_dir: str, variables: dict, environ: dict, report=None,
               isatty=os.isatty) -> dict:
    """What `make reset` does: the recipe lines, the variables the reset
    program gets and Make's warnings (passed to `report` in Make's order,
    before a configuration error)."""
    ev = TM.evaluate(app_dir, variables, environ, goals=(GOAL,), what=WHAT, termdeps=False)
    v = ev.v
    DB.check_programmer(v)
    messages = [f"{level}: {text}" for level, text in ev.messages if level == "warning"]
    warning = FL.supported_warning(v)
    if warning:
        messages.append(f"warning: {warning}")
    for message in messages if report else []:
        report(message)
    if not v.get("FLASHFILE").strip():          # Makefile.include:470-472
        raise ResolveError(f"FLASHFILE is not defined for this board: {v.get('BOARD').strip()}")
    lines, sh = recipe(v, isatty)
    return {"recipe": lines, "shell": sh, "env": TM.terminal_environment(ev, GOAL, environ),
            "unset": E.withheld(v, environ), "messages": messages,
            "programmer": v.get("PROGRAMMER").strip(), "data": ev.term_read}


# --- command line ---------------------------------------------------------------------
def parse(argv: list):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-C", dest="app", help="application directory")
    parser.add_argument("-n", "--dry-run", action="store_true", help="print, run nothing")
    parser.add_argument("--print-env", action="store_true",
                        help="print the variables the reset program gets")
    parser.add_argument("variables", nargs="*", metavar="VAR=VALUE")
    args = parser.parse_intermixed_args(argv)
    variables = {}
    for item in args.variables:
        if "=" not in item:
            parser.error(f"not a variable: {item}")
        name, value = item.split("=", 1)
        variables[name] = value
    if not args.app or "BOARD" not in variables:
        parser.error("reset needs -C <application> and BOARD=<board>")
    return args, variables


def main(argv=None) -> int:
    args, variables = parse(sys.argv[1:] if argv is None else argv)
    try:
        result = plan_reset(args.app, variables, dict(os.environ),
                            lambda message: print(message, file=sys.stderr))
    except OutOfScope as err:
        print(f"error: {err}", file=sys.stderr)
        return 3
    except ResolveError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    if args.print_env:
        for name in sorted(result["env"]):
            print(f"{name}={result['env'][name]}")
        return 0
    if args.dry_run:
        for line in result["recipe"]:
            print(FL.shown(line))
        return 0
    return TM.run(result)


if __name__ == "__main__":
    sys.exit(main())
