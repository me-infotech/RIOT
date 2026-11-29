#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Configure an application with Kconfig's menuconfig without Make, from
data only (step G2A-3).

  menuconfig.py -C <app> BOARD=<board> [-n] [--print-env] [VAR=VALUE…]
      do what `make menuconfig` does: write the Kconfig inputs of the
      application into Make's GENERATED_DIR <BINDIR>/generated (Kconfig.dep,
      env.config, Kconfig.external_modules, Kconfig.external_pkgs, each only
      when its content changes), (re)generate out.config with genconfig.py
      when Make would, open menuconfig (riot_menuconfig.py) on out.config and
      then write autoconf.h and deps/ when out.config is newer. -n: as `make
      -n menuconfig` (the inputs and out.config are still written, as Make
      remakes its included out.config also under -n; menuconfig and the
      header are only printed); --print-env: print the variables the
      Kconfig programs get from the build system. Nothing is built.

Inputs: the YAML data of the repository (as reset, step G2A-2: resolver,
build, flash, terminal and debugger data, which give Make's export set),
the variables of the environment and the command line, and Kconfiglib of
dist/tools/kconfiglib (kconfiglib.py and menuconfig.py are not in git; Make
downloads them, here they must be present). The Kconfig programs are the
ones Make runs (lazysponge.py, genconfig.py, riot_menuconfig.py), with the
recipe lines of makefiles/kconfig.mk; which Kconfig files out.config was
made from comes from Kconfiglib's API (kconfig_files.py), not from
out.config.d (Make syntax, still written by genconfig.py for Make). Nothing
here runs make, opens a Make file or parses Make syntax.

Exit status (as Make): 0; 2 a Kconfig program fails (genconfig.py on a
configuration error, menuconfig without a terminal) or an error of the
configuration (Make's `$(error)`); 3 the request is outside the data:
Kconfiglib missing (Make would download it), *.config or Kconfig in the
application directory, external modules or packages with a Kconfig file,
KCONFIG_CPU_CONFIG/KCONFIG_BOARD_CONFIG/KCONFIG_ADD_CONFIG, more than one
RIOT_CONFIG_* variable, CONFIG_* variables in the environment,
SHOULD_RUN_KCONFIG on the command line, MERGE_SOURCES given, and what is
outside the data of reset (MAKEFLAGS, MFLAGS, MAKEFILES, programmers
without data, IOTLAB_NODE, EMULATE=1, boards without data).

What is algorithm (this file) and what it replaces (Make file:line, base
1b0c1c1499):

  kconfig_mk          makefiles/kconfig.mk:1-125 with SHOULD_RUN_KCONFIG := 1
                      (:97-99, goal menuconfig), makefiles/tools/kconfiglib.inc.mk:1-4:
                      the fixed values are data (makefiles/kconfig.build.yaml,
                      makefiles/tools/kconfiglib.build.yaml; Make includes the
                      generated kconfig.build.mk, kconfiglib.build.mk; the header
                      text as schema 5 `lines`), SHOULD_RUN_KCONFIG and
                      MERGE_SOURCES stay algorithm
  check_scope         kconfig.mk:66-72 (MERGE_SOURCES), :94-95, :164-197;
                      kconfiglib.inc.mk:9-15 (download of Kconfiglib)
  recipes             kconfig.mk:75-76 (GENERATED_DIR), :150-162 (Kconfig.dep,
                      env.config), :170-197 (external modules and packages),
                      :215-223 (out.config), :232-239 (autoconf.h), :135-137
                      (menuconfig)
  make_pass           Make's remaking of the included out.config (kconfig.mk:119,
                      GNU Make manual 3.5): the FORCE prerequisites, out.config
                      when one of its prerequisites is newer (the Kconfig files
                      of the last genconfig.py run included), a restart after it
  plan / run          the parent make, the recipe of menuconfig, the sub-make of
                      :137 (`$(MAKE) autoconf.h`) with the environment Make
                      exports to it
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "term"))

# pylint: disable=wrong-import-position
import term as TM  # noqa: E402  (sets up the import path)
import flash as FL  # noqa: E402
import environment as E  # noqa: E402
import plan as P  # noqa: E402
from buildeval import OutOfScope, ResolveError, rel, RIOTBASE  # noqa: E402

