#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""R1, R3, R4, I6, O1: how info-boards-supported moves out of Make.

R1 `just info-boards-supported <app> [VAR=VALUE…]` runs info_boards.py, each
   argument one VAR=VALUE (positional arguments, as `just test`)
R3 Make keeps the target (decision I1): its rules are unchanged, and live
   Make gives the golden output of the base commit for every case, also
   for those the tool leaves to Make (exit 3)
R4 the callers are not switched (decision I7): they still call make
I6 info-boards-features-missing/-blacklisted/-conflicting stay in Make: no
   recipe, the Make rules are there
O1 the register lists step g2a-01-info-boards-supported: group 2A, the
   target, no hardware
"""

import json
import os
import shutil
import subprocess
import sys
import unittest

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import harness  # noqa: E402
import sample  # noqa: E402

JUST = shutil.which("just")
MAKE = shutil.which("make")
JUSTFILE = os.path.join(sample.RIOTBASE, "justfile")


def read(path: str) -> str:
    with open(os.path.join(sample.RIOTBASE, path), encoding="utf-8") as file:
        return file.read()


@unittest.skipIf(JUST is None, "just is not installed")
class JustTest(unittest.TestCase):
    """R1."""

    def recipes(self):
        res = subprocess.run([JUST, "--justfile", JUSTFILE, "--dump", "--dump-format", "json"],
                             capture_output=True, text=True, check=True)
        return json.loads(res.stdout)["recipes"]

    def test_recipe(self):
        recipe = self.recipes()[sample.GOAL]
        self.assertFalse(recipe["private"])
        self.assertEqual([(p["name"], p["kind"]) for p in recipe["parameters"]],
                         [("app", "singular"), ("vars", "star")])
        self.assertIn("positional-arguments", json.dumps(recipe["attributes"]))
        res = subprocess.run([JUST, "--justfile", JUSTFILE, "--dry-run", sample.GOAL,
                              sample.HELLO, "BOARDS=a b"], capture_output=True, text=True,
                             check=True, cwd=sample.RIOTBASE)
        self.assertEqual(res.stderr.strip(),
                         'app="$1"; shift; exec ./dist/tools/info_boards/info_boards.py '
                         'info-boards-supported -C "$app" "$@"')

    def test_one_argument_is_one_variable(self):
        """BOARDS with blanks stays one command line variable (I3)."""
        _, c = sample.case("just", cmd={"BOARDS": "nrf52840dk  nrf52840dk"})
        run = harness.Run(c, lambda c, tmp: [JUST, "--justfile", JUSTFILE, sample.GOAL,
                                             c["app"]] + sample.variables(c, tmp))
        self.assertEqual((run.exit, run.stdout), (0, ["nrf52840dk nrf52840dk|"]), run.stderr)
        self.assertEqual(run.file, ["nrf52840dk  nrf52840dk |"])

    def test_features_targets_stay_in_make(self):
        """I6."""
        recipes = self.recipes()
        for goal in ("missing", "blacklisted", "conflicting"):
            with self.subTest(goal=goal):
                self.assertNotIn(f"info-boards-features-{goal}", recipes)


class MakeKeepsTheTargetTest(unittest.TestCase):
    """R3, I6: the rules."""

    def test_rules(self):
        text = read("makefiles/info-global.inc.mk")
        self.assertIn("BOARDS := $(filter $(if $(BOARDS_SUPPORTED), $(BOARDS_SUPPORTED), %), "
                      "$(BOARDS))\nBOARDS := $(filter-out $(BOARDS_UNSUPPORTED), $(BOARDS))\n",
                      text)
        self.assertIn("$(SUPPORT_FILES):\n\t@rm -rf $@\n\t@mkdir -p $(BINDIRBASE)/\n"
                      "\t@touch $@\n", text)
        self.assertIn(".board-result-%:\n\t@$(MAKE) BOARD=$* INFO_OVERRIDE=1 "
                      "info-boards-collect --no-print-directory\n", text)
        self.assertIn("info-boards-supported: $(BINDIRBASE)/.INFO_BOARDS_SUPPORTED "
                      "$(BOARD_CANDIDATES)\n\t@cat $(BINDIRBASE)/.INFO_BOARDS_SUPPORTED | sort "
                      "| xargs echo\n", text)
        for goal in ("MISSING", "BLACKLISTED", "CONFLICTING"):
            self.assertIn(f"info-boards-features-{goal.lower()}: "
                          f"$(BINDIRBASE)/.INFO_BOARDS_FEATURES_{goal} $(BOARD_CANDIDATES)", text)
        self.assertRegex(read("Makefile.include"),
                         r"GLOBAL_GOALS \+= (?:[a-z-]+ \\\n\s+)*info-boards-supported \\\n")
        self.assertIn("BOARDS ?= $(ALLBOARDS)\n", read("makefiles/boards.inc.mk"))


@unittest.skipIf(MAKE is None, "GNU Make is not installed")
class LiveMakeTest(unittest.TestCase):
    """R3: live Make = golden (base efe36f7f10), every case."""

    def test_every_case(self):
        golden = sample.golden()
        for name, c in sample.CASES.items():
            run = harness.make(c)
            g = golden[name]
            with self.subTest(case=name):
                self.assertEqual((run.exit, run.stdout, run.stderr, run.file),
                                 (g["exit"], g["stdout"], g["stderr"], g["file"]))


class CallersTest(unittest.TestCase):
    """R4 (decision I7: not switched, deferred)."""

    CALLERS = {".murdock": "make --no-print-directory -C$appdir -j2 info-boards-supported",
               "dist/tools/compile_test/compile_like_murdock.py":
                   "cmd = ('make', 'info-boards-supported'",
               "dist/tools/compile_and_test_for_board/compile_and_test_for_board.py":
                   'cmd = ["info-boards-supported"]',
               "dist/tools/insufficient_memory/create_makefile.ci.sh":
                   "make  --no-print-directory info-boards-supported",
               "makefiles/app_dirs.inc.mk":
                   "$(MAKE) --no-print-directory -C $${dir} info-boards-supported"}

    def test_callers_still_use_make(self):
        for path, call in self.CALLERS.items():
            with self.subTest(caller=path):
                text = read(path)
                self.assertIn(call, text)
                self.assertNotIn("just info-boards-supported", text)
                self.assertNotIn("info_boards.py", text)


class RegisterTest(unittest.TestCase):
    """O1."""

    def test_step(self):
        steps = {s["id"]: s for s in yaml.safe_load(read("dist/tools/migration/steps.yaml"))
                 ["steps"]}
        step = steps["g2a-01-info-boards-supported"]
        self.assertEqual(step["group"], "2A")
        self.assertEqual(step["tests"], ["dist/tools/info_boards/tests"])
        self.assertEqual(step["docs"], "dist/tools/info_boards/README.md")
        self.assertEqual([t["name"] for t in step["targets"]], [sample.GOAL])
        target = step["targets"][0]
        self.assertFalse(target["hardware"])
        self.assertNotIn("board_test", target)
        self.assertTrue(target["now"].startswith("just info-boards-supported <application>"))


if __name__ == "__main__":
    unittest.main()
