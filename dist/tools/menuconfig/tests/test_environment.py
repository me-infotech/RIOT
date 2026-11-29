#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""V1-V4: the environment of genconfig.py and riot_menuconfig.py against
what a recorder in their place got from GNU Make (decision M6: Make's export
set, computed as flash.py computes the flasher's).

V1 per program call (genconfig.py for out.config in the parent make,
   riot_menuconfig.py, genconfig.py for autoconf.h in the sub-make, which
   sees the parent's exports: duplicated flags as in Make): every variable
   the tool passes has Make's value; none is passed that Make does not pass
V2 every variable the Kconfig files ($(APPDIR), $(BOARDDIR), $(RIOTBOARD),
   $(RIOTCPU), $(CPU), $(CPU_FAM), $(BOARD), $(OS), $(PKGDIRBASE), the
   generated files) and Kconfiglib (KCONFIG_AUTOHEADER_HEADER) read is
   there with Make's value
V3 the limits, asserted exactly so that a change shows: Make's own variables
   (MAKEFLAGS, MFLAGS, MAKELEVEL, MAKE_TERMOUT, MAKE_TERMERR) are not passed
   (as term, debug, reset); the variables Make exports that the data does
   not hold (DATA_GAP: defined in Make files that are no data) are missing;
   the values of WHITESPACE differ in blanks only (the data's lists)
V4 live: menuconfig.py with a recorder as MENUCONFIG (no terminal needed)
   gives riot_menuconfig.py Make's arguments, PWD (the application
   directory), KCONFIG_CONFIG and the environment of V1-V3
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import sample as S  # noqa: E402

sys.path.insert(0, S.TOOL)
import menuconfig as M  # noqa: E402

# what the Kconfig files and Kconfiglib read from the environment
KCONFIG_READS = ("APPDIR", "BOARD", "BOARDDIR", "CPU", "CPU_FAM", "OS", "PKGDIRBASE",
                 "RIOTBOARD", "RIOTCPU", "KCONFIG_GENERATED_DEPENDENCIES",
                 "KCONFIG_EXTERNAL_MODULE_CONFIGS", "KCONFIG_EXTERNAL_PKG_CONFIGS",
                 "KCONFIG_AUTOHEADER_HEADER", "KCONFIG_SYNC_DIR",
                 "KCONFIG_GENERATED_AUTOCONF_HEADER_C", "SHOULD_RUN_KCONFIG", "TERM")
# exported by Make, not held by the data (Make files that are no data, e.g.
# makefiles/docker.inc.mk, Makefile.include:62 RIOTKCONFIG,
# makefiles/setup_dirs.test.inc.mk:5 PYTHONPATH),
# or defined empty in Make and undefined in the data
DATA_GAP = {
    "ARCHIVES", "BIN_USEMODULE", "CARGO_TARGET_DIR", "CCASEXFLAGS", "CCASUWFLAGS",
    "CXXINCLUDES", "DISABLE_MODULE", "DLCACHE", "DOCKER_BUILD_ROOT", "DOCKER_ENV_VARS",
    "DOCKER_ENV_VARS_ALWAYS", "DOCKER_IMAGE", "DOCKER_MAKECMDGOALS",
    "DOCKER_MAKECMDGOALS_POSSIBLE", "DOWNLOAD_TO_FILE", "EXTERNAL_BOARD_DIRS", "FLAGS_FOR_AFL",
    "GCC_CXX_INCLUDES", "GCC_C_INCLUDES", "GENSRC", "IMAGE_HDR_SIZE", "INSIDE_DOCKER",
    "LTOFLAGS", "NATIVEINCLUDES", "OBJDUMPFLAGS", "OFLAGS", "PYTHONPATH",
    "RCFLAGS_WRITE_SARIF", "RIOTKCONFIG", "RIOTPROJECT", "RIOT_TEST_HASH_DIR", "RUSTFLAGS",
    "SIZEFLAGS", "TARGET_ARCH_LLVM", "UNDEF", "UNZIP_HERE"}
# the shell of a recipe line sets PWD; KCONFIG_CONFIG is the shell assignment
# of the menuconfig line (both only in a real run, V4)
SHELL = {"PWD", "KCONFIG_CONFIG"}
# lists of the data whose blanks differ from Make's (empty words dropped)
WHITESPACE = {"FEATURES_REQUIRED", "INCLUDES"}


def calls(body: list) -> list:
    """[(program line, {name: value})] of a golden environment section."""
    out = []
    for line in body[1:]:
        if line.startswith("program "):
            out.append((line, {}))
        elif "=" in line:
            name, value = line.split("=", 1)
            out[-1][1][name] = json.loads(value)
    return out


def golden_calls(app: str, session: str, s: dict) -> list:
    sections = S.read_golden(S.golden_path(app))[1]
    return calls(sections[S.title(session, s, S.APPS[app], "environment")])


def compare(test, make: dict, tool: dict, extra_allowed=()):
    """V1-V3 for one program call."""
    missing = set(make) - set(tool)
    test.assertEqual(sorted(set(tool) - set(make) - set(extra_allowed)), [])       # V1
    test.assertEqual(sorted(missing - DATA_GAP - set(M.MAKE_OWN) - SHELL), [])       # V3
    test.assertTrue(set(M.MAKE_OWN) & set(make))            # Make adds them, we do not
    test.assertEqual(sorted(set(M.MAKE_OWN) & set(tool)), [])
    for name in sorted(set(make) & set(tool) - set(extra_allowed)):
        if name in WHITESPACE:
            test.assertEqual(tool[name].split(), make[name].split(), name)
        else:
            test.assertEqual(tool[name], make[name], name)                           # V1
    for name in KCONFIG_READS:                                                       # V2
        test.assertIn(name, tool)


@unittest.skipUnless(S.kconfiglib_present(), S.SKIP_REASON)
class InProcessTest(unittest.TestCase):
    """V1-V3: the environments menuconfig.py computes for the three calls."""

    def test_all_environment_sessions(self):
        for app in S.APPS:
            for session, steps in S.sessions(app, S.ENV_SESSIONS).items():
                for s in steps:
                    self.check(app, session, s)

    def check(self, app, session, s):
        golden = golden_calls(app, session, s)
        programs = [g[0].split()[1] for g in golden]
        # bindist: the sub-make's USEMODULE (BIN_USEMODULE twice) changes
        # Kconfig.dep, so Make remakes out.config there as well
        self.assertIn(programs, (["genconfig.py", "riot_menuconfig.py", "genconfig.py"],
                                 ["genconfig.py", "riot_menuconfig.py", "genconfig.py",
                                  "genconfig.py"]))
        with tempfile.TemporaryDirectory() as tmp:
            run = S.Run(S.RIOTBASE, S.APPS[app], tmp)
            environ = run.env(s)
            variables = {"BOARD": S.BOARD, "BINDIRBASE": run.bindirbase, **s["vars"]}
            with mock.patch.dict(os.environ, environ, clear=True):    # the probes' shell
                parent = M.plan(os.path.join(S.RIOTBASE, S.APPS[app]), variables, environ)
                sub = M.sub_make(parent, environ)
            envs = [M.child_environment(environ, parent)] * 2 \
                + [M.child_environment(environ, sub)] * (len(golden) - 2)
            for (prog, make), env in zip(golden, envs):
                with self.subTest(app=app, session=session, call=prog[:40]):
                    compare(self, make, {k: run.norm(v) for k, v in env.items()})
            # the sub-make sees the parent's exports: Make's duplicated flags
            self.assertEqual(golden[-1][1]["RUSTFLAGS"], "-Cpanic=abort -Cpanic=abort")
            self.assertNotEqual(envs[-1]["ASFLAGS"], envs[0]["ASFLAGS"])

    def test_detector_finds_differences(self):
        """compare() fails for a wrong value, an extra variable, a passed
        MAKEFLAGS and a missing Kconfig variable (negative samples)."""
        make = {n: "x" for n in KCONFIG_READS}
        make.update(MAKEFLAGS="-r", MAKELEVEL="1")
        good = {n: "x" for n in KCONFIG_READS}
        compare(self, make, good)
        for bad in ({**good, "APPDIR": "y"}, {**good, "NEW": "1"}, {**good, "MAKEFLAGS": "-r"},
                    {k: v for k, v in good.items() if k != "BOARDDIR"}):
            with self.subTest(bad=sorted(set(bad.items()) - set(good.items()))):
                with self.assertRaises(AssertionError):
                    compare(self, make, bad)


RECORDER = """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["G2A_ENV_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"prog": "riot_menuconfig.py", "argv": sys.argv[1:],
                          "env": dict(os.environ)}) + "\\n")
"""


@unittest.skipUnless(S.kconfiglib_present(), S.SKIP_REASON)
class LiveTest(unittest.TestCase):
    """V4."""

    def test_menuconfig_program(self):
        for app in S.APPS:
            s = S.ENV_SESSIONS["env"][1][0]
            golden = golden_calls(app, "env", s)
            with tempfile.TemporaryDirectory() as tmp:
                run = S.Run(S.RIOTBASE, S.APPS[app], tmp)
                recorder = os.path.join(tmp, "menuconfig-recorder")
                with open(recorder, "w", encoding="utf-8") as file:
                    file.write(RECORDER)
                os.chmod(recorder, 0o755)
                res = subprocess.run(run.tool_argv(s) + [f"MENUCONFIG={recorder}"], cwd=S.RIOTBASE,
                                     env=run.env(s), capture_output=True, text=True,
                                     stdin=subprocess.DEVNULL, check=False)
                self.assertEqual(res.returncode, 0, res.stderr[-2000:])
                (prog, env), = calls(["## exit: 0"] + run.environment_lines())
                g_prog, g_env = golden[1]
                with self.subTest(app=app):
                    self.assertEqual(prog, g_prog)
                    compare(self, g_env, env, extra_allowed=("MENUCONFIG",))
                    for name in SHELL:
                        self.assertEqual(env[name], g_env[name])
                    self.assertEqual(env["PWD"], f"@RIOTBASE@/{S.APPS[app]}")


if __name__ == "__main__":
    unittest.main()