GOAL = "menuconfig"
WHAT = "menuconfig"              # the messages of exit 3: "… with make"
KCONFIG_FILES = os.path.join(HERE, "kconfig_files.py")
# the data of kconfig.mk and kconfiglib.inc.mk (step G2A-3, decision A1)
KCONFIG_DATA = os.path.join(RIOTBASE, "makefiles", "kconfig.build.yaml")
KCONFIGLIB_DATA = os.path.join(RIOTBASE, "makefiles", "tools", "kconfiglib.build.yaml")
# what kconfig.mk exports itself (:68 of this tree); the exports of the data
# reach the environment through BUILD_EXPORTED
EXPORTS = ("SHOULD_RUN_KCONFIG",)
# Make's own variables of a recipe's environment, not passed on (as term,
# debug, reset: decision option B of G2B-3)
MAKE_OWN = ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKE_TERMOUT", "MAKE_TERMERR")
MAX_RESTARTS = 10


# --- kconfig.mk -------------------------------------------------------------------------
def quiet_variables(v):
    """Makefile.include:268-275 and :375-379 (no data, read by the recipes of
    kconfig.mk; exported, makefiles/vars.build.yaml): Q, QUIETER, QQ."""
    v.set("QUIETER", "0", "conditional")
    v.set("Q", "@" if v.get("QUIET").strip() == "1" else "", "simple")
    v.set("QQ", "@" if v.get("QUIETER").strip() == "1" else "", "simple")


def kconfig_mk(ev):
    """makefiles/kconfig.mk (included at Makefile.include:291) for the goal
    menuconfig, in Make's order: its fixed values, the header text of
    autoconf.h included, are build data (makefiles/kconfig.build.yaml, section
    values, kconfig.mk:5-6 of this tree; the programs
    makefiles/tools/kconfiglib.build.yaml, kconfiglib.inc.mk:4), then what
    stays algorithm: SHOULD_RUN_KCONFIG := 1 (:53-55, base :97-99), then
    CFLAGS of section flags (:81-82). A command line variable wins, `?=`
    keeps a value of the environment, as the data's flavours say."""
    v = ev.v
    quiet_variables(v)
    ev.run_file(KCONFIG_DATA, sections=("values",))
    ev.run_file(KCONFIGLIB_DATA)
    v.set("SHOULD_RUN_KCONFIG", "1", "simple")
    ev.run_file(KCONFIG_DATA, sections=("flags",))


def kconfig_environment(v) -> dict:
    """kconfig.mk's own export (SHOULD_RUN_KCONFIG) with its value in Make."""
    return {name: v.get(name) for name in EXPORTS}


# --- scope ------------------------------------------------------------------------------
def kconfiglib_missing(v) -> list:
    """kconfiglib.inc.mk:9-15: Make downloads Kconfiglib (menuconfig.py,
    kconfiglib.py; git-ignored) when BASE_MENUCONFIG is missing."""
    base = v.get("BASE_MENUCONFIG").strip()
    lib = os.path.join(os.path.dirname(v.get("GENCONFIG").strip()), "kconfiglib.py")
    return [path for path in (base, lib) if not os.path.isfile(path)]


def riot_config_names(v) -> list:
    """kconfig.mk:156: the variables RIOT_CONFIG_* of Make (environment,
    command line, data)."""
    return sorted(name for name in v.names() if name.startswith("RIOT_CONFIG_"))


def external_kconfigs(v, name: str, dirs: str) -> list:
    """kconfig.mk:165-166, :183-184: `?= $(sort $(foreach dir,…,$(wildcard
    $(dir)/*/Kconfig)))`."""
    if v.defined(name):
        return v.words(name)
    found = set()
    for directory in v.words(dirs):
        found.update(glob.glob(os.path.join(directory, "*", "Kconfig")))
    return sorted(found)


