#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""A1-A9: the steps of info_boards.py on fixtures.

A1 ALLBOARDS (boards.inc.mk:8, :11-14): directories, not `common`, sorted
A2 (I1, I2) the data check of a candidate: only boards/<board>/build.yaml
   counts (nrf52840dk), an alias or a board of another directory is
   outside the data, a board without directory is left to the resolution
A3 the exit 3 checks of the top-level make (alias BOARD, BOARDSDIRS,
   DEPENDENCY_DEBUG)
A4 (I3) candidates: from the environment filtered (:14-15), from the
   command line not, each once; without BOARDS all boards (:17)
A5 (G7) the sub-makes get the environment with the top-level value
A6 (I4) sorting as GNU `sort` in C and in a UTF-8 locale; the locale from
   LC_ALL, LC_COLLATE, LANG
A7 `xargs echo`: the words on one line, an empty line without words
A8 (I5) the file: rm -rf (file, directory, link), mkdir -p, touch, append
A9 (I1, I5) exit 3 in the resolution of a board writes nothing
A10 (D1) the board aliases: data as the source (makefiles/board_aliases.inc.yaml,
   the Make adapter included by board_alias.inc.mk), the alias applied as
   Make (BOARD override, BOARDS_SUPPORTED/UNSUPPORTED, TEST_ON_CI_BLACKLIST,
   a command line variable kept), Make's messages (native; deprecated, red
   on a terminal unless CC_NOCOLOR=1), refused for the board goals
