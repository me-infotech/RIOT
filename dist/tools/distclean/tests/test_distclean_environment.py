# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""V1, V2 of ../../clean/tests/test_environment.py for `distclean` (step
g3-04): golden file environment__nrf52840dk.txt (recorded by
../../clean/tests/record_environment.py, base 07f71e61f8), cases
dsample.ENV_CASES: `?=` (BINDIRBASE, PKGDIRBASE), the command line wins,
the environment passed on to the sub-make of each package. V3 (MAKEFLAGS)
covers both goals there.

Run: python3 -m unittest discover -s dist/tools/distclean/tests -v
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import dsample as D  # noqa: E402
import sample as S  # noqa: E402
import clean as C  # noqa: E402
import test_environment as TE  # noqa: E402  (of the clean tests, on the path by dsample)


class DistcleanEnvironmentTest(unittest.TestCase):

    def test_cases(self):
        TE.check(self, D.ENV_CASES, S.env_golden_path(D.GOLDEN), C.plan_distclean, D.commands)


if __name__ == "__main__":
    unittest.main()
