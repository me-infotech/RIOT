#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""B9: schema 5 of the data format (step G2A-3) - the value `lines`, a
value of several lines (the header text of autoconf.h,
makefiles/kconfig.build.yaml):

  set: {var: X, value: {lines: [LINE, …]}, export?: true}
  LINE: a text, or a list of parts (texts and `when` values) written one
        after the other

The value is the lines joined by newlines. Make: `define X` / the lines /
`endef` (then `export X`); the body lines are not indented, Make keeps the
last newline before `endef` out of the value.

V validator: accepted forms, rejected ones (positive and negative samples),
  schema 5 needed
G generator: the Make text
E evaluator and Make: the build without Make and GNU Make give the same
  value, byte for byte (also with `when` both ways and inside a section)

Run: python3 -m unittest discover -s dist/tools/config_data/build_tests -v
"""

import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# pylint: disable=wrong-import-position
import common as C  # noqa: E402  (sets sys.path)
import generate  # noqa: E402
import rules as R  # noqa: E402
import schema  # noqa: E402
from variables import Variables  # noqa: E402

HEADER = [[{"when": {"test": {"var": "OS", "match": ["MINGW%", "CYGWIN%", "MSYS%"]},
                     "then": "/"}}, "/* RIOT Configuration File */"], ""]


def doc(*rules, version=5):
    return {"schema": version, "rules": list(rules)}


def lines_set(lines, **extra):
    return {"set": {"var": "X", "value": {"lines": lines}, **extra}}


class ValidatorTest(unittest.TestCase):
    """V."""

    VALID = [
        lines_set(["a", ""]),
        lines_set(["one"]),
        lines_set(["${A} and ${B}", "", "last"], export=True),
        lines_set(HEADER, export=True),
        lines_set([["x", {"when": {"test": {"var": "T"}, "else": "y"}}]]),
        lines_set(["a"], flavor="recursive"),
    ]
    INVALID = [
        (lines_set([]), "non-empty list"),
        (lines_set("a"), "non-empty list"),
        (lines_set([[]]), "empty list"),
        (lines_set(["a"], flavor="simple"), "flavor recursive"),
        (lines_set(["a"], flavor="conditional"), "flavor recursive"),
        (lines_set(["a\nb"]), "one line"),
        (lines_set(["$(shell x)"]), "only allowed in a reference"),
        (lines_set(["a # b"]), "`#` is not allowed"),
        (lines_set(["endef"]), "must not be `define` or `endef`"),
        (lines_set(["  define Y"]), "must not be `define` or `endef`"),
        (lines_set([[{"files": {"match": ["*.c"]}}]]), "a text or a `when` value"),
        (lines_set([[{"when": {"test": {"var": "T"}, "then": "a,b"}}]]), "`,` is not allowed"),
        ({"set": {"var": "X", "value": {"lines": ["a"], "when": {}}}}, "exactly one key"),
        ({"add": {"X": [{"lines": ["a"]}]}}, "only the value of a recursive `set`"),
        ({"set": {"var": "X", "value": {"when": {"test": {"var": "T"},
                                                 "then": "a"}}}, "lines": 1}, "unknown key"),
    ]

    def test_valid(self):
        for rule in self.VALID:
            with self.subTest(rule=rule):
                self.assertEqual(schema.validate(doc(rule)), [])
                self.assertEqual(R.needed_schema([rule]), 5)

    def test_invalid(self):
        for rule, text in self.INVALID:
            with self.subTest(rule=rule):
                problems = schema.validate(doc(rule))
                self.assertTrue(any(text in p for p in problems), problems)

    def test_needs_schema_5(self):
        problems = schema.validate(doc(lines_set(["a"]), version=4))
        self.assertEqual(problems, ["schema: the rules need schema 5"])
        self.assertEqual(R.needed_schema([{"set": {"var": "X", "value": "a"}}]), 1)


class GeneratorTest(unittest.TestCase):
    """G."""

    def test_define(self):
        self.assertEqual(generate.lines([lines_set(HEADER, export=True)]), [
            "define X",
            "$(if $(filter MINGW% CYGWIN% MSYS%,$(OS)),/)/* RIOT Configuration File */",
            "",
            "endef",
            "export X"])

    def test_inside_a_block_the_body_is_not_indented(self):
        rule = {"if": {"equals": {"A": "1"}}, "then": [lines_set(["${A} b", "c"])]}
        self.assertEqual(generate.lines([rule]), [
            "ifeq ($(A),1)", "  define X", "$(A) b", "c", "  endef", "endif"])


def make_value(text: str, variables: dict) -> str:
    """GNU Make's value of X after reading `text` (X written byte for byte
    to a file by $(file …), with an end mark: a final newline is kept)."""
    with tempfile.TemporaryDirectory() as tmp:
        makefile, out = os.path.join(tmp, "Makefile"), os.path.join(tmp, "x.out")
        with open(makefile, "w", encoding="utf-8") as file:
            file.write(text + f"\n$(file >{out},$(X)@END@)\nall: ;\n")
        subprocess.run(["make", "-s", "-f", makefile] + [f"{k}={v}" for k, v in variables.items()],
                       cwd=tmp, capture_output=True, check=True)
        with open(out, encoding="utf-8") as file:
            return file.read()[:-len("@END@\n")]   # $(file >…) adds a newline


class EvaluatorTest(unittest.TestCase):
    """E."""

    CASES = [
        (["a", ""], {}), (["one"], {}), (["${A} b", "", "  c"], {"A": "1"}),
        (HEADER, {"OS": "Linux"}), (HEADER, {"OS": "MINGW64_NT-10.0"}),
        (HEADER, {"OS": "MSYS_NT"}),
    ]

    def python_value(self, lines, variables):
        v = Variables()
        for name, value in variables.items():
            v.command_line(name, value)
        v.set("X", {"lines": lines}, "recursive")
        return v.get("X")

    def test_evaluator(self):
        self.assertEqual(self.python_value(HEADER, {"OS": "Linux"}),
                         "/* RIOT Configuration File */\n")
        self.assertEqual(self.python_value(HEADER, {"OS": "CYGWIN_NT"}),
                         "//* RIOT Configuration File */\n")

    @unittest.skipIf(C.MAKE is None, "GNU Make is not installed")
    def test_make_gives_the_same_value(self):
        for lines, variables in self.CASES:
            for block in (False, True):
                rule = lines_set(lines, export=True)
                rules = ([{"section": "values"}, rule] if block else [rule])
                text = generate.make_text(rules, "x.build.yaml", "x.mk" if block else None)
                if block:
                    text = "RIOT_BUILD_SECTION := values\n" + text
                with self.subTest(lines=lines, variables=variables, section=block):
                    self.assertEqual(make_value(text, variables),
                                     self.python_value(lines, variables))


if __name__ == "__main__":
    unittest.main()
