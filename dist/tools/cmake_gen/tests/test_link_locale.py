# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""L1-L5: the link order in the locale of the environment (step g3-06,
decision of 2026-11-30): Make links `$(find <module dirs> -name "*.o" |
sort)` (Makefile.include:504-506); `sort` collates in the locale of the link
recipe's environment, so the plan sorts the objects the same way.

L1  locale_sort.sort_lines = GNU `sort` on object paths (core/ vs
    core_lib/) in C, en_US.UTF-8 and de_DE.UTF-8 (skipped when the locale
    is not installed, `locale -a`)
L2  locale_sort.sort_locale = the locale GNU `sort` uses: LC_ALL >
    LC_COLLATE > LANG, empty is unset, a locale that is not installed (also
    in another category) gives C
L3  lines equal for strcoll are ordered by their bytes (decision I4)
L4  plan.assemble: the link order of the recipe's environment; a command
    line variable wins (Make exports it to the recipe); no environment: C
L5  hello-world on nrf52840dk: the plan's link objects = `find | sort` of
    the objects of Make's compile commands (golden file) in the locale of
    the environment (C and en_US.UTF-8; plan only, no compiler)

Run: python3 -m unittest discover -s dist/tools/cmake_gen/tests -v
"""

import os
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
# pylint: disable=wrong-import-position
import locale_sort as E  # noqa: E402
import makeparity as M  # noqa: E402
import plan as P  # noqa: E402
import sample  # noqa: E402
import test_parity  # noqa: E402
from buildeval import BuildVariables  # noqa: E402

SORT = shutil.which("sort")
PATHS = ["/b/core_lib/thread.o", "/b/core/thread.o", "/b/core/lib/x.o", "/b/core/mutex.o",
         "/b/Core/a.o", "/b/core_lib/a.o", "/b/periph/uart.o", "/b/periph_common/init.o",
         "/b/application_hello-world/main.o", "/b/sys-x/a.o", "/b/sys_x/a.o", "/b/sys/a.o",
         "/b/cortexm_common/vectors_cortexm.o", "/b/cpu/vectors.o", "/b/a.b/c.o",
         "/b/ab/c.o", "/b/a-b/c.o", "/b/9/x.o", "/b/10/x.o"]


def installed(name: str) -> bool:
    """`locale -a` lists the locale (en_US.UTF-8 as en_US.utf8)."""
    if name in ("C", "POSIX"):
        return True
    try:
        out = subprocess.run(["locale", "-a"], capture_output=True, text=True,
                             check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        return False
    norm = lambda n: n.lower().replace("utf-8", "utf8")  # noqa: E731
    return norm(name) in {norm(n) for n in out}


def gnu_sort(lines: list, environ: dict) -> list:
    """GNU `sort` with nothing but PATH and `environ` in its environment."""
    res = subprocess.run([SORT], input="".join(line + "\n" for line in lines),
                         env=dict(environ, PATH=os.environ.get("PATH", "/usr/bin:/bin")),
                         capture_output=True, text=True, check=True)
    return res.stdout.split("\n")[:-1]


@unittest.skipIf(SORT is None, "sort is not installed")
class SortTest(unittest.TestCase):
    """L1."""

    def test_like_gnu_sort(self):
        for name in ("C", "en_US.UTF-8", "de_DE.UTF-8"):
            with self.subTest(locale=name):
                if not installed(name):
                    self.skipTest(f"{name} is not installed")
                self.assertEqual(E.sort_lines(list(reversed(PATHS)), name),
                                 gnu_sort(PATHS, {"LC_ALL": name}))

    def test_c_is_the_byte_order(self):
        self.assertEqual(E.sort_lines(PATHS, "C"), sorted(PATHS))

    def test_utf8_differs_from_c(self):
        # the probe: en_US.UTF-8 ignores punctuation first (core_lib/a.o
        # before core/mutex.o)
        if not installed("en_US.UTF-8"):
            self.skipTest("en_US.UTF-8 is not installed")
        order = E.sort_lines(PATHS, "en_US.UTF-8")
        self.assertNotEqual(order, sorted(PATHS))
        self.assertLess(order.index("/b/core_lib/a.o"), order.index("/b/core/mutex.o"))


@unittest.skipIf(SORT is None, "sort is not installed")
class SortLocaleTest(unittest.TestCase):
    """L2."""

    CASES = ({}, {"LC_ALL": "en_US.UTF-8"}, {"LANG": "en_US.UTF-8"},
             {"LC_COLLATE": "en_US.UTF-8"}, {"LANG": "en_US.UTF-8", "LC_COLLATE": "C"},
             {"LANG": "C", "LC_COLLATE": "en_US.UTF-8"},
             {"LC_ALL": "C", "LC_COLLATE": "en_US.UTF-8", "LANG": "en_US.UTF-8"},
             {"LC_ALL": "", "LANG": "en_US.UTF-8"},
             {"LC_ALL": "xx_YY.UTF-8"}, {"LANG": "xx_YY", "LC_COLLATE": "en_US.UTF-8"},
             {"LANG": "en_US.UTF-8", "LC_NUMERIC": "xx_YY"},
             {"LANG": "C", "LC_CTYPE": "en_US.UTF-8"}, {"LANG": "en_US.UTF-8", "LC_CTYPE": "C"},
             {"LANG": "de_DE.UTF-8", "LC_PAPER": "en_US.UTF-8"})

    def test_like_gnu_sort(self):
        if not installed("en_US.UTF-8"):
            self.skipTest("en_US.UTF-8 is not installed")
        for environ in self.CASES:
            with self.subTest(environ=environ):
                self.assertEqual(E.sort_lines(PATHS, E.sort_locale(environ)),
                                 gnu_sort(PATHS, environ))

    def test_names(self):
        for environ, name in (({}, "C"), (None, "C"), ({"LANG": "l"}, "l"),
                              ({"LANG": "l", "LC_COLLATE": "c"}, "c"),
                              ({"LANG": "l", "LC_COLLATE": "c", "LC_ALL": "a"}, "a"),
                              ({"LC_ALL": "", "LANG": "l"}, "l")):
            with self.subTest(environ=environ):
                self.assertEqual(E.collation(environ), name)

    def test_not_installed_is_c(self):
        self.assertEqual(E.sort_locale({"LC_ALL": "xx_YY.nothing"}), "C")
        self.assertEqual(E.sort_locale({"LANG": "C;LC_COLLATE=en_US.UTF-8"}), "C")
        self.assertEqual(E.sort_lines(PATHS, "xx_YY.nothing"), sorted(PATHS))


class TieTest(unittest.TestCase):
    """L3: unassigned code points are equal for strcoll in en_US.UTF-8."""

    def test_equal_lines_by_bytes(self):
        if not installed("en_US.UTF-8"):
            self.skipTest("en_US.UTF-8 is not installed")
        tie = ["/b/x͹.o", "/b/x͸.o"]
        self.assertEqual(E.sort_lines(tie, "en_US.UTF-8"), sorted(tie))
        self.assertEqual(E.sort_lines(list(reversed(tie)), "en_US.UTF-8"), sorted(tie))


class AssembleTest(unittest.TestCase):
    """L4."""

    @staticmethod
    def v(cmdline=None, **extra):
        values = {"APPLICATION_MODULE": "application_app", "APPDEPS": "", "USEMODULE": "core "
                  "core_lib", "PSEUDOMODULES": "", "BINDIR": "/b", "APPLICATION": "app",
                  "ELFFILE": "/b/app.elf", "BINFILE": "/b/app.bin", "BUILD_FILES": "/b/app.bin",
                  "LINK": "gcc", "RIOTBUILD_CONFIG_HEADER_C": "/b/riotbuild/riotbuild.h",
                  "RIOTTOOLS": "/t", "LAZYSPONGE": "/t/lazysponge.py", **extra}
        v = BuildVariables()
        for name, value in values.items():
            v.set(name, value, "simple")
        for name, value in (cmdline or {}).items():
            v.command_line(name, value)
        return v

    MODULES = [{"name": "core", "objects": [{"object": "/b/core/mutex.o"}]},
               {"name": "core_lib", "objects": [{"object": "/b/core_lib/a.o"}]},
               {"name": "application_app", "objects": [{"object": "/b/application_app/m.o"}]}]
    C_ORDER = ["/b/application_app/m.o", "/b/core/mutex.o", "/b/core_lib/a.o"]

    def link(self, v, environ):
        return P.assemble(v, self.MODULES, [], [], environ)["link"]

    def test_no_environment_is_c(self):
        self.assertEqual(self.link(self.v(), None)["objects"], self.C_ORDER)
        self.assertEqual(self.link(self.v(), {"PATH": "/bin"})["objects"], self.C_ORDER)

    def test_locale_of_the_environment(self):
        if not installed("en_US.UTF-8"):
            self.skipTest("en_US.UTF-8 is not installed")
        link = self.link(self.v(), {"LC_ALL": "en_US.UTF-8"})
        self.assertEqual(link["objects"],
                         ["/b/application_app/m.o", "/b/core_lib/a.o", "/b/core/mutex.o"])
        self.assertIn("/b/core_lib/a.o /b/core/mutex.o", link["command"])

    def test_command_line_wins(self):
        # `make LC_ALL=C`: Make exports the command line variable to the recipe
        link = self.link(self.v({"LC_ALL": "C"}), {"LC_ALL": "en_US.UTF-8"})
        self.assertEqual(link["objects"], self.C_ORDER)
        if installed("en_US.UTF-8"):   # only on the command line
            link = self.link(self.v({"LC_ALL": "en_US.UTF-8"}), {})
            self.assertNotEqual(link["objects"], self.C_ORDER)

    def test_recipe_environment(self):
        v = self.v({"BOARD": "b"})
        env = P.recipe_environment(v, {"LANG": "en_US.UTF-8", "X": "1"})
        self.assertEqual((env["LANG"], env["X"], env["BOARD"]), ("en_US.UTF-8", "1", "b"))


@unittest.skipIf(SORT is None, "sort is not installed")
class HelloWorldTest(unittest.TestCase):
    """L5."""

    APP = "hello-world"

    def make_objects(self) -> list:
        """The objects of Make's compile commands in the directories of
        Make's `find` (golden file, recorded with LC_ALL=C), with BINDIR."""
        text = sample.section(test_parity.golden(self.APP), sample.PREPARED)
        link = next(line for line in M.join_lines(text) if "$(find" in line)
        dirs = M.FIND_RE.search(link).group(1).split()
        objects = [o for o in test_parity.make_cmds(self.APP)["compile"]
                   if any(o.startswith(d) for d in dirs)]
        return [o.replace("@BINDIR@", test_parity.BINDIR) for o in objects]

    def plan_objects(self, environ: dict) -> list:
        plan = P.build_plan(os.path.join(P.RIOTBASE, sample.APPS[self.APP]),
                            {"BOARD": sample.BOARD, "BUILD_DIR": test_parity.BUILD_DIR,
                             "BINDIR": test_parity.BINDIR},
                            environ=dict(sample.environment(), **environ))
        return plan["link"]["objects"]

    def test_find_sort(self):
        objects = self.make_objects()
        self.assertEqual(len(objects), 44)
        for name in ("C", "en_US.UTF-8"):
            with self.subTest(locale=name):
                if not installed(name):
                    self.skipTest(f"{name} is not installed")
                expected = gnu_sort(objects, {"LC_ALL": name})
                self.assertEqual(self.plan_objects({"LC_ALL": name}), expected)
                if name != "C":   # the probe: the order differs from C
                    self.assertNotEqual(expected, sorted(objects))


if __name__ == "__main__":
    unittest.main()
