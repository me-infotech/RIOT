#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""L1: dependencies of the application directory.

Make sets APPDIR at Makefile.include:67 (made absolute by setup_dirs.inc.mk,
included at :107), before the dependency resolution (:358). Makefile.dep:5-6
reads $(APPDIR)/Makefile.board.dep and $(APPDIR)/Makefile.$(TOOLCHAIN).dep
in every pass. The resolver's prelude sets the directories at the same
point, so the data of these files (board.deps.yaml, <toolchain>.deps.yaml)
takes part in the resolution of the resolver and of cmake_gen.

AD1 board.deps.yaml of the application adds its modules (resolver)
AD2 without the file nothing is added (negative sample)
AD3 gnu.deps.yaml (TOOLCHAIN=gnu, Makefile.gnu.dep) adds its modules
AD4 a rule of board.deps.yaml sees the modules of the board (it is read in
    the passes of the resolution, not before them)
AD5 Makefile.board.dep without data: exit 3 (OutOfScope), never skipped
AD6 APPDIR is set before the resolution, absolute, `?=` keeps a value of
    the command line
AD7 cmake_gen (plan.evaluate_application) resolves the same modules
AD8 live Make: USEMODULE of `make info-debug-variable-USEMODULE` contains
    the module of Makefile.board.dep, like the resolver (skipped without
    make)

Mutation probe (pipeline.directories and its call, 2026-12-18): no call
in the prelude, base code (call after the resolution in cmake_gen only),
`APPDIR` simple instead of `?=`, no absolute paths: each detected. Removing
`APPDIR ?= $(CURDIR)` alone is not detected: the absolute-path step turns
the empty value into CURDIR, the same result (equivalent mutant).

Run: python3 -m unittest discover -s dist/tools/resolver/tests -v
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "cmake_gen"))

# pylint: disable=wrong-import-position
import resolver  # noqa: E402
from evaluate import OutOfScope, RIOTBASE  # noqa: E402

BOARD = "nrf52840dk"
MAKE = shutil.which("make")
PROBE = "ztimer"   # not in the modules of an empty application on the board


def write(path: str, text: str):
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)


class App:
    """A temporary application outside the tree: riot-app.yaml and, as
    requested, the data and Make files of its dependencies."""

    def __init__(self, test, board_deps: str = None, gnu_deps: str = None,
                 make_board_dep: str = None):
        tmp = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        test.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        write(os.path.join(self.dir, "riot-app.yaml"),
              "schema: 6\nrules:\n"
              "  - set: {var: APPLICATION, value: appdir_probe}\n"
              f"  - set: {{var: RIOTBASE, value: '{RIOTBASE}'}}\n"
              "  - build_system: riot\n")
        write(os.path.join(self.dir, "Makefile"),
              f"APPLICATION = appdir_probe\nRIOTBASE ?= {RIOTBASE}\n"
              "include $(RIOTBASE)/Makefile.include\n")
        if board_deps is not None:
            write(os.path.join(self.dir, "board.deps.yaml"),
                  "schema: 1\nrules:\n" + board_deps)
        if gnu_deps is not None:
            write(os.path.join(self.dir, "gnu.deps.yaml"),
                  "schema: 1\nrules:\n" + gnu_deps)
        if make_board_dep is not None:
            write(os.path.join(self.dir, "Makefile.board.dep"), make_board_dep)

    def modules(self, **variables) -> list:
        result = resolver.resolve(self.dir, {"BOARD": BOARD, **variables})
        return result["variables"]["USEMODULE"].split()


ADD_PROBE = f"  - add: {{USEMODULE: [{PROBE}]}}\n"


