#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""P1-P6: menuconfig.py against the golden output of GNU Make (base
1b0c1c1499), each session run in a pseudo terminal with its keys.

P1 the generated files are Make's, byte for byte (Kconfig.dep, env.config,
   Kconfig.external_modules, Kconfig.external_pkgs, out.config, out.config.d,
   autoconf.h, deps/, out.config.old), for the three applications
P2 a file whose content does not change keeps its timestamp (lazysponge,
   genconfig.py); out.config is regenerated exactly when Make regenerates it
   (an input changed: RIOT_CONFIG_*), and an edit saved in menuconfig is kept
   as long as no input changes (session main)
P3 the output: before and after the menu as Make's, also with QUIET=0 (the
   recipe lines, genconfig.py --debug, lazysponge --verbose, Make's restart
   and its sub-make), without Make's own lines (`make: ***`, `make[1]:`, the
   command line of the sub-make `make <autoconf.h>`)
P4 -n as `make -n menuconfig`: the inputs and out.config are written, the
   menu and the header only printed
P5 exit 2 as Make: genconfig.py fails on a configuration error (env.config
   written, out.config not remade), the menu without a terminal, a failing
   MENUCONFIG; KCONFIG_IGNORE_CONFIG_ERRORS=1 continues
P6 the golden files: header (commit, generator, Kconfiglib), `## end`
"""

import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import sample as S  # noqa: E402

BASE = "1b0c1c1499"
# Make's own lines, which the commands without Make do not print (M7)
MAKE_LINES = re.compile(r"^out: (make: \*\*\*|make\[[0-9]+\]: |make \S+/generated/autoconf\.h$)")


def comparable(lines: list, make_lines: bool = True) -> list:
    """The lines of a step without a Python traceback (its form depends on
    the Python version; the error line after it is kept) and, for Make's
    output (`make_lines`), without Make's own lines; the output of
    menuconfig.py keeps every line, so a `make` line of it shows."""
    out, in_traceback = [], False
    for line in lines:
        if make_lines and MAKE_LINES.match(line):
            continue
        if line.startswith("out: Traceback "):
            in_traceback = True
            continue
        if in_traceback and line.startswith("out:  "):
            continue
        in_traceback = False
        out.append(line)
    return [line for line in out if line]


def golden_step(app: str, session: str, s: dict, what: str = S.GOAL) -> list:
    sections = S.read_golden(S.golden_path(app))[1]
    return sections[S.title(session, s, S.APPS[app], what)]


def run_session(test, app: str, session: str, steps: list, argv_of, root: str = S.RIOTBASE,
                made_by_make: bool = False):
    """Run the steps of a session with argv_of(run, step) (menuconfig.py or
    live Make: `made_by_make`) and compare each with the golden step."""
    with tempfile.TemporaryDirectory(prefix="g2a-menuconfig-") as tmp:
        run = S.Run(root, S.APPS[app], tmp)
        for s in steps:
            status, out = run.run(argv_of(run, s), s)
            got = [f"## exit: {status}"] + [f"out: {line}" for line in out] + run.file_lines()
            with test.subTest(app=app, session=session, step=s["name"]):
                test.assertEqual(comparable(got, make_lines=made_by_make),
                                 comparable(golden_step(app, session, s)))


def tool(run, s):
    return run.tool_argv(s)


@unittest.skipUnless(S.kconfiglib_present(), S.SKIP_REASON)
class ParityTest(unittest.TestCase):
    """P1-P5."""

    def check(self, app: str):
        for session, steps in S.sessions(app).items():
            run_session(self, app, session, steps, tool)

    def test_hello_world(self):
        self.check("hello-world")

    def test_gnrc_networking(self):
        self.check("gnrc_networking")

    def test_bindist(self):
        self.check("bindist")


class FilterTest(unittest.TestCase):
    """The filter of Make's own lines (detector: positive and negative samples)."""

    def test_make_lines_removed(self):
        for line in ("out: make: *** [x.mk:136: menuconfig] Error 1",
                     "out: make[1]: '/b/nrf52840dk/generated/autoconf.h' is up to date.",
                     "out: make /b/nrf52840dk/generated/autoconf.h"):
            with self.subTest(line=line):
                self.assertEqual(comparable([line]), [])

    def test_other_lines_kept(self):
        for line in ("out: make menuconfig", "out: KCONFIG_CONFIG=x riot_menuconfig.py K",
                     "out: makefile", "out: [genconfig.py]:DEBUG-Merged configuration 'x'",
                     "out: make /b/generated/autoconf.h.old", "files: Kconfig.dep"):
            with self.subTest(line=line):
                self.assertEqual(comparable([line]), [line])

    def test_traceback_removed_error_kept(self):
        lines = ["out: Loaded", "out: Traceback (most recent call last):", "out:   File \"x\"",
                 "out:     y()", "out: _curses.error: setupterm: could not find terminal"]
        self.assertEqual(comparable(lines),
                         ["out: Loaded", "out: _curses.error: setupterm: could not find terminal"])


class GoldenFileTest(unittest.TestCase):
    """P6."""

    def test_header_and_sections(self):
        for app, app_dir in S.APPS.items():
            head, sections = S.read_golden(S.golden_path(app))
            with self.subTest(app=app):
                self.assertTrue(any(f"commit: {BASE}" in line for line in head))
                self.assertTrue(any("record_golden.py" in line for line in head))
                self.assertTrue(any("kconfiglib.py sha256" in line for line in head))
                for session, steps in S.sessions(app).items():
                    for s in steps:
                        self.assertIn(S.title(session, s, app_dir, S.GOAL), sections)
                for session, steps in S.sessions(app, S.ENV_SESSIONS).items():
                    for s in steps:
                        self.assertIn(S.title(session, s, app_dir, "environment"), sections)


if __name__ == "__main__":
    unittest.main()
