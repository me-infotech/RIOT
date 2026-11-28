# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""V1-V7: the variables of the environment as GNU Make takes them
(environment.py, step g3-04), for the build and, through the same module,
for every command without Make.

V1  `?=` keeps a variable of the environment, `=` and `:=` replace it, `+=`
    appends to it
V2  a command line variable wins over the environment
V3  not imported: SHELL, MAKEFLAGS, MFLAGS, MAKELEVEL, … and names that are
    no Make names
V4  export: every variable of the environment reaches recipes and
    sub-makes with Make's value (also when a Make file replaced it), an
    unexported one (`unexport`, Makefile.base:14 `unexport DIRS`) does not
    and is removed from a recipe's environment
V5  MAKEFLAGS or MFLAGS in the environment: exit 3 (build, generate, plan)
V6  parity: the plan with the environment of each case of
    sample.ENV_CASES has Make's commands (golden file
    environment__nrf52840dk.txt, record_environment.py, base 07f71e61f8)
V7  the command line tool reads its environment: `plan` (run by CMake at
    configure time) and `build` through CMake

Run: python3 -m unittest discover -s dist/tools/cmake_gen/tests -v
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
sys.path.insert(0, TOOL)
sys.path.insert(0, HERE)
# pylint: disable=wrong-import-position
import environment as E  # noqa: E402
import makeparity as M  # noqa: E402
import plan as P  # noqa: E402
import record_environment  # noqa: E402
import sample  # noqa: E402
import test_parity  # noqa: E402
from buildeval import BuildVariables, BuildEvaluator, OutOfScope  # noqa: E402

BASE = "07f71e61f8"
CMAKE, NINJA = shutil.which("cmake"), shutil.which("ninja")
CLI = os.path.join(TOOL, "cmake_gen.py")


def variables(environ: dict, command_line: dict = None) -> BuildVariables:
    v = BuildVariables(P.PROVIDERS)
    E.import_environment(v, environ)
    for name, value in (command_line or {}).items():
        v.command_line(name, value)
    return v


class AssignmentTest(unittest.TestCase):
    """V1, V2."""

    def test_conditional_keeps_the_environment(self):
        v = variables({"A": "env"})
        v.set("A", "file", "conditional")
        self.assertEqual((v.get("A"), v.origin("A")), ("env", E.ENVIRONMENT))

    def test_recursive_and_simple_replace_it(self):
        v = variables({"A": "env", "B": "env"})
        v.set("A", "file", "recursive")
        v.set("B", "file", "simple")
        self.assertEqual((v.get("A"), v.get("B")), ("file", "file"))
        self.assertEqual(v.origin("A"), "file")

    def test_add_appends(self):
        v = variables({"A": "env"})
        v.add("A", "more")
        self.assertEqual(v.get("A"), "env more")

    def test_environment_value_is_recursive(self):
        # Make takes a variable of the environment as recursive: a reference
        # in it is expanded when it is used
        v = variables({"A": "${B}"})
        v.set("B", "late", "simple")
        self.assertEqual(v.get("A"), "late")

    def test_command_line_wins(self):
        v = variables({"A": "env"}, {"A": "cli"})
        for flavor in ("conditional", "recursive", "simple"):
            v.set("A", "file", flavor)
        v.add("A", "more")
        self.assertEqual(v.get("A"), "cli")

    def test_evaluated_with_the_data(self):
        # hello-world on nrf52840dk, values measured with GNU Make 4.3 at the
        # base (make info-debug-variable-X with the variable in the environment)
        app = os.path.join(P.RIOTBASE, sample.APPS["hello-world"])
        cases = [({"VERBOSE_ASSERT": "1", "DEVELHELP": "0"}, {}, "DEVELHELP", "1"),  # :=
                 ({"VERBOSE_ASSERT": "1"}, {"DEVELHELP": "0"}, "DEVELHELP", "0"),
                 ({"DEVELHELP": "0"}, {}, "DEVELHELP", "0"),                          # ?=
                 ({"BINDIRBASE": "/g3/bin"}, {}, "BINDIR", "/g3/bin/nrf52840dk"),
                 ({"QUIET": "0"}, {}, "Q", "")]
        for environ, cli, name, value in cases:
            with self.subTest(environ=environ, cli=cli):
                ev = P.evaluate_application(app, dict(cli, BOARD=sample.BOARD), environ)
                self.assertEqual(ev.v.get(name).strip(), value)


class ImportTest(unittest.TestCase):
    """V3."""

    def test_not_imported(self):
        environ = {name: "x" for name in E.NOT_IMPORTED}
        environ.update({"A.B": "x", "1A": "x", "": "x", "OK_1": "y"})
        v = variables(environ)
        self.assertEqual([n for n in environ if v.defined(n)], ["OK_1"])

    def test_none_is_no_environment(self):
        self.assertEqual(variables(None).names(), [])


