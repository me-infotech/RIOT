# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""V1-V4: the flash without Make takes the variables of the environment as
GNU Make does (step g3-04; the rules themselves: cmake_gen/tests/
test_environment.py), against the golden file environment__nrf52840dk.txt
(record_environment.py, base 07f71e61f8) for the cases of
sample.ENV_CASES: `?=` (PROGRAMMER), `=` (OPENOCD_CONFIG of the board
replaces the environment's), the command line wins, the exports of the
programmer data (JLINK_SERIAL from DEBUG_ADAPTER_ID), the environment
passed on to the flasher with Make's value, an unexported one (RCFLAGS)
removed, an unknown one (G3_ENV_PLAIN) kept.

V1 the commands (`flash.py -n` with the environment = `make -n -o all flash`)
V2 the environment of the flasher
V3 stub tools: the flasher script, run by `flash.py --no-build`, calls the
   tools as when Make runs it (e.g. JLINK_SPEED of the environment)
V4 MAKEFLAGS or MFLAGS in the environment: exit 3, nothing built or run

Run: python3 -m unittest discover -s dist/tools/flash/tests -v
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import harness  # noqa: E402
import sample  # noqa: E402

BASE = "07f71e61f8"


def golden(case: str, what: str) -> list:
    sections = sample.read_golden(sample.env_golden_path())[1]
    return sections[sample.env_title(case, what)]


def cases():
    for case, (environ, variables, jlink_found) in sample.ENV_CASES.items():
        yield case, harness.Case(sample.APPS[sample.ENV_APP], variables, jlink_found,
                                 environ, sample.ENV_RECORDED)


class GoldenFileTest(unittest.TestCase):

    def test_header_cases_and_end(self):
        head, sections = sample.read_golden(sample.env_golden_path())
        self.assertTrue(any(line.startswith(f"# commit: {BASE}") for line in head))
        self.assertIn(f"# flasher environment: {' '.join(sample.ENV_RECORDED)}", head)
        self.assertEqual(list(sections), [sample.env_title(c, w) for c in sample.ENV_CASES
                                          for w in ("make -n -o all flash",
                                                    "flasher environment", "stub calls")])
        for title, body in sections.items():
            self.assertEqual(body[0], "## exit: 0", title)

    def test_golden_shows_makes_rules(self):
        env = lambda case: golden(case, "flasher environment")  # noqa: E731
        self.assertIn("OPENOCD_CONFIG=[@RIOTBASE@/boards/common/nrf52/dist/openocd.cfg]",
                      env("env-replaced"))
        self.assertIn("PROGRAMMER=[bmp]", env("env-command-line"))
        self.assertIn("JLINK_SERIAL=[000683123456]", env("env-serial"))
        self.assertIn("RCFLAGS unset", env("env-exports"))
        self.assertIn("G3_ENV_PLAIN=[kept]", env("env-exports"))
        self.assertIn("JLINK_FLASH_TARGETS=[flash flash%]", env("env-replaced-passed-on"))


class ParityTest(unittest.TestCase):
    """V1-V3."""

    def test_commands(self):
        for case, run in cases():
            with self.subTest(case=case):
                status, expected = sample.recipe_lines(golden(case, "make -n -o all flash"))
                try:
                    code, lines = run.dry_run()
                finally:
                    run.cleanup()
                self.assertEqual((code, status), (0, 0))
                self.assertEqual(lines[0], expected[0])
                self.assertEqual(harness.argv_of(lines[1]), harness.argv_of(expected[1]))

    def test_flasher_environment(self):
        for case, run in cases():
            with self.subTest(case=case):
                try:
                    self.assertEqual(run.flasher_environment(),
                                     golden(case, "flasher environment")[2:])
                finally:
                    run.cleanup()

    def test_stub_calls(self):
        for case, run in cases():
            with self.subTest(case=case):
                try:
                    res, calls = run.stub_run(tool=True)
                finally:
                    run.cleanup()
                self.assertEqual(res.returncode, 0, res.stderr[-2000:])
                self.assertEqual(calls, golden(case, "stub calls")[1:])


class MakeflagsTest(unittest.TestCase):
    """V4."""

    def test_exit_3(self):
        for name in ("MAKEFLAGS", "MFLAGS", "MAKEFILES"):
            with self.subTest(name=name):
                # if the check failed, the build must not fetch packages:
                # BUILD_DIR in the case's directory, git only for local files
                run = harness.Case(sample.APPS[sample.ENV_APP], {}, True,
                                   {name: "-j4", "GIT_ALLOW_PROTOCOL": "file"})
                run.variables = {"BUILD_DIR": os.path.join(run.tmp.name, "build")}
                try:
                    res = run.tool()
                    self.assertEqual(res.returncode, 3, res.stderr)
                    self.assertIn(f"{name} is set in the environment (-j4)", res.stderr)
                    self.assertFalse(os.path.exists(run.bindir))   # nothing built
                finally:
                    run.cleanup()


if __name__ == "__main__":
    unittest.main()
