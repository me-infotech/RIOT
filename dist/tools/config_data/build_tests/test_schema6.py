#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""B10: schema 6 of the data format (step G0-4, decision of 2026-12-03) -
the rule `build_system: riot`: the application enters RIOT's build system,
and its data no longer name a Make file. Make (generated):
`include $(RIOTBASE)/Makefile.include`; the names and their files are one
table, rules.BUILD_SYSTEMS.

V validator: accepted and rejected forms, schema 6 needed
G generator: the Make text; the generated application Makefiles are the
  ones of the base (generate --check is B5)
T translator: `include $(RIOTBASE)/Makefile.include` becomes the rule,
  other includes stay includes; round trip rule -> Make -> rule
E evaluator: the rule runs the same hook (the pipeline) as the include did;
  an application without it is still an error
A the three applications of the scope use the rule, none names
  Makefile.include

Run: python3 -m unittest discover -s dist/tools/config_data/build_tests -v
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# pylint: disable=wrong-import-position
import common as C  # noqa: E402  (sets sys.path)
import generate  # noqa: E402
import rules as R  # noqa: E402
import schema  # noqa: E402
import translate  # noqa: E402
from evaluate import Evaluator, ResolveError  # noqa: E402
from variables import Variables  # noqa: E402

APPS = ("examples/basic/hello-world", "examples/networking/gnrc/networking",
        "examples/advanced/bindist")


def doc(*rules, version=6):
    return {"schema": version, "rules": list(rules)}


class ValidatorTest(unittest.TestCase):
    """V."""

    def test_accepted(self):
        self.assertEqual(schema.validate(doc({"build_system": "riot"})), [])
        self.assertEqual(schema.validate(doc({"comment": "enter", "build_system": "riot"})), [])
        self.assertEqual(schema.validate(doc(
            {"if": {"defined": "X"}, "then": [{"build_system": "riot"}]})), [])

    def test_rejected(self):
        for value in ("make", "", None, ["riot"], {"riot": 1}, "RIOT"):
            with self.subTest(value=value):
                self.assertTrue(schema.validate(doc({"build_system": value})))
        self.assertTrue(schema.validate(doc({"build_system": "riot",
                                             "include": {"path": "x"}})), "two actions")

    def test_needs_schema_6(self):
        self.assertEqual(R.needed_schema([{"build_system": "riot"}]), 6)
        for version in (1, 5):
            with self.subTest(version=version):
                self.assertTrue(schema.validate(doc({"build_system": "riot"}, version=version)))


class GeneratorTest(unittest.TestCase):
    """G."""

    def test_make_text(self):
        # pylint: disable=protected-access
        self.assertEqual(generate._action({"build_system": "riot"}, ""),
                         ["include $(RIOTBASE)/Makefile.include"])
        self.assertEqual(R.BUILD_SYSTEMS, {"riot": "${RIOTBASE}/Makefile.include"})


class TranslatorTest(unittest.TestCase):
    """T."""

    def test_include_of_the_build_system(self):
        # pylint: disable=protected-access
        self.assertEqual(translate._include("include $(RIOTBASE)/Makefile.include"),
                         [{"build_system": "riot"}])

    def test_other_includes_stay(self):
        for code in ("include $(RIOTBASE)/Makefile.dep", "-include $(RIOTBASE)/Makefile.include",
                     "include $(RIOTBOARD)/common/nrf52/Makefile.include",
                     "include $(RIOTBASE)/makefiles/Makefile.include"):
            with self.subTest(code=code):
                rules = translate._include(code)  # pylint: disable=protected-access
                self.assertNotIn("build_system", rules[0])
                self.assertIn("include", rules[0])

    def test_round_trip(self):
        # pylint: disable=protected-access
        make = generate._action({"build_system": "riot"}, "")[0]
        self.assertEqual(translate._include(make), [{"build_system": "riot"}])


class EvaluatorTest(unittest.TestCase):
    """E."""

    def run_rules(self, rules: list) -> list:
        with tempfile.TemporaryDirectory() as tmp:
            v = Variables()
            v.set("RIOTBASE", R.RIOTBASE, "simple")
            ev = Evaluator(v, tmp)
            calls = []
            ev.hooks["Makefile.include"] = lambda: calls.append("pipeline")
            ev.run(rules, "riot-app.yaml")
            return calls

    def test_rule_runs_the_hook_like_the_include(self):
        self.assertEqual(self.run_rules([{"build_system": "riot"}]), ["pipeline"])
        self.assertEqual(self.run_rules([{"include": {"path": "${RIOTBASE}/Makefile.include"}}]),
                         ["pipeline"])

    def test_application_without_it_is_an_error(self):
        import resolver  # noqa: E402  pylint: disable=import-outside-toplevel
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "riot-app.yaml"), "w", encoding="utf-8") as file:
                file.write("schema: 1\nrules:\n  - set: {var: APPLICATION, value: x}\n")
            with self.assertRaises(ResolveError):
                resolver.resolve(tmp, {"BOARD": "nrf52840dk"})


class ApplicationsTest(unittest.TestCase):
    """A."""

    def test_scope_applications(self):
        for app in APPS:
            with self.subTest(app=app):
                path = os.path.join(R.RIOTBASE, app, "riot-app.yaml")
                with open(path, encoding="utf-8") as file:
                    text = file.read()
                self.assertIn("- build_system: riot\n", text)
                self.assertNotIn("Makefile.include", text)
                self.assertEqual(R.load_yaml(path)["schema"], 6)

if __name__ == "__main__":
    unittest.main()
