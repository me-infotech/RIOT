#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""P1-P5: reset.py against the golden output of GNU Make (base c9ba998c71).

P1 the commands of `-n` are Make's (`make -n reset`): check_cmd with Make's
   text and PROGRAMMER_RESET, directly or through the wrapper
P2 the environment of the reset program: arguments and the variables of
   RESET_READS are those a recorder in place of the scripts got from Make
   (target exports of the flash and debugger data: JLINK_TARGETS,
   OPENOCD_TARGETS and OPENOCD_CMD_RESET_RUN for `reset`)
P3 the run with the real scripts of dist/tools and the stub tools: the
   output (the wrapper's spinner normalised), the exit status (2 when the
   reset program is missing or fails, without `make: ***`) and every stub
   call with its arguments and the variables it got
P4 a configuration error is Make's `$(error)` text with exit 2 (unknown
   programmer, missing features); requests outside the data exit 3 with a
   message (pyocd, IOTLAB_NODE, EMULATE=1, native64, MAKEFLAGS, MAKEFILES)
P5 the golden files: header (commit, generator), one section per case and
   kind, `## end`
"""

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import reset_sample as S  # noqa: E402

BASE = "c9ba998c71"


def golden(app: str, name: str, what: str) -> tuple:
    c = S.CASES[name]
    what = f"make -n {S.GOAL}" if what == "dry-run" else what
    sections = S.TS.read_golden(S.golden_path(app))[1]
    return S.TS.status_and_lines(sections[S.title(name, S.APPS[app], c, what)])


def check_case(test, app: str, name: str, c: dict, argv_of, environment=None):
    """Compare one case: argv_of(run, option) gives the command (reset.py or
    live Make), environment(run) the reset environment (None: not compared).
    Returns (exit status, stderr) of `-n` for a case outside the data."""
    with tempfile.TemporaryDirectory(prefix="g2a-reset-") as tmp:
        run = S.Run(S.RIOTBASE, S.APPS[app], c, tmp)
        status, out, err = run.capture(argv_of(run, "-n"))
        if c["outside"]:
            return status, run.norm(err)
        g_status, g_lines = golden(app, name, "dry-run")
        if c["error"]:                                    # Make's $(error): exit 2
            with test.subTest(app=app, case=name, what="error"):
                test.assertEqual((status, g_status), (2, 2), err)
                for text in c["error"]:
                    test.assertTrue(any(text in ln for ln in g_lines))
                    test.assertIn(text, err)
                test.assertNotIn("make: ***", err)
            return None
        with test.subTest(app=app, case=name, what="-n"):            # P1
            test.assertEqual(status, g_status, err)
            test.assertEqual([ln for ln in run.norm(out).split("\n") if ln], g_lines)
        g_status, g_lines = golden(app, name, "reset environment")
        if environment is not None and g_lines:                        # P2
            with test.subTest(app=app, case=name, what="environment"):
                test.assertEqual(environment(run), g_lines)
        g_status, g_lines = golden(app, name, "run")
        status, lines, stubs = run.run(argv_of(run, None))
        with test.subTest(app=app, case=name, what="run"):              # P3
            test.assertEqual(status, g_status)
            test.assertEqual(lines + stubs, g_lines)
            test.assertFalse(any("make: ***" in ln or "make[" in ln for ln in lines))
    return None


def tool(run, option):
    return run.tool_argv([option] if option else [])


class ParityTest(unittest.TestCase):
    """P1-P4."""

    def check(self, app: str):
        for name, c in S.cases(app).items():
            result = check_case(self, app, name, c, tool, S.tool_environment)
            if c["outside"]:
                with self.subTest(app=app, case=name, what="outside"):      # P4
                    status, err = result
                    self.assertEqual(status, 3, err)
                    self.assertTrue(err.startswith("error: ") and "make" in err, err)

    def test_hello_world(self):
        self.check("hello-world")

    def test_gnrc_networking(self):
        self.check("gnrc_networking")

    def test_bindist(self):
        self.check("bindist")


class GoldenFilesTest(unittest.TestCase):
    """P5."""

    def test_headers_and_sections(self):
        for app in S.APPS:
            with self.subTest(app=app):
                head, sections = S.TS.read_golden(S.golden_path(app))
                commit = [h for h in head if h.startswith("# commit: ")]
                self.assertTrue(commit and commit[0][len("# commit: "):].startswith(BASE))
                self.assertIn("# generator: dist/tools/reset/tests/record_golden.py", head)
                cases = [c for c in S.cases(app).values() if c["record"]]
                self.assertEqual(len(sections), sum(3 if S.runs(c) else 1 for c in cases))

    def test_every_run_case_resets(self):
        """The recorded runs reach a stub (or fail before it as Make does)."""
        for app in S.APPS:
            for name, c in S.cases(app).items():
                if not (c["record"] and S.runs(c)):
                    continue
                status, lines = golden(app, name, "run")
                with self.subTest(app=app, case=name):
                    if status == 0:
                        self.assertTrue(any(ln.split(" ", 1)[0] in S.STUB_TOOLS
                                            for ln in lines))


if __name__ == "__main__":
    unittest.main()
