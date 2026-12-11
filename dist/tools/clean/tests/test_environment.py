# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""V1-V3: `clean` without Make takes the variables of the environment as
GNU Make does (step g3-04; the rules themselves: cmake_gen/tests/
test_environment.py), against the golden file environment__nrf52840dk.txt
(record_environment.py, base 07f71e61f8) for the cases of
sample.ENV_CASES: `?=` (BINDIRBASE), the command line wins, `=`
(SCANBUILD_OUTPUTDIR of scan-build replaces the environment's), the
environment passed on to the sub-make of each package
(PKG_BUILD_OUT_OF_SOURCE).

V1 the plan (with the environment) has the commands of `make -n clean`
V2 `clean.py clean -n` reads its environment: Make's commands, then the
   build directory of the build without Make (as in the plan)
V3 MAKEFLAGS or MFLAGS in the environment: exit 3, nothing removed

Run: python3 -m unittest discover -s dist/tools/clean/tests -v
"""

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import sample  # noqa: E402
import clean as C  # noqa: E402

BASE = "07f71e61f8"


def check(test, cases: dict, path: str, plan, make_commands=sample.commands):
    """V1, V2 for the cases of a goal (plan: plan_clean or plan_distclean;
    make_commands: how the golden lines are split into commands)."""
    head, sections = sample.read_golden(path)
    test.assertTrue(any(line.startswith(f"# commit: {BASE}") for line in head))
    test.assertEqual(list(sections), [sample.env_dry_title(c, cases) for c in cases])
    for case, (_, app, variables, environ) in cases.items():
        with test.subTest(case=case), tempfile.TemporaryDirectory(prefix="g2c-env-") as tmp:
            status, lines = sample.exit_and_lines(sections[sample.env_dry_title(case, cases)])
            test.assertEqual(status, 0)
            app_copy = sample.copy_app(sample.RIOTBASE, tmp, app)
            result = plan(app_copy, dict(sample.real(variables, tmp), BOARD=sample.BOARD,
                                         RIOTBASE=sample.RIOTBASE),
                          environ=sample.environment(**sample.real(environ, tmp)))
            pairs = [(sample.RIOTBASE, "@RIOTBASE@"), (app_copy, "@APPDIR@"), (tmp, "@TMP@")]
            commands = make_commands(lines)
            test.assertEqual(sample.plan_commands(result, pairs), commands)
            build = [sample.normalise(e["command"], pairs) for e in result["build"]]
            with tempfile.TemporaryDirectory(prefix="g2c-env-") as tmp2:
                status, out = sample.env_dry_case(case, tmp2, cases=cases)
                build = [b.replace("@TMP@", "@TMP2@") for b in build]
                out = [line.replace("@TMP@", "@TMP2@") for line in out]
                commands = [(p, c.replace("@TMP@", "@TMP2@")) for p, c in commands]
            test.assertEqual(status, 0, out)
            test.assertEqual(out, [c for _, c in commands] + build)


class CleanEnvironmentTest(unittest.TestCase):
    """V1, V2."""

    def test_cases(self):
        check(self, sample.ENV_CASES, sample.env_golden_path(), C.plan_clean)


class MakeflagsTest(unittest.TestCase):
    """V3."""

    def test_exit_3(self):
        for goal in ("clean", "distclean"):
            for name in ("MAKEFLAGS", "MFLAGS", "MAKEFILES"):
                with self.subTest(goal=goal, name=name), \
                        tempfile.TemporaryDirectory(prefix="g2c-env-") as tmp:
                    app_copy = sample.copy_app(sample.RIOTBASE, tmp, "hello-world")
                    os.makedirs(os.path.join(app_copy, "bin", sample.BOARD))
                    # BUILD_DIR, PKGDIRBASE and HOME in the temporary directory:
                    # if the check failed, distclean would remove only there
                    build = os.path.join(tmp, "build")
                    status, text = sample.run(
                        [sys.executable, sample.CLI, goal, "-C", app_copy,
                         f"BOARD={sample.BOARD}", f"RIOTBASE={sample.RIOTBASE}",
                         f"BUILD_DIR={build}", f"PKGDIRBASE={build}/pkg"],
                        sample.environment(HOME=tmp, **{name: "-n"}))
                    self.assertEqual(status, 3, text)
                    self.assertIn(f"{name} is set in the environment (-n)", text)
                    self.assertTrue(os.path.isdir(os.path.join(app_copy, "bin", sample.BOARD)))


if __name__ == "__main__":
    unittest.main()
