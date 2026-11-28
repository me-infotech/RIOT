# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""The variables of the environment as GNU Make (4.3, without `-e`) takes
them; shared by the commands without Make (build, flash, bindist, clean,
distclean, term, debug, test).

  import_environment  every variable of the environment becomes a variable
                      of origin `environment` (recursive): `?=` keeps it,
                      `=`/`:=` replace it, `+=` appends to it, a command line
                      variable wins over it
  exported            Make exports every variable it took from the
                      environment to recipes and sub-makes, with Make's value,
                      also when a Make file replaced it, unless a Make file
                      unexports it (BUILD_UNEXPORTED; withheld: then it is
                      removed from the recipe's environment)
  check_environment   what the data cannot follow (exit 3, decisions of
                      2026-11-22 and 2026-11-28):
    check_makeflags   MAKEFLAGS or MFLAGS in the environment (a call from
                      inside make): Make merges their options and variables
    check_makefiles   MAKEFILES in the environment: Make reads the Make files
                      it names before the others (GNU Make manual 3.4)

Deviation (documented, decision of 2026-11-28): a value is expanded with the
data's `${NAME}` syntax only; Make also expands `$(NAME)` and functions in a
value of the environment when the variable is used.
"""

from __future__ import annotations

import re

from buildeval import OutOfScope
from evaluate import UNEXPORTED  # noqa: F401  (also for plan.py)

ENVIRONMENT = "environment"
# variables of the environment GNU Make does not take as its own
NOT_IMPORTED = {"SHELL", "MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEFILES", "MAKEOVERRIDES",
                "CURDIR", "MAKECMDGOALS", "MAKE_TERMOUT", "MAKE_TERMERR"}
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def imported(name: str) -> bool:
    return bool(NAME_RE.match(name)) and name not in NOT_IMPORTED


def import_environment(v, environ: dict):
    """Make's variables of the environment (recursive, origin environment);
    called before the command line variables are set."""
    for name, value in (environ or {}).items():
        if imported(name):
            v.set(name, value, "recursive", origin=ENVIRONMENT)


def exported(v, environ: dict) -> dict:
    """The variables of the environment with their value in Make, as Make
    exports them to recipes and sub-makes."""
    unexported = v.words(UNEXPORTED)
    return {name: v.get(name) for name in (environ or {})
            if imported(name) and v.defined(name) and name not in unexported}


def withheld(v, environ: dict) -> list:
    """The variables of the environment a Make file unexports: Make removes
    them from the environment of its recipes."""
    unexported = v.words(UNEXPORTED)
    return [name for name in (environ or {}) if imported(name) and name in unexported]


def child_environment(environ: dict, make_env: dict, unset: list) -> dict:
    """The environment of a recipe: the environment of this process, the
    variables Make adds or changes (`make_env`), without `unset`."""
    env = dict(environ)
    env.update(make_env)
    for name in unset:
        env.pop(name, None)
    return env


def check_environment(environ: dict, how: str):
    """Exit 3 for what Make would take from the environment and the data
    cannot follow (`how`: what to run instead, e.g. "build with make")."""
    check_makeflags(environ, how)
    check_makefiles(environ, how)


def check_makefiles(environ: dict, how: str):
    """MAKEFILES in the environment: Make reads those Make files first;
    they are no data (exit 3)."""
    value = (environ or {}).get("MAKEFILES", "").strip()
    if value:
        raise OutOfScope(f"MAKEFILES is set in the environment ({value}): GNU Make would read "
                         f"these Make files first, they are not converted to data; unset it "
                         f"or {how}")


def check_makeflags(environ: dict, how: str):
    """MAKEFLAGS or MFLAGS in the environment: exit 3 (`how`: what to run
    instead, e.g. "build with make")."""
    for name in ("MAKEFLAGS", "MFLAGS"):
        if (environ or {}).get(name, "").strip():
            raise OutOfScope(f"{name} is set in the environment ({environ[name].strip()}); "
                             f"{how}")
