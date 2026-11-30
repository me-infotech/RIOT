#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""P1-P4: the tool against the golden output of Make (base efe36f7f10).

P1 (R5, I3, I4, I5, D1) every `parity` case: same exit status, stdout,
   stderr (also the alias messages) and file
   $(BINDIRBASE)/.INFO_BOARDS_SUPPORTED as Make; for exit 2 Make's text of
   the `$(error …)` as `error: <data file>: <text>`, no `make: ***` line
   (G8, D2)
P2 (I1, I2) every `3` case: exit 3, nothing on stdout, nothing written,
   although Make answers (the reference of the target Make keeps, R3)
P3 (G7, I1) the exit 3 causes Make has no golden for: MAKEFLAGS, MFLAGS,
   MAKEFILES in the environment, BOARDSDIRS, a board of EXTERNAL_BOARD_DIRS,
   DEPENDENCY_DEBUG, an application without data
P4 the golden file is complete: every case of sample.py, header, `## end`
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import harness  # noqa: E402
import sample  # noqa: E402


class GoldenTest(unittest.TestCase):
    """P4."""

    def test_complete(self):
        with open(sample.GOLDEN, encoding="utf-8") as file:
            text = file.read()
        self.assertIn("# commit: efe36f7f10", text)
        self.assertIn("# generator: dist/tools/info_boards/tests/record_golden.py", text)
        self.assertTrue(text.endswith("## end\n"))
        golden = sample.golden()
        self.assertEqual(sorted(golden), sorted(sample.CASES))
        for name, entry in golden.items():
            with self.subTest(case=name):
                self.assertIn("exit", entry)
                self.assertTrue(entry["file"])


class ParityTest(unittest.TestCase):
    """P1."""

    def test_parity_cases(self):
        golden = sample.golden()
        for name, c in sample.CASES.items():
            if c["expect"] != "parity":
                continue
            g = golden[name]
            run = harness.tool(c)
            with self.subTest(case=name):
                self.assertEqual(run.exit, g["exit"], run.stderr)
                self.assertEqual(run.stdout, g["stdout"])
                self.assertEqual(run.file, g["file"])
                if g["exit"] == 0:
                    self.assertEqual(run.stderr, g["stderr"])
                else:   # G8, D2: Make's message from the data, no make: *** line
                    make_text = g["stderr"][0].split("*** ", 1)[1].rsplit(".  Stop.", 1)[0]
                    self.assertEqual(run.stderr, [f"error: provides.yaml: {make_text}|"])
                    self.assertIn("no-such-board: CPU must be defined", make_text)

    def test_duplicated_entries_of_the_command_line(self):
        """I3, measured: from the command line each candidate writes the
        whole value; from the environment the board once."""
        golden = sample.golden()
        self.assertEqual(golden["cmd-duplicate"]["stdout"], ["nrf52840dk nrf52840dk|"])
        self.assertEqual(golden["env-duplicate"]["stdout"], ["nrf52840dk|"])
        self.assertEqual(golden["cmd-without-data"]["stdout"],
                         ["nrf52840dk native64 nrf52840dk native64|"])


class OutsideTheDataTest(unittest.TestCase):
    """P2."""

    def test_exit_3_cases(self):
        golden = sample.golden()
        for name, c in sample.CASES.items():
            if c["expect"] != "3":
                continue
            run = harness.tool(c)
            with self.subTest(case=name):
                self.assertEqual(golden[name]["exit"], 0)       # Make answers (R3)
                self.assertEqual(run.exit, 3, run.stderr)
                self.assertEqual(run.stdout, [])
                errors = [ln for ln in run.stderr if ln.startswith("error: ")]
                self.assertEqual(len(errors), 1, run.stderr)
                self.assertIn("make info-boards-supported", errors[0])
                self.assertEqual(run.file, ["absent"])           # nothing written
                self.assertEqual(run.tmp_entries, ["home"])


class OutsideTheDataToolOnlyTest(unittest.TestCase):
    """P3."""

    @staticmethod
    def external(tmp):
        os.makedirs(os.path.join(tmp, "ext", sample.BOARD))

    def test_causes(self):
        for name, (env, cmd) in sample.TOOL_ONLY_3.items():
            _, c = sample.case(name, env=env, cmd=cmd)
            run = harness.tool(c, setup=self.external)
            with self.subTest(case=name):
                self.assertEqual(run.exit, 3, run.stderr)
                self.assertEqual(run.stdout, [])
                self.assertEqual(run.file, ["absent"])
                cause = name.upper().replace("-", "_")
                self.assertIn(cause if name != "external-board-dirs" else "not in the data",
                              run.stderr[0])

    def test_application_without_data(self):
        _, c = sample.case("no-data", app="tests/sys/shell", env=sample.ONE)
        run = harness.tool(c)
        self.assertEqual(run.exit, 3)
        self.assertIn("riot-app.yaml does not exist", run.stderr[0])
        self.assertEqual(run.file, ["absent"])

    def test_wrong_argument_exits_2(self):
        """Make: `No rule to make target` (exit 2); the tool's argparse: 2."""
        _, c = sample.case("word", env=sample.ONE)
        run = harness.Run(c, lambda c, tmp: harness.tool_argv(c, tmp) + ["no-variable"])
        self.assertEqual(run.exit, 2)
        self.assertIn("not a variable: no-variable", "".join(run.stderr))
        self.assertEqual(run.file, ["absent"])


if __name__ == "__main__":
    unittest.main()
