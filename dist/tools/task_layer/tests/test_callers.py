#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""
Unit tests for the callers of the migrated targets (step R4).

* C1  the executing callers (.murdock, compile_and_test_for_board.py,
      compile_like_murdock.py, testrunner/spawn.py, tests/*/01-run.py) keep
      calling make and do not call just: they work for all boards and
      applications, the just commands only for the data. Switching one is a
      decision, so this allow-list fails until it is changed on purpose;
* C2  the documentation of the nrf52840dk uses `just term`, make stays as
      the alternative;
* C3  `just term` runs term.py for a board in the data (exit 0) and ends
      with exit 3 and the hint for a board outside it;
* C4  the build system guide names every public just recipe.

Nothing is built or run: just is asked for its dry run.

Run: python3 -m unittest discover -s dist/tools/task_layer/tests -v
"""
import json
import os
import re
import shutil
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
RIOTBASE = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
JUST = shutil.which("just")
JUSTFILE = os.path.join(RIOTBASE, "justfile")

# File -> pattern that proves it runs make (a command, not a comment).
EXECUTING_CALLERS = {
    ".murdock": r"(^|[\s$(`])make\s+(-f|-s|--no-print-directory|-C)",
    "dist/tools/compile_and_test_for_board/compile_and_test_for_board.py":
        r"MAKE\s*=\s*os\.environ\.get\(\"MAKE\",\s*\"make\"\)",
    "dist/tools/compile_test/compile_like_murdock.py": r"cmd = \(?f?'(FEATURES_REQUIRED=\S+ )?make\b",
    "dist/pythonlibs/testrunner/spawn.py": r"MAKE\s*=\s*os\.environ\.get\('MAKE',\s*'make'\)",
}
# A just command in a file: the program name as a string, `$(JUST)` or a
# recipe name after `just` (plain prose such as "just like" is no call).
RECIPES = ("build|flash|bindist|clean|distclean|term|cleanterm|debug|debug-server|"
           "debug-client|reset|test|test-available|menuconfig|info-boards-supported|"
           "doc|list-ttys|print-versions|generate-features|pkg-clean|--\\w+")
JUST_CALL = re.compile(r"""['"]just['"]|\$\{?\(?JUST\b|(^|[;&|(`]|\$\()\s*just\s+(%s)\b""" % RECIPES,
                       re.M)

DOC = "boards/nrf52840dk/doc.md"
GUIDE = "doc/guides/build-system/build_system.mdx"
APP = "examples/basic/hello-world"


def read(path):
    with open(os.path.join(RIOTBASE, path), encoding="utf-8") as file:
        return file.read()


def run(args):
    return subprocess.run(args, capture_output=True, text=True, check=False, cwd=RIOTBASE)


def code_lines(text):
    """Lines that are not comments (# or //)."""
    return [line for line in text.splitlines()
            if not line.lstrip().startswith(("#", "//"))]


class ExecutingCallersKeepMakeTest(unittest.TestCase):
    """C1"""

    def test_callers_call_make(self):
        for path, pattern in EXECUTING_CALLERS.items():
            with self.subTest(path=path):
                self.assertTrue(re.search(pattern, "\n".join(code_lines(read(path))), re.M),
                                "no longer calls make: update the allow-list on purpose")

    def test_callers_do_not_call_just(self):
        for path in EXECUTING_CALLERS:
            with self.subTest(path=path):
                self.assertIsNone(JUST_CALL.search("\n".join(code_lines(read(path)))),
                                  "calls just: all boards need make (decision E-R4-1)")

    def test_application_tests_do_not_call_just(self):
        result = run(["git", "ls-files", "--cached", "--others", "--exclude-standard",
                      "tests/*01-run.py", "examples/*01-run.py"])
        if result.returncode != 0:
            self.skipTest("not a git checkout: " + result.stderr.strip())
        scripts = [p for p in result.stdout.split("\n") if p.endswith("01-run.py")]
        self.assertGreater(len(scripts), 100)
        for path in scripts:
            with self.subTest(path=path):
                self.assertIsNone(JUST_CALL.search("\n".join(code_lines(read(path)))),
                                  "calls just: switch it on purpose (decision E-R4-1)")

    def test_detectors_find_what_they_should(self):
        self.assertTrue(JUST_CALL.search("subprocess.run(['just', 'term'])"))
        self.assertTrue(JUST_CALL.search("    just flash examples/x nrf52840dk"))
        self.assertTrue(JUST_CALL.search('cmd = ("just", "reset")'))
        self.assertIsNone(JUST_CALL.search("just like make, adjust the value"))
        self.assertIsNone(JUST_CALL.search("lets just test it"))
        self.assertIsNone(JUST_CALL.search("make term"))


class DocumentationTest(unittest.TestCase):
    """C2"""

    def test_nrf52840dk_doc_uses_just_term_and_keeps_make(self):
        text = read(DOC)
        self.assertIn("\njust term examples/basic/hello-world nrf52840dk\n", text)
        self.assertIn("\nmake BOARD=nrf52840dk -C examples/basic/hello-world term\n", text)
        self.assertLess(text.index("just term"), text.index("make BOARD=nrf52840dk"),
                        "just first, make as the alternative")


@unittest.skipIf(JUST is None, "just is not installed")
class TermRecipeTest(unittest.TestCase):
    """C3"""

    def test_term_in_the_data_runs_term_py(self):
        result = run([JUST, "--justfile", JUSTFILE, "--dry-run", "term", APP, "nrf52840dk"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("./dist/tools/term/term.py term -C 'examples/basic/hello-world' "
                      "BOARD='nrf52840dk'", result.stderr)

    def test_term_outside_the_data_exits_3_with_the_hint(self):
        # term.py stops at the missing data before any terminal is started.
        result = run([JUST, "--justfile", JUSTFILE, "term", APP, "samr21-xpro"])
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn("open the terminal with make", result.stderr)


@unittest.skipIf(JUST is None, "just is not installed")
class GuideTest(unittest.TestCase):
    """C4"""

    @classmethod
    def setUpClass(cls):
        result = subprocess.run([JUST, "--justfile", JUSTFILE, "--dump", "--dump-format", "json"],
                                capture_output=True, text=True, check=True)
        cls.recipes = sorted(n for n, r in json.loads(result.stdout)["recipes"].items()
                             if not r["private"])
        text = read(GUIDE)
        start = text.index("## Commands without Make")
        end = text.find("\n## ", start + 1)
        cls.section = text[start:end]

    def test_section_exists_with_scope_and_fallback(self):
        for needle in ("just <target> <application> <board>", "nrf52840dk",
                       "examples/basic/hello-world", "examples/networking/gnrc/networking",
                       "examples/advanced/bindist", "exit status 3", "Make keeps every target"):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.section)

    def test_every_recipe_is_named(self):
        for name in self.recipes:
            with self.subTest(recipe=name):
                self.assertRegex(self.section, r"`just " + re.escape(name) + r"(?![\w-])",
                                 "recipe not documented in " + GUIDE)


if __name__ == "__main__":
    unittest.main()