def check_scope(v, variables: dict, environ: dict):
    """What the data cannot follow: exit 3 (decisions M2, M5 of 2026-11-22)."""
    missing = kconfiglib_missing(v)
    if missing:
        raise OutOfScope(f"Kconfiglib is missing ({', '.join(rel(p) for p in missing)}): "
                         "Make downloads it first (`make -C dist/tools/kconfiglib`); run "
                         "menuconfig with make")
    appdir = v.get("APPDIR").strip()
    found = sorted(glob.glob(os.path.join(appdir, "*.config")))
    found += [p for p in (os.path.join(appdir, "Kconfig"),) if os.path.exists(p)]
    if found:
        raise OutOfScope(f"{', '.join(rel(p) for p in found)}: configuration files of the "
                         "application are not converted to data; run menuconfig with make")
    for name, dirs in (("EXTERNAL_MODULE_KCONFIGS", "EXTERNAL_MODULE_DIRS"),
                       ("EXTERNAL_PKG_KCONFIGS", "EXTERNAL_PKG_DIRS")):
        files = external_kconfigs(v, name, dirs)
        if files:
            raise OutOfScope(f"{name} ({' '.join(rel(f) for f in files)}): Kconfig files of "
                             "external modules and packages are not converted to data; run "
                             "menuconfig with make")
    for name in ("KCONFIG_CPU_CONFIG", "KCONFIG_BOARD_CONFIG", "KCONFIG_ADD_CONFIG"):
        if v.get(name).strip():
            raise OutOfScope(f"{name}={v.get(name).strip()}: configuration files of boards "
                             "and CPUs are not converted to data; run menuconfig with make")
    names = riot_config_names(v)
    if len(names) > 1:
        raise OutOfScope(f"{' '.join(names)}: with more than one RIOT_CONFIG_* variable "
                         "Make writes env.config in the order of its variable table, "
                         "which is not reproduced; run menuconfig with make")
    config = sorted(n for n in environ or {} if n.startswith("CONFIG_") and E.imported(n))
    if config:
        raise OutOfScope(f"{' '.join(config)} in the environment: Make takes their value from "
                         "out.config (kconfig.mk:119), which is not read; run menuconfig "
                         "with make")
    if "SHOULD_RUN_KCONFIG" in variables:
        raise OutOfScope("SHOULD_RUN_KCONFIG on the command line replaces kconfig.mk's "
                         "`SHOULD_RUN_KCONFIG := 1`; run menuconfig with make")
    if v.origin("MERGE_SOURCES") not in (None, "file"):
        raise OutOfScope("MERGE_SOURCES is given; run menuconfig with make")


# --- the recipes of kconfig.mk ------------------------------------------------------------
def env_config_words(v) -> list:
    """kconfig.mk:156 KCONFIG_ENV_CONFIG: `$(patsubst RIOT_%,%,$(foreach v,
    <RIOT_CONFIG_*>,$(v)=$($(v))))`, word by word as Make does."""
    words = []
    for name in riot_config_names(v):
        words += f"{name}={v.get(name)}".split()
    return [w[len("RIOT_"):] if w.startswith("RIOT_") else w for w in words]


def merge_sources(v) -> str:
    """kconfig.mk:66-72 (recursive `+=`: one blank between the six parts)."""
    appdir = v.get("APPDIR").strip()
    parts = [v.get("KCONFIG_CPU_CONFIG"), v.get("KCONFIG_BOARD_CONFIG"),
             v.get("KCONFIG_ADD_CONFIG")]
    for name in ("app.config", "user.config"):
        path = os.path.join(appdir, name)
        parts.append(path if os.path.exists(path) else "")
    parts.append(v.get("KCONFIG_GENERATED_ENV_CONFIG"))
    return " ".join(parts)