"""

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

# pylint: disable=wrong-import-position
import info_boards as ib  # noqa: E402
import pipeline  # noqa: E402
import sample  # noqa: E402
from evaluate import Evaluator, OutOfScope  # noqa: E402
from variables import Variables  # noqa: E402

HELLO = os.path.join(sample.RIOTBASE, sample.HELLO)
BOARDS_DIR = os.path.join(sample.RIOTBASE, "boards")
SORT = shutil.which("sort")


def tree(root: str, entries: list):
    for entry in entries:
        path = os.path.join(root, entry)
        if entry.endswith("/"):
            os.makedirs(path, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8"):
                pass


class AllBoardsTest(unittest.TestCase):
    """A1."""

    def test_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree(tmp, ["a/zeta/", "a/alpha/", "a/common/", "a/.hidden/", "a/file",
                       "b/alpha/", "b/beta/"])
            self.assertEqual(ib.all_boards([os.path.join(tmp, "a"), os.path.join(tmp, "b"),
                                           os.path.join(tmp, "missing")]),
                             ["alpha", "beta", "zeta"])

    def test_repository(self):
        boards = ib.all_boards([BOARDS_DIR])
        self.assertIn("nrf52840dk", boards)
        self.assertNotIn("common", boards)
        self.assertGreater(len(boards), 250)


class BoardDataTest(unittest.TestCase):
    """A2."""

    ALIASES = {"native": "native64", "feather-nrf52840": "adafruit-feather-nrf52840-express",
               "dk": "nrf52840dk"}

    def check(self, board, dirs=(BOARDS_DIR,)):
        ib.check_board(list(dirs), board, self.ALIASES)

    def test_in_the_data(self):
        self.check("nrf52840dk")
        self.check("dk")                         # an alias of a board with data

    def test_outside_the_data(self):
        for board, text in (("native64", "boards/native64/build.yaml does not exist"),
                            ("arduino-uno", "boards/arduino-uno/build.yaml"),
                            ("native", r"native \(alias of native64\) is not in the data"),
                            ("feather-nrf52840", "alias of adafruit-feather-nrf52840-express")):
            with self.subTest(board=board):
                with self.assertRaisesRegex(OutOfScope, text):
                    self.check(board)

    def test_unknown_board_is_left_to_the_resolution(self):
        self.check("no-such-board")

    def test_board_of_another_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree(tmp, ["nrf52840dk/build.yaml"])
            with self.assertRaisesRegex(OutOfScope, "not in the data"):
                self.check("nrf52840dk", (tmp, BOARDS_DIR))
            self.check("nrf52840dk", (BOARDS_DIR, tmp))   # the first directory counts

    def test_only_nrf52840dk_has_data(self):
        """I2: the boards of the repository with build data."""
        self.assertEqual([b for b in ib.all_boards([BOARDS_DIR])
                          if os.path.isfile(os.path.join(BOARDS_DIR, b, ib.BOARD_DATA))],
                         ["nrf52840dk"])


class TopTest(unittest.TestCase):
    """A3, A4, A5."""

    def top(self, environ=None, **variables):
        return ib.evaluate_top(HELLO, {"BOARD": "nrf52840dk", **variables},
                               {"PATH": "/usr/bin:/bin", **(environ or {})})

    def test_checks(self):
        for environ, variables, text in (
                ({}, {"BOARDSDIRS": BOARDS_DIR}, "BOARDSDIRS is set"),
                ({"DEPENDENCY_DEBUG": "1"}, {}, "DEPENDENCY_DEBUG is set"),
                ({"MAKEFLAGS": "s"}, {}, "MAKEFLAGS is set"),
                ({"MFLAGS": "-s"}, {}, "MFLAGS is set"),
                ({"MAKEFILES": "x.mk"}, {}, "MAKEFILES is set")):
            with self.subTest(environ=environ, variables=variables):
                with self.assertRaisesRegex(OutOfScope, text):
                    self.top(environ, **variables)

    def test_default_board_of_the_application_is_an_alias(self):
        """D1: BOARD ?= native is native64, with Make's message."""
        top = ib.evaluate_top(HELLO, {}, {"BOARDS": "nrf52840dk native64",
                                          "BOARDS_UNSUPPORTED": "native"})
        self.assertEqual(top["candidates"], ["nrf52840dk"])
        self.assertEqual(top["messages"], [["raw", 'using BOARD="native64" as "native" on a '
                                                   f"{8 * struct.calcsize('l')}-bit system\n"]])
        self.assertEqual(top["aliases"]["native"], f"native{8 * struct.calcsize('l')}")

    def test_environment_is_filtered(self):
        top = self.top({"BOARDS": "a nrf52840dk b a"}, BOARDS_UNSUPPORTED="b")
        self.assertEqual((top["candidates"], top["fixed"]), (["a", "nrf52840dk"], None))
        top = self.top({"BOARDS": "a nrf52840dk"}, BOARDS_SUPPORTED="nrf%")
        self.assertEqual(top["candidates"], ["nrf52840dk"])

    def test_command_line_is_not_filtered(self):
        top = self.top(BOARDS="  a nrf52840dk  b a", BOARDS_UNSUPPORTED="b",
                       BOARDS_SUPPORTED="x")
        self.assertEqual(top["candidates"], ["a", "nrf52840dk", "b"])
        self.assertEqual(top["fixed"], "a nrf52840dk  b a")

    def test_command_line_wins_over_the_environment(self):
        top = self.top({"BOARDS": "native64"}, BOARDS="nrf52840dk")
        self.assertEqual((top["candidates"], top["fixed"]), (["nrf52840dk"], "nrf52840dk"))

    def test_all_boards_without_boards(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree(tmp, ["y/", "x/", "common/"])
            top = self.top(RIOTBOARD=tmp)
            self.assertEqual(top["candidates"], ["x", "y"])
            top = self.top(RIOTBOARD=tmp, EXTERNAL_BOARD_DIRS=BOARDS_DIR,
                           BOARDS_SUPPORTED="nrf52840dk")
            self.assertEqual(top["candidates"], ["nrf52840dk"])

    def test_bindirbase(self):
        self.assertEqual(self.top()["bindirbase"], os.path.join(HELLO, "bin"))
        self.assertEqual(self.top(APPDIR="/x")["bindirbase"], "/x/bin")
        self.assertEqual(self.top({"BINDIRBASE": "out"})["bindirbase"],
                         os.path.join(HELLO, "out"))

    def test_environment_of_the_sub_makes(self):
        top = self.top({"BOARDS": "nrf52840dk native64", "DEVELHELP": "0", "OTHER": "x"},
                       BOARDS_UNSUPPORTED="native64")
        env = top["environ"]
        self.assertEqual(env["BOARDS"], "nrf52840dk")   # Make's value is exported
        self.assertEqual(env["DEVELHELP"], "0")         # `?=` kept it
        self.assertEqual(env["OTHER"], "x")
        self.assertNotIn("BOARDS_UNSUPPORTED", env)     # command line: MAKEFLAGS, not env


class AliasTest(unittest.TestCase):
    """A10 (D1): makefiles/board_alias.inc.mk on the alias data."""

    def evaluator(self, isatty=lambda fd: False, **variables):
        v = Variables()
        for name, value in variables.items():
            v.set(name, value, "recursive")
        ev = Evaluator(v, HELLO)
        return ev, v

    def test_data_is_the_source(self):
        ev, v = self.evaluator(BOARD="nrf52840dk")
        self.assertIsNone(pipeline.board_alias(ev))
        bits = str(8 * struct.calcsize("l"))
        self.assertEqual(v.get("_platform_bits"), bits)
        self.assertEqual(pipeline.board_aliases(v),
                         {"feather-nrf52840": "adafruit-feather-nrf52840-express",
                          "feather-nrf52840-sense": "adafruit-feather-nrf52840-sense",
                          "native": "native" + bits})
        self.assertIn("makefiles/board_aliases.inc.yaml", ev.read)
        self.assertEqual((v.get("BOARD"), ev.messages), ("nrf52840dk", []))

    def test_native(self):
        ev, v = self.evaluator(BOARD="native", BOARDS_SUPPORTED="a native",
                               BOARDS_UNSUPPORTED="b", TEST_ON_CI_BLACKLIST="native")
        bits = str(8 * struct.calcsize("l"))
        self.assertEqual(pipeline.board_alias(ev), "native")
        self.assertEqual(v.get("BOARD"), "native" + bits)
        self.assertEqual(v.origin("BOARD"), "command line")            # override
        self.assertEqual(v.words("BOARDS_SUPPORTED"), ["a", "native", "native" + bits])
        self.assertEqual(v.words("BOARDS_UNSUPPORTED"), ["b"])
        self.assertEqual(v.words("TEST_ON_CI_BLACKLIST"), ["native", "native" + bits])
        self.assertEqual(ev.messages, [("raw", f'using BOARD="native{bits}" as "native" on '
                                               f"a {bits}-bit system\n")])

    def test_command_line_is_kept(self):
        ev, v = self.evaluator(BOARD="native")
        v.command_line("BOARDS_SUPPORTED", "native")
        pipeline.board_alias(ev)
        self.assertEqual(v.words("BOARDS_SUPPORTED"), ["native"])     # `+=` cannot change it

    def test_deprecated_alias(self):
        text = ('Warning: BOARD="feather-nrf52840" is a deprecated alias. Consider using '
                'BOARD="adafruit-feather-nrf52840-express" instead.\n')
        for isatty, nocolor, expected in (
                (lambda fd: False, "", text),
                (lambda fd: True, "", "\033[1;31m" + text + "\033[0m"),
                (lambda fd: True, "1", text),
                (lambda fd: fd == 1, "", text)):
            ev, v = self.evaluator(BOARD="feather-nrf52840", CC_NOCOLOR=nocolor)
            pipeline.board_alias(ev, isatty=isatty)
            with self.subTest(nocolor=nocolor, tty=isatty(1) and isatty(2)):
                self.assertEqual(ev.messages, [("raw", expected)])
                self.assertEqual(v.get("BOARD"), "adafruit-feather-nrf52840-express")

    def test_not_applied_for_the_board_goals(self):
        ev, v = self.evaluator(BOARD="native")
        self.assertEqual(pipeline.board_alias(ev, apply=False), "native")
        self.assertEqual((v.get("BOARD"), ev.messages), ("native", []))

    def test_adapter(self):
        """The Make file includes the adapter generated from the data where
        the aliases were, after `_platform_bits`, and holds no alias."""
        with open(os.path.join(sample.RIOTBASE, "makefiles", "board_alias.inc.mk"),
                  encoding="utf-8") as file:
            text = file.read()
        self.assertIn("_platform_bits := $(shell getconf LONG_BIT)\n"
                      "include $(RIOTMAKE)/board_aliases.inc.mk\n", text)
        self.assertNotRegex(text, r"(?m)^BOARD_ALIAS \+=")
        with open(os.path.join(sample.RIOTBASE, "makefiles", "board_aliases.inc.mk"),
                  encoding="utf-8") as file:
            adapter = file.read()
        self.assertTrue(adapter.startswith("# Generated from board_aliases.inc.yaml"))
        self.assertIn("BOARD_ALIAS += native:native$(_platform_bits)\n", adapter)


class SortTest(unittest.TestCase):
    """A6."""

    LINES = ["nrf52840dk ", "nrf52840-mdk ", "nrf52840dongle ", "Nrf52 ", "native64 ",
             "native32 ", "esp32_s3 ", "esp32-s3 ", "esp32s3 ", "b-l072z-lrwan1 ", "a b ",
             "ab ", "a_b ", "_a ", "Z ", "z ", "10 ", "9 ", "nrf52840dk ", "", " x"]

    def gnu_sort(self, lines, name):
        res = subprocess.run([SORT], input="".join(line + "\n" for line in lines),
                             env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                                  "LC_ALL": name}, capture_output=True, text=True, check=True)
        return res.stdout.split("\n")[:-1]

    @unittest.skipIf(SORT is None, "sort is not installed")
    def test_c(self):
        self.assertEqual(ib.sort_lines(self.LINES, "C"), self.gnu_sort(self.LINES, "C"))
        self.assertEqual(ib.sort_lines(self.LINES, "C"), sorted(self.LINES))

    @unittest.skipIf(SORT is None, "sort is not installed")
    def test_utf8(self):
        tested = 0
        for name in ("en_US.UTF-8", "de_DE.UTF-8", "C.UTF-8"):
            try:
                import locale  # pylint: disable=import-outside-toplevel
                old = locale.setlocale(locale.LC_COLLATE)
                locale.setlocale(locale.LC_COLLATE, name)
                locale.setlocale(locale.LC_COLLATE, old)
            except locale.Error:
                continue
            tested += 1
            with self.subTest(locale=name):
                self.assertEqual(ib.sort_lines(self.LINES, name),
                                 self.gnu_sort(self.LINES, name))
        if not tested:
            self.skipTest("no UTF-8 locale installed")

    def test_utf8_differs_from_c(self):
        """The probe: in en_US.UTF-8 `sort` ignores case and punctuation
        first, so the order is not the byte order."""
        try:
            order = ib.sort_lines(["b ", "A ", "a "], "en_US.UTF-8")
        except Exception:  # pylint: disable=broad-except
            self.skipTest("en_US.UTF-8")
        if order == sorted(["b ", "A ", "a "]):
            self.skipTest("en_US.UTF-8 is not installed")
        self.assertEqual(order, ["a ", "A ", "b "])

    def test_unknown_locale_is_c(self):
        self.assertEqual(ib.sort_lines(self.LINES, "xx_YY.nothing"), sorted(self.LINES))

    def test_collation_variable(self):
        for environ, name in (({}, "C"), ({"LANG": "l"}, "l"),
                              ({"LANG": "l", "LC_COLLATE": "c"}, "c"),
                              ({"LANG": "l", "LC_COLLATE": "c", "LC_ALL": "a"}, "a"),
                              ({"LC_ALL": "", "LANG": "l"}, "l")):
            with self.subTest(environ=environ):
                self.assertEqual(ib.collation(environ), name)


