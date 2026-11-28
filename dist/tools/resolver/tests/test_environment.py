#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""P5: the resolver CLI takes Make's variables of the environment
(dist/tools/cmake_gen/environment.py; decision 5 of correction g3-04,
aligned with step G2A-1).

E1 the output with variables in the environment is Make's (golden
   environment.txt, base efe36f7f10): BOARD from the environment, the
   command line wins, `+=` appends to and `?=` keeps a value of the
   environment
E2 MAKEFLAGS, MFLAGS or MAKEFILES in the environment: exit 3, no output
E3 the API takes no environment unless it is given (resolve(environ=…))
"""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

# pylint: disable=wrong-import-position
import record_environment as rec  # noqa: E402
import resolver  # noqa: E402

CLI = os.path.join(os.path.dirname(HERE), "resolver.py")
GOLDEN = os.path.join(HERE, "golden", "environment.txt")


def golden() -> dict:
    entries, current = {}, None
    with open(GOLDEN, encoding="utf-8") as file:
        for line in file.read().splitlines():
            if line.startswith("## case: "):
                current = entries.setdefault(line[9:], {"lines": []})
            elif line.startswith("## exit: "):
                current["exit"] = int(line[9:])
            elif line == "## end":
                current = None
            elif current is not None and not line.startswith("#"):
                current["lines"].append(line)
    return entries


def run(environ: dict, cmd: dict, target: str):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": "/nonexistent",
           "LC_ALL": "C", **environ}
    return subprocess.run([sys.executable, CLI, "-C", rec.APP]
                          + [f"{k}={v}" for k, v in cmd.items()] + [target],
                          cwd=resolver.RIOTBASE, env=env, capture_output=True, text=True,
                          check=False)


class EnvironmentParityTest(unittest.TestCase):
    """E1."""

    def test_cases(self):
        entries = golden()
        self.assertEqual(sorted(entries), sorted(rec.CASES))
        for name, (environ, cmd, target) in rec.CASES.items():
            res = run(environ, cmd, target)
            with self.subTest(case=name):
                self.assertEqual((res.returncode, res.stdout.splitlines()),
                                 (entries[name]["exit"], entries[name]["lines"]), res.stderr)


class MakeflagsTest(unittest.TestCase):
    """E2."""

    def test_exit_3(self):
        for name, value in (("MAKEFLAGS", "-k"), ("MFLAGS", "-k"), ("MAKEFILES", "x.mk")):
            for target in ("info-modules", "info-boards-supported"):
                with self.subTest(variable=name, target=target):
                    res = run({name: value, "BOARDS": "nrf52840dk"}, {"BOARD": "nrf52840dk"},
                              target)
                    self.assertEqual((res.returncode, res.stdout), (3, ""))
                    self.assertIn(f"{name} is set in the environment", res.stderr)


class ApiTest(unittest.TestCase):
    """E3."""

    def test_environment_only_when_given(self):
        app = os.path.join(resolver.RIOTBASE, rec.APP)
        plain = resolver.resolve(app, {"BOARD": "nrf52840dk"})
        given = resolver.resolve(app, {"BOARD": "nrf52840dk"},
                                 environ={"USEMODULE": "ztimer_msec"})
        self.assertNotIn("ztimer_msec", plain["modules"])
        self.assertIn("ztimer_msec", given["modules"])


if __name__ == "__main__":
    unittest.main()