class ExportTest(unittest.TestCase):
    """V4."""

    def test_exported_with_makes_value(self):
        v = variables({"A": "env", "B": "env", "SHELL": "/bin/x"})
        v.set("A", "file")
        self.assertEqual(E.exported(v, {"A": "env", "B": "env", "SHELL": "/bin/x"}),
                         {"A": "file", "B": "env"})

    def test_unexported_is_withheld(self):
        v = variables({"RCFLAGS": "-DX", "A": "a"})
        ev = BuildEvaluator(v, P.RIOTBASE)
        ev.run([{"unexport": ["RCFLAGS"]}])
        environ = {"RCFLAGS": "-DX", "A": "a"}
        self.assertEqual(E.exported(v, environ), {"A": "a"})
        self.assertEqual(E.withheld(v, environ), ["RCFLAGS"])
        env = E.child_environment({"RCFLAGS": "-DX", "A": "a", "PATH": "/p"}, {"A": "b"},
                                  ["RCFLAGS"])
        self.assertEqual(env, {"A": "b", "PATH": "/p"})
        ev.run([{"export": ["RCFLAGS"]}])     # a later export exports it again
        self.assertEqual(E.withheld(v, environ), [])

    def test_sub_make_environment(self):
        v = variables({"A": "env", "DIRS": "x"})
        v.set("A", "file")
        env = P.passed_on(v, E.exported(v, {"A": "env", "DIRS": "x"}), [])
        self.assertEqual(env, {"A": "file", "DIRS": "x"})
        child = P.child(env, {}, P.RIOTBASE)
        child.set("A", "module")
        P.makefile_base(child, os.path.join(P.RIOTBASE, "core"))  # unexport DIRS
        self.assertEqual(P.passed_on(child, env, []), {"A": "module"})


class MakeflagsTest(unittest.TestCase):
    """V5."""

    def test_check(self):
        E.check_environment({"MAKEFLAGS": " ", "MFLAGS": "", "MAKEFILES": " "}, "x")
        E.check_environment(None, "x")
        for name in ("MAKEFLAGS", "MFLAGS", "MAKEFILES"):
            with self.subTest(name=name), self.assertRaises(OutOfScope):
                E.check_environment({name: "-j4"}, "build with make")
        with self.assertRaisesRegex(OutOfScope, "MAKEFILES is set in the environment "
                                                r"\(a.mk b.mk\): GNU Make would read"):
            E.check_makefiles({"MAKEFILES": "a.mk b.mk"}, "build with make")

    def test_exit_3(self):
        for command, (name, value) in [(c, nv) for c in ("build", "generate", "plan")
                                       for nv in (("MAKEFLAGS", "QUIET=0"),
                                                  ("MAKEFILES", "x.mk"))]:
            with self.subTest(command=command, name=name), tempfile.TemporaryDirectory() as tmp:
                # if the check failed, nothing may be fetched: BUILD_DIR
                # below tmp, git only for local files
                argv = [sys.executable, CLI, command, "-C", sample.APPS["hello-world"],
                        f"BOARD={sample.BOARD}", "-B", tmp, f"BINDIR={tmp}",
                        f"BUILD_DIR={os.path.join(tmp, 'build')}"]
                res = subprocess.run(argv, cwd=P.RIOTBASE, capture_output=True, text=True,
                                     env=dict(sample.environment(), **{name: value},
                                              GIT_ALLOW_PROTOCOL="file"),
                                     check=False)
                self.assertEqual(res.returncode, 3, res.stderr)
                self.assertIn(f"{name} is set in the environment ({value})", res.stderr)
                self.assertEqual(os.listdir(tmp), [])


def golden() -> tuple:
    return sample.read_golden(sample.env_golden_path())


def plan_commands(case: str, build_dir="/nonexistent-g3/build",
                  bindir="/nonexistent-g3/bin/nrf52840dk") -> dict:
    app, environ, cli = sample.ENV_CASES[case]
    plan = P.build_plan(os.path.join(P.RIOTBASE, sample.APPS[app]),
                        dict(cli, BOARD=sample.BOARD, BUILD_DIR=build_dir, BINDIR=bindir),
                        environ=dict(sample.environment(), **environ))
    mapping = {bindir: "@BINDIR@", build_dir: "@BUILD_DIR@", P.RIOTBASE: "@RIOTBASE@"}
    return M.plan_commands(plan, mapping)