def recipes(v) -> dict:
    """The recipe lines of kconfig.mk, as Make expands them (`$$` is `$`;
    a continuation line loses its leading tab)."""
    q = v.get("Q").strip()
    sponge = f"{v.get('LAZYSPONGE')} {v.get('LAZYSPONGE_FLAGS')}"
    gen, kconfig = v.get("GENCONFIG"), v.get("KCONFIG")
    out, dep = v.get("KCONFIG_OUT_CONFIG"), v.get("KCONFIG_GENERATED_DEPENDENCIES")
    header, sync = v.get("KCONFIG_GENERATED_AUTOCONF_HEADER_C"), v.get("KCONFIG_SYNC_DIR")
    debug = "" if q else "--debug "
    ignore = " --ignore-config-errors" if "1" in v.words("KCONFIG_IGNORE_CONFIG_ERRORS") else ""
    modules = " ".join("USEMODULE_" + m for m in v.words("USEMODULE"))
    pkgs = " ".join("USEPKG_" + p for p in v.words("USEPKG"))

    def external(target: str, kconfigs: list, what: str) -> str:
        files = " ".join(kconfigs)
        return (f"{q}\\\n"
                f"if [ -n \"{files}\" ] ; then  \\\n"
                f"\tprintf \"%s\\n\" {files} \\\n"
                "\t| awk '{ printf \"osource \\\"%s\\\"\\n\", $0 }' \\\n"
                f"\t| {sponge} {target} ; \\\n"
                "else \\\n"
                f"\tprintf \"# no external {what}\" \\\n"
                f"\t| {sponge} {target} ; \\\n"
                "fi")

    return {
        "dir": f"{q}mkdir -p {v.get('GENERATED_DIR')}",                                  # :76
        "Kconfig.dep": (f"{q}printf \"%s \" {modules} {pkgs} \\\n"                      # :151-154
                        "  | awk 'BEGIN {RS=\" \"}{ gsub(\"-\", \"_\", $0); \\\n"
                        "      printf \"config %s\\n\\tbool\\n\\tdefault y\\n\", toupper($0)}' \\\n"
                        f"  | {sponge} {dep}"),
        "env.config": (f"{q}printf \"%s\\n\" {' '.join(env_config_words(v))} \\\n"       # :161-162
                       f"  | {sponge} {v.get('KCONFIG_GENERATED_ENV_CONFIG')}"),
        "Kconfig.external_modules": external(                                           # :171-179
            v.get("KCONFIG_EXTERNAL_MODULE_CONFIGS"),
            external_kconfigs(v, "EXTERNAL_MODULE_KCONFIGS", "EXTERNAL_MODULE_DIRS"), "modules"),
        "Kconfig.external_pkgs": external(                                              # :189-197
            v.get("KCONFIG_EXTERNAL_PKG_CONFIGS"),
            external_kconfigs(v, "EXTERNAL_PKG_KCONFIGS", "EXTERNAL_PKG_DIRS"), "packages"),
        "out.config": (f"{q} {gen} \\\n"                                                 # :217-223
                       f"  --config-out={out} \\\n"
                       f"  --file-list {v.get('KCONFIG_OUT_DEP')} \\\n"
                       f"  --kconfig-filename {kconfig} {debug}\\\n"
                       f"  {ignore} \\\n"
                       f"  --config-sources {merge_sources(v)} && \\\n"
                       f"  touch {out}"),
        "autoconf.h": (f"{q} {gen} \\\n"                                                 # :233-239
                       f"  --header-path {header} \\\n"
                       f"  --sync-deps {sync} \\\n"
                       f"  --kconfig-filename {kconfig} {debug} \\\n"
                       f"   {ignore} \\\n"
                       f"  --config-sources {out} && \\\n"
                       f"  touch {header}"),
        "menuconfig": f"{q}KCONFIG_CONFIG={out} {v.get('MENUCONFIG')} {kconfig}",          # :136
    }


# the FORCE prerequisites of out.config in Make's order (the prerequisites of
# the rule with the recipe, :216, before those of :215)
FORCED = ("Kconfig.dep", "env.config", "Kconfig.external_modules", "Kconfig.external_pkgs")
FORCED_PATHS = {"Kconfig.dep": "KCONFIG_GENERATED_DEPENDENCIES",
                "env.config": "KCONFIG_GENERATED_ENV_CONFIG",
                "Kconfig.external_modules": "KCONFIG_EXTERNAL_MODULE_CONFIGS",
                "Kconfig.external_pkgs": "KCONFIG_EXTERNAL_PKG_CONFIGS"}


