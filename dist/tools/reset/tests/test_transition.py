#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""T1-T5: how `reset` moves out of Make.

T1 (R4) `just reset <app> <board> [VAR=VALUE…]` runs reset.py (the
   parameters of `just flash`), public
T2 (R3) Make keeps the rule of `reset` (Makefile.include, unchanged text of
   the base) for everything outside the data; its PROGRAMMER_RESET now comes
   from the generated programmer.debug.inc.mk
T3 (R3) live Make, which reads the generated adapter, gives the golden
   output of the base for every case (`make -n reset` and the run with the
   stub tools; the environment is part of the run's stub calls)
T4 (R7) the caller dist/pythonlibs/testrunner/spawn.py still runs
   `make reset` (switched in a later step); no other caller in the tree
   runs `just reset` yet
T5 the register lists step g2a-02-reset: group 2A, target reset, hardware,
   a board test for jlink and openocd
"""

import os
import shutil
import subprocess
import sys
import unittest

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import reset_sample as S  # noqa: E402
import test_parity as TP  # noqa: E402

JUST = shutil.which("just")
MAKE = shutil.which("make")
RULE = "reset:\n\t$(call check_cmd,$(RESET),Reset program)\n\t$(PROGRAMMER_RESET)\n"


@unittest.skipIf(JUST is None, "just is not installed")
class JustTest(unittest.TestCase):
    """T1."""

    def test_recipe(self):
        res = subprocess.run([JUST, "--justfile", os.path.join(S.RIOTBASE, "justfile"),
                              "--dry-run", "reset", "examples/basic/hello-world", "nrf52840dk",
                              "PROGRAMMER=jlink"], cwd=S.RIOTBASE, capture_output=True,
                             text=True, check=True)
        self.assertEqual(res.stderr.strip(),
                         "./dist/tools/reset/reset.py -C 'examples/basic/hello-world' "
                         "BOARD='nrf52840dk' PROGRAMMER=jlink")

    def test_same_parameters_as_flash(self):
        res = subprocess.run([JUST, "--justfile", os.path.join(S.RIOTBASE, "justfile"),
                              "--dump", "--dump-format", "json"], capture_output=True, text=True,
                             check=True)
        recipes = yaml.safe_load(res.stdout)["recipes"]
        names = lambda r: [p["name"] for p in recipes[r]["parameters"]]  # noqa: E731
        self.assertEqual(names("reset"), names("flash"))
        self.assertFalse(recipes["reset"]["private"])


class MakeKeepsResetTest(unittest.TestCase):
    """T2."""

    def test_rule(self):
        with open(os.path.join(S.RIOTBASE, "Makefile.include"), encoding="utf-8") as file:
            text = file.read()
        self.assertEqual(text.count(RULE), 1)
        self.assertIn("include $(RIOTMAKE)/tools/programmer.inc.mk\n", text)
        res = subprocess.run(["git", "-C", S.RIOTBASE, "show", f"{TP.BASE}:Makefile.include"],
                             capture_output=True, text=True, check=False)
        if res.returncode == 0:
            self.assertEqual(res.stdout, text)          # Makefile.include not touched


def make(run, option):
    return run.make_argv(["-n", S.GOAL] if option == "-n" else [S.GOAL])


@unittest.skipIf(MAKE is None, "GNU Make is not installed")
class LiveMakeTest(unittest.TestCase):
    """T3."""

    def check(self, app: str):
        for name, c in S.cases(app).items():
            if not c["record"]:
                continue
            if c["outside"]:                  # `make -n` only, Make's own answer
                result = TP.check_case(self, app, name, c, make)
                status, _err = result
                g_status, _lines = TP.golden(app, name, "dry-run")
                with self.subTest(app=app, case=name):
                    self.assertEqual(status, g_status)
                continue
            TP.check_case(self, app, name, c, make)

    def test_hello_world(self):
        self.check("hello-world")

    def test_gnrc_networking(self):
        self.check("gnrc_networking")

    def test_bindist(self):
        self.check("bindist")


class CallersTest(unittest.TestCase):
    """T4."""

    def test_spawn_still_runs_make_reset(self):
        with open(os.path.join(S.RIOTBASE, "dist", "pythonlibs", "testrunner", "spawn.py"),
                  encoding="utf-8") as file:
            text = file.read()
        self.assertIn("(MAKE, 'reset')", text)

    def test_no_caller_switched_yet(self):
        res = subprocess.run(["git", "-C", S.RIOTBASE, "grep", "--untracked", "-l", "just reset"],
                             capture_output=True, text=True, check=False)
        files = sorted(f for f in res.stdout.split("\n") if f)
        self.assertTrue(all(f == "justfile" or f.startswith("dist/tools/reset/")
                            or f == "dist/tools/migration/steps.yaml"
                            or f == "doc/guides/build-system/build_system.mdx"  # step R4
                            for f in files), files)


class RegisterTest(unittest.TestCase):
    """T5."""

    def test_step(self):
        with open(os.path.join(S.RIOTBASE, "dist", "tools", "migration", "steps.yaml"),
                  encoding="utf-8") as file:
            steps = {s["id"]: s for s in yaml.safe_load(file)["steps"]}
        step = steps["g2a-02-reset"]
        self.assertEqual(step["group"], "2A")
        self.assertEqual(step["tests"], ["dist/tools/reset/tests"])
        self.assertEqual(step["docs"], "dist/tools/reset/README.md")
        (target,) = step["targets"]
        self.assertEqual(target["name"], "reset")
        self.assertTrue(target["hardware"])
        self.assertTrue(target["now"].startswith("just reset <application> <board>"))
        for word in ("just flash", "just term", "just reset", "Hello World!", "jlink",
                     "openocd", "make reset"):
            self.assertIn(word, target["board_test"])


if __name__ == "__main__":
    unittest.main()
