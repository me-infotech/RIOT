#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""X1-X3: requests outside the data exit 3 (decisions M2, M5, M7 of
2026-11-22), with a message and before anything is written.

X1 check_scope, each check with a sample it must find and one it must not:
   Kconfiglib missing (menuconfig.py or kconfiglib.py: Make would download
   them), *.config or Kconfig in the application directory, external modules
   or packages with a Kconfig file (or EXTERNAL_*_KCONFIGS given),
   KCONFIG_CPU/BOARD/ADD_CONFIG, more than one RIOT_CONFIG_* variable,
   CONFIG_* in the environment, SHOULD_RUN_KCONFIG on the command line,
   MERGE_SOURCES given
X2 menuconfig.py for each case of sample.OUTSIDE (also MAKEFLAGS, MAKEFILES,
   pyocd, EMULATE=1, IOTLAB_NODE, native64 of the shared evaluation): exit 3,
   `error: …`, no `make: ***`, GENERATED_DIR not created
X3 the supported inputs pass: one RIOT_CONFIG_* variable (environment or
   command line), QUIET, KCONFIG_IGNORE_CONFIG_ERRORS, EXTERNAL_MODULE_DIRS
   without a Kconfig file
"""

import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import sample as S  # noqa: E402
import test_algorithm as TA  # noqa: E402
from test_algorithm import kmk  # noqa: E402

M = TA.M


class ScopeTest(unittest.TestCase):
    """X1."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()   # pylint: disable=consider-using-with
        root = self.tmp.name
        self.tools = os.path.join(root, "tools")
        self.lib = os.path.join(self.tools, "kconfiglib")
        self.app = os.path.join(root, "app")
        for directory in (self.lib, self.app):
            os.makedirs(directory)
        for name in ("kconfiglib.py", "menuconfig.py", "genconfig.py", "riot_menuconfig.py"):
            self.touch(os.path.join(self.lib, name))

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def touch(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8"):
            pass

    def check(self, variables=None, environ=None, **values):
        v = TA.variables(RIOTTOOLS=(self.tools, "file"), APPDIR=(self.app, "file"), **values)
        kmk(v)
        M.check_scope(v, variables or {}, environ or {})

    def assert_outside(self, words, **kwargs):
        with self.assertRaises(M.OutOfScope) as ctx:
            self.check(**kwargs)
        for word in words:
            self.assertIn(word, str(ctx.exception))
        self.assertIn("with make", str(ctx.exception))

    def test_inside(self):
        self.check()

    def test_kconfiglib_missing(self):
        for name in ("menuconfig.py", "kconfiglib.py"):
            path = os.path.join(self.lib, name)
            os.remove(path)
            with self.subTest(missing=name):
                self.assert_outside(["Kconfiglib is missing", name, "make -C dist/tools/kconfiglib"])
            self.touch(path)
        self.check()

    def test_configuration_files_of_the_application(self):
        for name in ("app.config", "user.config", "x.config", "Kconfig"):
            path = os.path.join(self.app, name)
            self.touch(path)
            with self.subTest(file=name):
                self.assert_outside([name])
            os.remove(path)
        self.touch(os.path.join(self.app, "config.txt"))           # not *.config
        self.touch(os.path.join(self.app, "sub", "Kconfig"))         # not in APPDIR itself
        self.check()

    def test_external_kconfig(self):
        ext = os.path.join(self.tmp.name, "ext")
        self.touch(os.path.join(ext, "mod", "Makefile"))
        for dirs in ("EXTERNAL_MODULE_DIRS", "EXTERNAL_PKG_DIRS"):
            with self.subTest(dirs=dirs, kconfig=False):
                self.check(**{dirs: (ext, "file")})                  # no Kconfig: inside
        self.touch(os.path.join(ext, "mod", "Kconfig"))
        for dirs, name in (("EXTERNAL_MODULE_DIRS", "EXTERNAL_MODULE_KCONFIGS"),
                           ("EXTERNAL_PKG_DIRS", "EXTERNAL_PKG_KCONFIGS")):
            with self.subTest(dirs=dirs, kconfig=True):
                self.assert_outside([name, "mod/Kconfig"], **{dirs: (ext, "file")})
            with self.subTest(given=name):
                self.assert_outside([name], **{name: ("/x/Kconfig", "command line")})
                self.check(**{name: ("", "command line")})           # given empty: inside

    def test_board_and_cpu_configurations(self):
        for name in ("KCONFIG_CPU_CONFIG", "KCONFIG_BOARD_CONFIG", "KCONFIG_ADD_CONFIG"):
            with self.subTest(name=name):
                self.assert_outside([name], **{name: ("/c/x.config", "file")})
                self.check(**{name: (" ", "file")})

    def test_riot_config_variables(self):
        one = {"RIOT_CONFIG_A": ("y", "environment")}
        self.check(**one)
        self.check(RIOT_CONFIG_A=("y", "command line"))
        self.assert_outside(["RIOT_CONFIG_A RIOT_CONFIG_B", "order"],
                            RIOT_CONFIG_B=("1", "command line"), **one)

    def test_config_in_the_environment(self):
        self.assert_outside(["CONFIG_X", "out.config"], environ={"CONFIG_X": "y"})
        self.check(environ={"RIOT_CONFIG_X": "y", "XCONFIG_Y": "1", "CONFIG-Z": "1"})

    def test_should_run_kconfig_on_the_command_line(self):
        self.assert_outside(["SHOULD_RUN_KCONFIG"], variables={"SHOULD_RUN_KCONFIG": "1"})
        self.check(environ={"SHOULD_RUN_KCONFIG": ""})              # := replaces it

    def test_merge_sources(self):
        for origin in ("environment", "command line"):
            with self.subTest(origin=origin):
                self.assert_outside(["MERGE_SOURCES"], MERGE_SOURCES=("/x", origin))


@unittest.skipUnless(S.kconfiglib_present(), S.SKIP_REASON)
class CommandTest(unittest.TestCase):
    """X2, X3."""

    def run_tool(self, variables, environ, tmp):
        run = S.Run(S.RIOTBASE, S.APPS["hello-world"], tmp)
        s = S.step("x", (), variables=variables, env=environ, dry_run=True)
        argv = [a for a in run.tool_argv(s)]
        if variables.get("BOARD"):                       # BOARD of the case wins
            argv = [a for a in argv if a != f"BOARD={S.BOARD}"]
        res = subprocess.run(argv, cwd=S.RIOTBASE, env=run.env(s), capture_output=True,
                             text=True, stdin=subprocess.DEVNULL, check=False)
        return res, run

    def test_outside(self):
        for name, (variables, environ) in S.OUTSIDE.items():
            with tempfile.TemporaryDirectory() as tmp, self.subTest(case=name):
                res, run = self.run_tool(variables, environ, tmp)
                self.assertEqual(res.returncode, 3, res.stderr[-2000:])
                self.assertTrue(res.stderr.startswith("error: "), res.stderr)
                self.assertNotIn("make: ***", res.stderr)
                self.assertEqual(res.stdout, "")
                self.assertFalse(os.path.exists(run.bindirbase))

    def test_inside(self):
        for variables, environ in (({"QUIET": "0"}, {"RIOT_CONFIG_THREAD_NAMES": "y"}),
                                   ({"RIOT_CONFIG_THREAD_NAMES": "y"}, {}),
                                   ({"KCONFIG_IGNORE_CONFIG_ERRORS": "1"}, {}),
                                   ({"EXTERNAL_MODULE_DIRS": S.RIOTBASE + "/examples/advanced"},
                                    {})):
            with tempfile.TemporaryDirectory() as tmp, \
                    self.subTest(variables=variables, environ=environ):
                res, run = self.run_tool(variables, environ, tmp)
                self.assertEqual(res.returncode, 0, res.stderr[-2000:])
                self.assertTrue(os.path.isfile(os.path.join(run.generated, "out.config")))


if __name__ == "__main__":
    unittest.main()
