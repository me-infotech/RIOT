# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""The shared make call detector (dist/tools/migration/nomake.py) with the
positive and negative samples of the copies it replaces (cmake_gen, flash,
bindist, clean, term, info_boards, distclean, task_layer).

Run: python3 -m unittest discover -s dist/tools/migration/tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import nomake  # noqa: E402  pylint: disable=wrong-import-position

CALLS = ("make all", "cd x && make -C y", '"make" -C pkg', "$(MAKE) -C x", "${MAKE} -C x",
         "command = /bin/sh -c 'gmake x'", "COMMAND make", "x;make", "@make all",
         "@$(MAKE) -C x", "a | make", "(make x)", "X=make", "make", "\tmake clean",
         "echo `make info`", "`make`", "@make -C pkg distclean", "a & make -j2",
         "x\nmake y\n")
NO_CALLS = ("cmake --build b", "/usr/bin/cmake -E echo", "makefiles/cflags.build.yaml",
            "CMAKE_MAKE_PROGRAM", "remake", "make_it.sh", "Makefile.include",
            "-DMODULE_MAKE_X", "@cmake --build b", "just build", "automake-1.16",
            "makeinfo", "xmake", "make.py", "maker", "MAKE", "$(MAKEFLAGS)", "${MAKE_X}",
            "makefile", "")


class DetectorTest(unittest.TestCase):

    def test_finds_calls(self):
        for text in CALLS:
            with self.subTest(text=text):
                self.assertTrue(nomake.make_calls(text))
                self.assertTrue(nomake.MAKE_CALL.search(text))

    def test_ignores_other_words(self):
        for text in NO_CALLS:
            with self.subTest(text=text):
                self.assertEqual(nomake.make_calls(text), [])

    def test_messages(self):
        line = ('"to avoid incorrectly formatted output.\\nYou can use \'make doc-ci\' to build" \\')
        self.assertTrue(nomake.MAKE_CALL.findall(line), "the regex alone flags it")
        self.assertEqual(nomake.make_calls(line), [])
        self.assertTrue(nomake.make_calls(line + " && make all"), "the rest is checked")

    def test_count(self):
        self.assertEqual(len(nomake.make_calls("make a; make b && $(MAKE) c")), 3)


if __name__ == "__main__":
    unittest.main()
