# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""K-M3 (decision M3, 2026-12-03): `make all` builds with Kconfig when
makefiles/kconfig.mk:50-64 sets SHOULD_RUN_KCONFIG: the variable is set
(also empty: `?=`), else an application *.config file or Kconfig, and in any
case when out.config exists in <BINDIR>/generated (after menuconfig). The
build without Make has no Kconfig, so `just build` stops there with exit
status 3 before anything is created, instead of building other firmware.

KM1 plan.should_run_kconfig follows the rule (variables, files)
KM2 the path of out.config comes from makefiles/kconfig.build.yaml
KM3 `cmake_gen.py build` with out.config present: exit 3 and the message,
    no cmake/ninja/make started, no build directory
KM4 live Make: SHOULD_RUN_KCONFIG of `make` for the same cases equals the
    decision of the plan
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import sample  # noqa: E402
import plan as P  # noqa: E402
import test_scope_exit as SE  # noqa: E402

APP = "examples/basic/hello-world"
BOARD = "nrf52840dk"
MAKE = shutil.which("make")
KCONFIGLIB = os.path.join(sample.RIOTBASE, "dist", "tools", "kconfiglib")
KCONFIGLIB_THERE = {n: os.path.exists(os.path.join(KCONFIGLIB, n))
                    for n in ("kconfiglib.py", "menuconfig.py")}
MESSAGE = ("error: Kconfig (SHOULD_RUN_KCONFIG, an application *.config or Kconfig, "
           "or out.config of menuconfig) is outside the build of step G3-1\n")


def variables(appdir: str, bindir: str, **values) -> P.BuildVariables:
    v = P.BuildVariables(P.PROVIDERS)
    for name, value in (("RIOTBASE", sample.RIOTBASE), ("APPDIR", appdir), ("BINDIR", bindir),
                        ("OS", "Linux"), *values.items()):
        v.command_line(name, value)
    v.set("CURDIR", appdir, "simple")
    return v


def touch(path: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8"):
        pass


class RuleTest(unittest.TestCase):
    """KM1, KM2."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="kconfig-scope-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.app = os.path.join(self.tmp, "app")
        self.bindir = os.path.join(self.tmp, "bin", BOARD)
        os.makedirs(self.app)

    def should(self, **values) -> bool:
        return P.should_run_kconfig(variables(self.app, self.bindir, **values))

    def test_out_config_path_from_the_data(self):
        self.assertEqual(P.kconfig_out_config(variables(self.app, self.bindir)),
                         os.path.join(self.bindir, "generated", "out.config"))

    def test_nothing(self):
        self.assertFalse(self.should())

    def test_application_files(self):
        for name in ("app.config", "user.config", "other.config", "Kconfig"):
            with self.subTest(name=name):
                touch(os.path.join(self.app, name))
                self.assertTrue(self.should())
                os.remove(os.path.join(self.app, name))
        touch(os.path.join(self.app, "config"))          # no *.config
        touch(os.path.join(self.app, "Kconfig.x"))
        self.assertFalse(self.should())

    def test_variable(self):
        self.assertTrue(self.should(SHOULD_RUN_KCONFIG="1"))
        touch(os.path.join(self.app, "app.config"))
        self.assertFalse(self.should(SHOULD_RUN_KCONFIG=""), "set empty: ?= keeps it")

    def test_out_config(self):
        touch(os.path.join(self.bindir, "generated", "out.config"))
        self.assertTrue(self.should())
        v = variables(self.app, self.bindir)
        v.set("SHOULD_RUN_KCONFIG", "", "simple")        # e.g. from the environment
        self.assertTrue(P.should_run_kconfig(v))
        # a command line variable wins over `SHOULD_RUN_KCONFIG := 1`
        self.assertFalse(self.should(SHOULD_RUN_KCONFIG=""))


class BuildExitTest(unittest.TestCase):
    """KM3."""

    def test_build_with_out_config(self):
        box = SE.Sandbox()
        self.addCleanup(box.cleanup)
        bindirbase = os.path.join(box.root, "out")
        touch(os.path.join(bindirbase, BOARD, "generated", "out.config"))
        res = box.run(SE.CMAKE_GEN, "build", APP, BOARD, f"BINDIRBASE={bindirbase}")
        self.assertEqual(res.returncode, 3, res.stderr)
        self.assertEqual(res.stderr, MESSAGE)
        self.assertEqual(res.stdout, "")
        self.assertEqual(box.stub_calls(), [])
        self.assertEqual(box.entries(), ["bin", "home", "out"])     # no BUILD_DIR
        self.assertEqual(os.listdir(os.path.join(bindirbase, BOARD)), ["generated"])

    def test_variable_on_the_command_line(self):
        box = SE.Sandbox()
        self.addCleanup(box.cleanup)
        res = box.run(SE.CMAKE_GEN, "build", APP, BOARD, "SHOULD_RUN_KCONFIG=1",
                      f"BINDIRBASE={os.path.join(box.root, 'out')}")
        self.assertEqual((res.returncode, res.stderr), (3, MESSAGE))
        self.assertEqual(box.stub_calls(), [])


@unittest.skipIf(MAKE is None, "GNU Make is not installed")
class MakeParityTest(unittest.TestCase):
    """KM4: Make's SHOULD_RUN_KCONFIG (non-empty) = the plan's decision."""

    def make_value(self, bindirbase: str, *extra) -> bool:
        # with SHOULD_RUN_KCONFIG Make remakes out.config with GENCONFIG and
        # would get Kconfiglib for it (kconfiglib.inc.mk: the target
        # BASE_MENUCONFIG, also from the package cache in build/pkg): both
        # are /bin/true here, and git may not fetch from the network
        res = subprocess.run(
            ["make", "--no-print-directory", "-C", APP, f"BOARD={BOARD}",
             f"BINDIRBASE={bindirbase}", "GENCONFIG=/bin/true", "BASE_MENUCONFIG=/bin/true",
             *extra,
             "info-debug-variable-SHOULD_RUN_KCONFIG"],
            cwd=sample.RIOTBASE, env=dict(sample.environment(), GIT_ALLOW_PROTOCOL="file"),
            capture_output=True, text=True, check=True)
        return bool(res.stdout.strip())

    def plan_value(self, bindirbase: str, **values) -> bool:
        v, *_ = P._application(APP, {"BOARD": BOARD, "BINDIRBASE": bindirbase, **values},
                               sample.environment())  # pylint: disable=protected-access
        return P.should_run_kconfig(v, os.path.join(bindirbase, BOARD))

    def test_same_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, BOARD, "generated", "out.config")
            cases = [("none", {}, False), ("variable", {"SHOULD_RUN_KCONFIG": "1"}, False),
                     ("empty variable", {"SHOULD_RUN_KCONFIG": ""}, False),
                     ("out.config", {}, True), ("out.config, empty variable",
                                                {"SHOULD_RUN_KCONFIG": ""}, True)]
            seen = set()
            for name, values, with_out in cases:
                with self.subTest(case=name):
                    if with_out:
                        touch(out)
                    elif os.path.exists(out):
                        os.remove(out)
                    extra = [f"{k}={v}" for k, v in values.items()]
                    make = self.make_value(tmp, *extra)
                    self.assertEqual(self.plan_value(tmp, **values), make)
                    seen.add(make)
            self.assertEqual(seen, {True, False}, "both decisions occur")
        for name in ("kconfiglib.py", "menuconfig.py"):     # nothing downloaded
            self.assertEqual(os.path.exists(os.path.join(KCONFIGLIB, name)), KCONFIGLIB_THERE[name])


if __name__ == "__main__":
    unittest.main()