@unittest.skipUnless(test_parity.golden_host_matches(), test_parity.GOLDEN_HOST)
class ParityTest(unittest.TestCase):
    """V6."""

    def test_golden_file(self):
        head, sections = golden()
        self.assertTrue(any(line.startswith(f"# commit: {BASE}") for line in head))
        self.assertEqual(list(sections), [sample.env_title(c) for c in sample.ENV_CASES])
        for title, text in sections.items():
            self.assertTrue(text.startswith("## exit: 0\nobjects "), title)
        # the digest of the default case is the one of the full golden file
        # of step G3-1 (same commands, recorded on another base)
        self.assertIn(f"digest {M.digest(test_parity.make_cmds('hello-world'))}",
                      sections[sample.env_title("default")])

    def test_each_case_changes_what_make_changes(self):
        _, sections = golden()
        digest = lambda c: [l for l in sections[sample.env_title(c)].split("\n")  # noqa: E731,E741
                            if l.startswith("digest ")]
        self.assertEqual(digest("rcflags-unexported"), digest("default"))
        for case in ("cflags", "cflags-command-line", "develhelp-kept", "develhelp-replaced",
                     "ccache"):
            self.assertNotEqual(digest(case), digest("default"), case)

    def test_plan_has_makes_commands(self):
        _, sections = golden()
        for case, (app, _, _) in sample.ENV_CASES.items():
            with self.subTest(case=case):
                cmds = plan_commands(case)
                self.assertEqual("\n".join(["## exit: 0"] + record_environment.body(cmds, app)),
                                 sections[sample.env_title(case)])

    def test_flags_section_before_the_dependencies(self):
        # Makefile.include:266 reads build.mk's `flags` section before the
        # dependency resolution (:303): `DEVELHELP := 1` of VERBOSE_ASSERT=1
        # reaches cpu/cortexm_common/Makefile.dep:27 (mpu_stack_guard), as in
        # the golden case develhelp-replaced (plan.early_sections)
        app = os.path.join(P.RIOTBASE, sample.APPS["hello-world"])
        ev = P.evaluate_application(app, {"BOARD": sample.BOARD},
                                    {"VERBOSE_ASSERT": "1", "DEVELHELP": "0"})
        self.assertEqual(ev.v.get("DEVELHELP").strip(), "1")
        self.assertIn("mpu_stack_guard", ev.v.words("USEMODULE"))
        ev = P.evaluate_application(app, {"BOARD": sample.BOARD}, {"DEVELHELP": "0"})
        self.assertNotIn("mpu_stack_guard", ev.v.words("USEMODULE"))

    def test_sections_are_selected(self):
        rules = [{"section": "a"}, {"set": {"var": "A", "value": "1"}},
                 {"section": "b"}, {"set": {"var": "B", "value": "1"}}]
        from buildeval import select_sections  # pylint: disable=import-outside-toplevel
        self.assertEqual(select_sections(rules, ["b"]), [rules[3]])
        self.assertEqual(select_sections(rules, ["a", "b"]), [rules[1], rules[3]])


class CommandLineTest(unittest.TestCase):
    """V7."""

    def test_plan_reads_the_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            argv = [sys.executable, CLI, "plan", "-C", sample.APPS["hello-world"],
                    f"BOARD={sample.BOARD}", f"BINDIR={tmp}", "--no-packages",
                    "--json", os.path.join(tmp, "plan.json")]
            res = subprocess.run(argv, cwd=P.RIOTBASE, capture_output=True, text=True,
                                 env=dict(sample.environment(), CFLAGS="-DG3_ENV_CFLAGS"),
                                 check=False)
            self.assertEqual(res.returncode, 0, res.stderr)
            with open(os.path.join(tmp, "plan.json"), encoding="utf-8") as file:
                plan = json.load(file)
            commands = [o["command"] for m in plan["modules"] for o in m["objects"]]
            self.assertTrue(commands and all(" -DG3_ENV_CFLAGS " in c for c in commands))

    @unittest.skipIf(CMAKE is None or NINJA is None, "cmake and ninja are needed")
    def test_build_passes_it_through_cmake(self):
        with tempfile.TemporaryDirectory() as tmp:
            builddir = os.path.join(tmp, "cmake")
            env = dict(sample.environment(), CFLAGS="-DG3_ENV_CFLAGS")
            subprocess.run([sys.executable, CLI, "generate", "-C", sample.APPS["hello-world"],
                            f"BOARD={sample.BOARD}", "-B", builddir,
                            f"BUILD_DIR={os.path.join(tmp, 'build')}"],
                           cwd=P.RIOTBASE, env=env, check=True, capture_output=True)
            for flag, expected in (("-DG3_ENV_CFLAGS", True), ("", False)):
                run_env = dict(env, CFLAGS=flag) if flag else sample.environment()
                subprocess.run([CMAKE, "-G", "Ninja", "-DRIOT_NO_PACKAGES=ON", "-S",
                                os.path.join(builddir, "project"), "-B", builddir],
                               cwd=P.RIOTBASE, env=run_env, check=True, capture_output=True)
                with open(os.path.join(builddir, "riot-build.cmake"), encoding="utf-8") as file:
                    self.assertEqual("-DG3_ENV_CFLAGS" in file.read(), expected)


if __name__ == "__main__":
    unittest.main()