class OutputTest(unittest.TestCase):
    """A7."""

    def test_xargs_echo(self):
        self.assertEqual(ib.output([], {}), "")
        self.assertEqual(ib.output(["b ", "a  c ", "   "], {}), "a c b")


class FileOpsTest(unittest.TestCase):
    """A8."""

    def test_reset_and_append(self):
        with tempfile.TemporaryDirectory() as tmp:
            for setup in ("none", "file", "directory", "link"):
                path = os.path.join(tmp, setup, "bin", ib.MARKER)
                os.makedirs(os.path.dirname(path))
                target = os.path.join(tmp, setup, "target")
                os.makedirs(target)
                if setup == "file":
                    with open(path, "w", encoding="utf-8") as file:
                        file.write("old \n")
                elif setup == "directory":
                    os.makedirs(os.path.join(path, "sub"))
                elif setup == "link":
                    os.symlink(target, path)
                ib.reset(path)
                ib.append(path, "nrf52840dk")
                with self.subTest(setup=setup):
                    with open(path, encoding="utf-8") as file:
                        self.assertEqual(file.read(), "nrf52840dk \n")
                    self.assertTrue(os.path.isdir(target))   # rm -rf removes the link only
            path = os.path.join(tmp, "new", "deep", ib.MARKER)
            ib.reset(path)                                    # mkdir -p
            self.assertEqual(os.path.getsize(path), 0)


class NothingWrittenTest(unittest.TestCase):
    """A9."""

    def test_out_of_scope_in_the_resolution_of_a_board(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(OutOfScope, "pkg/lwip"):
                ib.info_boards_supported(HELLO, {"BOARD": "nrf52840dk", "USEPKG": "lwip",
                                                 "BINDIRBASE": tmp},
                                         {"BOARDS": "nrf52840dk"})
            self.assertEqual(os.listdir(tmp), [])


if __name__ == "__main__":
    unittest.main()
