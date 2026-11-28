# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""V1-V3: the bindist without Make takes the variables of the environment
as GNU Make does (step g3-04; the rules themselves: cmake_gen/tests/
test_environment.py), against the golden file environment__nrf52840dk.txt
(record_environment.py, base 07f71e61f8) for the cases of
sample.ENV_CASES: `+=` (DIST_FILES of the environment, the application
appends), `?=` (RIOT_VERSION), the command line wins, BINDIRBASE.

V1 the commands (`bindist.py -n` with the environment)
V2 the distribution (`bindist.py --no-build`: output, tree, Makefile.distcheck)
V3 MAKEFLAGS or MFLAGS in the environment: exit 3, nothing made

Run: python3 -m unittest discover -s dist/tools/bindist/tests -v
"""

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import sample  # noqa: E402
import test_parity as T  # noqa: E402

BASE = "07f71e61f8"


def golden() -> tuple:
    return sample.read_golden(sample.env_golden_path())


def keys(case: str) -> list:
    variables, layout, _ = sample.ENV_CASES[case]
    whats = [sample.DRY] + ([sample.RUN, sample.TREE, sample.DISTCHECK] if layout else [])
    return [sample.title(sample.label(case), variables, what) for what in whats]


class GoldenFileTest(unittest.TestCase):

    def test_header_cases_and_end(self):
        head, found = golden()
        self.assertTrue(any(line.startswith(f"# commit: {BASE}") for line in head))
        self.assertEqual(list(found), [k for case in sample.ENV_CASES for k in keys(case)])

    def test_golden_shows_makes_rules(self):
        found = golden()[1]
        dry = lambda case: found[keys(case)[0]]  # noqa: E731
        self.assertTrue(any(line.startswith("for i in abc/abc.c Makefile ")
                            for line in dry("env-dist-files")))
        self.assertIn('echo "BINDIST_RIOT_VERSION=9.9-test" > bindist/Makefile.distcheck',
                      dry("env-riot-version"))
        self.assertIn('echo "BINDIST_RIOT_VERSION=9.9-cli" > bindist/Makefile.distcheck',
                      dry("env-command-line"))


class ParityTest(unittest.TestCase):
    """V1, V2."""

    def test_cases(self):
        found_golden = golden()[1]
        for case in sample.ENV_CASES:
            with self.subTest(case=case), tempfile.TemporaryDirectory(prefix="g3-bindist-") as tmp:
                found = T.sections(sample.run_case(case, tmp))
                self.assertEqual(list(found), keys(case))
                for key in keys(case):
                    if key.split(": ", 1)[1].startswith(sample.RUN + " "):
                        self.assertEqual(T.comparable(found[key]),
                                         T.comparable(found_golden[key]))
                    elif key.split(": ", 1)[1].startswith(sample.DRY + " "):
                        self.assertEqual(sample.exit_and_lines(found[key]),
                                         sample.exit_and_lines(found_golden[key]))
                    else:
                        self.assertEqual(found[key], found_golden[key], key)


class RecipeEnvironmentTest(unittest.TestCase):
    """V2: the recipe gets a variable of the environment with Make's value
    (the application's `+=` appended), an unexported one is withheld."""

    def test_make_value_and_withheld(self):
        sys.path.insert(0, sample.TOOL)
        import bindist as B  # pylint: disable=import-outside-toplevel
        result = B.plan_bindist(os.path.join(sample.RIOTBASE, sample.APP_DIR),
                                {"BOARD": sample.BOARD},
                                sample.environment(DIST_FILES="abc/abc.c", RCFLAGS="-DX"))
        self.assertEqual(result["env"]["DIST_FILES"].split()[:2], ["abc/abc.c", "Makefile"])
        self.assertNotIn("RCFLAGS", result["env"])
        self.assertEqual(result["unset"], ["RCFLAGS"])


class MakeflagsTest(unittest.TestCase):
    """V3."""

    def test_exit_3(self):
        for name in ("MAKEFLAGS", "MFLAGS", "MAKEFILES"):
            with self.subTest(name=name), tempfile.TemporaryDirectory(prefix="g3-bindist-") as tmp:
                app_copy = sample.prepare(sample.RIOTBASE, tmp, "default")
                status, text = sample.run(sample.tool_argv(app_copy, {}, ["--no-build"]),
                                          sample.environment(**{name: "-k"}))
                self.assertEqual(status, 3, text)
                self.assertIn(f"{name} is set in the environment (-k)", text)
                self.assertFalse(os.path.exists(os.path.join(app_copy, "bindist")))


if __name__ == "__main__":
    unittest.main()