# --- planning -----------------------------------------------------------------------------
def evaluate(app_dir: str, variables: dict, environ: dict):
    """The variables of Make for menuconfig: reset's evaluation (Make's export
    set) with kconfig.mk at Makefile.include:291."""
    ev = TM.evaluate(app_dir, variables, environ, goals=(GOAL,), what=WHAT, termdeps=False,
                     hooks={"makefiles/kconfig.mk": kconfig_mk})
    v = ev.v
    check_scope(v, variables, environ)
    messages = [f"{level}: {text}" for level, text in ev.messages if level == "warning"]
    warning = FL.supported_warning(v)
    if warning:
        messages.append(f"warning: {warning}")
    if not v.get("FLASHFILE").strip():          # Makefile.include:470-472, every goal
        raise ResolveError(f"FLASHFILE is not defined for this board: {v.get('BOARD').strip()}")
    env = TM.terminal_environment(ev, GOAL, environ)
    env.update(kconfig_environment(v))
    return {"v": v, "env": env, "unset": E.withheld(v, environ), "messages": messages,
            "recipes": recipes(v), "curdir": v.get("CURDIR").strip(),
            "cmdline": P.command_line(v)}


def child_environment(environ: dict, level: dict) -> dict:
    """The environment of a recipe line of one make (`level`: its evaluation)."""
    env = E.child_environment(environ, level["env"], level["unset"])
    for name in MAKE_OWN:
        env.pop(name, None)
    return env


def plan(app_dir: str, variables: dict, environ: dict) -> dict:
    """The parent make of `make menuconfig` (its sub-make is evaluated when
    it runs, with the environment the parent exports: sub_make)."""
    return evaluate(app_dir, variables, environ)


def sub_make(parent: dict, environ: dict) -> dict:
    """kconfig.mk:137 `$(MAKE) $(KCONFIG_GENERATED_AUTOCONF_HEADER_C)`: a make
    with the parent's environment and command line variables (MAKEFLAGS)."""
    return evaluate(parent["curdir"], parent["cmdline"], child_environment(environ, parent))


# --- running ------------------------------------------------------------------------------
class Runner:
    """Runs recipe lines as Make does: echoed unless `@`, with /bin/sh -c in
    the application directory, stdout flushed first."""

    def __init__(self, environ: dict, dry_run: bool = False, out=None):
        self.environ, self.dry_run = environ, dry_run
        self.out = out or sys.stdout

    def say(self, text: str):
        print(text, file=self.out, flush=True)

    def line(self, level: dict, text: str, execute: bool = True) -> int:
        """Echo `text` unless it starts with `@` (always under -n when it is
        not executed) and run it (`execute`); returns its exit status, a
        signal ends this process by the same signal (as Make)."""
        shown = FL.shown(text)
        if not text.lstrip().startswith("@") or not execute:
            self.say(shown)
        if not execute:
            return 0
        sys.stderr.flush()
        status, sig = TM.run_line(["/bin/sh", "-c", shown], child_environment(self.environ, level),
                                  cwd=level["curdir"])
        if sig is not None:
            TM.die_by(sig)
        return status


def mtime(path: str):
    try:
        return os.stat(path).st_mtime_ns
    except FileNotFoundError:
        return None