class AppdirDepsTest(unittest.TestCase):

    def test_board_deps_add_modules(self):                       # AD1
        self.assertIn(PROBE, App(self, board_deps=ADD_PROBE).modules())

    def test_no_file_adds_nothing(self):                         # AD2
        self.assertNotIn(PROBE, App(self).modules())

    def test_toolchain_deps_add_modules(self):                   # AD3
        app = App(self, gnu_deps=ADD_PROBE)
        self.assertIn(PROBE, app.modules(TOOLCHAIN="gnu"))
        self.assertNotIn(PROBE, App(self).modules(TOOLCHAIN="gnu"))

    def test_rule_sees_modules_of_the_board(self):               # AD4
        rule = ("  - if: {has: {var: USEMODULE, match: [periph_gpio]}}\n"
                f"    then:\n      - add: {{USEMODULE: [{PROBE}]}}\n")
        self.assertIn("periph_gpio", App(self).modules())
        self.assertIn(PROBE, App(self, board_deps=rule).modules())
        never = rule.replace("periph_gpio", "no_such_module")
        self.assertNotIn(PROBE, App(self, board_deps=never).modules())

    def test_make_file_without_data_is_out_of_scope(self):       # AD5
        app = App(self, make_board_dep=f"USEMODULE += {PROBE}\n")
        with self.assertRaises(OutOfScope) as ctx:
            app.modules()
        self.assertIn("Makefile.board.dep", str(ctx.exception))

    def test_appdir_set_before_the_resolution(self):             # AD6
        app = App(self, board_deps=ADD_PROBE)
        result = resolver.resolve(app.dir, {"BOARD": BOARD})
        appdir = os.path.abspath(app.dir)
        self.assertEqual(result["variables"]["APPDIR"], appdir)
        self.assertEqual(result["variables"]["BINDIRBASE"], os.path.join(appdir, "bin"))
        self.assertEqual(result["variables"]["BINDIR"], os.path.join(appdir, "bin", BOARD))
        self.assertEqual(result["variables"]["PKGDIRBASE"],
                         os.path.join(RIOTBASE, "build", "pkg"))
        other = App(self)   # no data: APPDIR of the command line is used
        result = resolver.resolve(other.dir, {"BOARD": BOARD, "APPDIR": app.dir})
        self.assertIn(PROBE, result["variables"]["USEMODULE"].split())
        # `?=`: a value of the environment is kept as well
        result = resolver.resolve(other.dir, {"BOARD": BOARD}, environ={"APPDIR": app.dir})
        self.assertIn(PROBE, result["variables"]["USEMODULE"].split())
        self.assertEqual(result["variables"]["APPDIR"], appdir)
        # setup_dirs.inc.mk: a relative APPDIR becomes absolute
        relative = os.path.relpath(app.dir, other.dir)
        result = resolver.resolve(other.dir, {"BOARD": BOARD, "APPDIR": relative})
        self.assertEqual(result["variables"]["APPDIR"], appdir)
        self.assertEqual(result["variables"]["BINDIR"], os.path.join(appdir, "bin", BOARD))

    def test_cmake_gen_resolves_the_same(self):                  # AD7
        import plan  # pylint: disable=import-outside-toplevel
        app = App(self, board_deps=ADD_PROBE)
        ev = plan.evaluate_application(app.dir, {"BOARD": BOARD})
        modules = ev.v.words("USEMODULE")
        self.assertIn(PROBE, modules)
        self.assertEqual(sorted(modules), sorted(app.modules()))

    @unittest.skipUnless(MAKE, "make is not installed")
    def test_live_make(self):                                    # AD8
        app = App(self, board_deps=ADD_PROBE, make_board_dep=f"USEMODULE += {PROBE}\n")
        out = subprocess.run([MAKE, "--no-print-directory", "-C", app.dir, f"BOARD={BOARD}",
                              "info-debug-variable-USEMODULE"],
                             capture_output=True, text=True, check=True,
                             env={**os.environ, "LC_ALL": "C"}).stdout
        make_modules = out.split()
        self.assertIn(PROBE, make_modules)
        self.assertIn(PROBE, App(self, board_deps=ADD_PROBE).modules())


if __name__ == "__main__":
    unittest.main()