def kconfig_files(level: dict, environ: dict) -> list:
    """The Kconfig files of out.config (decision M4): Kconfiglib's
    `kconfig_filenames` for the root Kconfig with the environment of
    genconfig.py; None if Kconfiglib cannot parse it (then out.config is
    remade, and genconfig.py reports the error)."""
    v = level["v"]
    res = subprocess.run([sys.executable, KCONFIG_FILES,
                          os.path.dirname(v.get("GENCONFIG").strip()), v.get("KCONFIG").strip()],
                         env=child_environment(environ, level), cwd=level["curdir"],
                         capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return None
    return json.loads(res.stdout)


def out_config_outdated(level: dict, environ: dict, files_cache: dict) -> bool:
    """Make's rule for out.config (kconfig.mk:215-216 and the list of
    out.config.d): missing, or a prerequisite is newer."""
    v = level["v"]
    target = mtime(v.get("KCONFIG_OUT_CONFIG").strip())
    if target is None:
        return True
    prereqs = [v.get(FORCED_PATHS[name]).strip() for name in FORCED]
    prereqs.append(v.get("GENCONFIG").strip())
    prereqs += merge_sources(v).split()
    if "files" not in files_cache:
        files_cache["files"] = kconfig_files(level, environ)
    if files_cache["files"] is None:
        return True
    prereqs += files_cache["files"]
    for path in prereqs:
        stamp = mtime(path)
        if stamp is None or stamp > target:
            return True
    return False


def make_pass(runner: Runner, level: dict, report, files_cache: dict) -> int:
    """One make (parent or sub-make) up to its goal: Make's messages, the
    FORCE prerequisites of the included out.config, out.config when it is
    outdated, then Make's restart (the same again) until out.config is up to
    date. Returns 0, or 2 when a recipe fails (a failed out.config: Make stops
    with `No rule to make target`)."""
    for _restart in range(MAX_RESTARTS):
        for message in level["messages"]:
            report(message)
        v, lines = level["v"], level["recipes"]
        if not os.path.isdir(v.get("GENERATED_DIR").strip()):
            if runner.line(level, lines["dir"]) != 0:
                return 2
        for name in FORCED:
            if runner.line(level, lines[name]) != 0:
                return 2
        if not out_config_outdated(level, runner.environ, files_cache):
            return 0
        if runner.line(level, lines["out.config"]) != 0:
            return 2
        files_cache.clear()
    raise ResolveError("out.config is remade again and again")


def run(app_dir: str, variables: dict, environ: dict, dry_run: bool = False,
        report=None, out=None) -> int:
    """`make menuconfig` (`make -n menuconfig`)."""
    report = report or (lambda message: print(message, file=sys.stderr))
    parent = plan(app_dir, variables, environ)
    runner = Runner(environ, dry_run, out)
    files_cache: dict = {}
    if make_pass(runner, parent, report, files_cache) != 0:
        return 2
    v = parent["v"]
    if not os.path.exists(v.get("MENUCONFIG").strip()):
        raise ResolveError(f"{v.get('MENUCONFIG').strip()}: no such file (needed by menuconfig)")
    if runner.line(parent, parent["recipes"]["menuconfig"], execute=not dry_run) != 0:
        return 2
    # :137, the sub-make (its command line `make <autoconf.h>` is not printed)
    sub = sub_make(parent, environ)
    if make_pass(runner, sub, report, files_cache) != 0:
        return 2
    sv = sub["v"]
    header = mtime(sv.get("KCONFIG_GENERATED_AUTOCONF_HEADER_C").strip())
    config = mtime(sv.get("KCONFIG_OUT_CONFIG").strip())
    if header is None or (config is not None and config > header):
        if runner.line(sub, sub["recipes"]["autoconf.h"], execute=not dry_run) != 0:
            return 2
    return 0


# --- command line ---------------------------------------------------------------------
def parse(argv: list):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-C", dest="app", help="application directory")
    parser.add_argument("-n", "--dry-run", action="store_true",
                        help="as make -n: print menuconfig and the header, run them not")
    parser.add_argument("--print-env", action="store_true",
                        help="print the variables the Kconfig programs get")
    parser.add_argument("variables", nargs="*", metavar="VAR=VALUE")
    args = parser.parse_intermixed_args(argv)
    variables = {}
    for item in args.variables:
        if "=" not in item:
            parser.error(f"not a variable: {item}")
        name, value = item.split("=", 1)
        variables[name] = value
    if not args.app or "BOARD" not in variables:
        parser.error("menuconfig needs -C <application> and BOARD=<board>")
    return args, variables


def main(argv=None) -> int:
    args, variables = parse(sys.argv[1:] if argv is None else argv)
    environ = dict(os.environ)
    try:
        if args.print_env:
            parent = plan(args.app, variables, environ)
            for name in sorted(parent["env"]):
                print(f"{name}={parent['env'][name]}")
            return 0
        return run(args.app, variables, environ, args.dry_run)
    except OutOfScope as err:
        print(f"error: {err}", file=sys.stderr)
        return 3
    except ResolveError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
