#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""A1-A9: the algorithm of menuconfig.py, case by case.

A1 kconfig.mk's variables: GENERATED_DIR and its files below BINDIR, `?=`
   (KCONFIG, MENUCONFIG, BASE_MENUCONFIG keep a value of the environment),
   `:=`/`=` (GENCONFIG, the file names replace one), a command line variable
   wins; SHOULD_RUN_KCONFIG := 1; KCONFIG_AUTOHEADER_HEADER with its newline
   (and `/` on MINGW); CFLAGS += -imacros at Makefile.include:291; Q, QQ,
   QUIETER of Makefile.include
A2 the recipe lines are kconfig.mk's text with Make's expansion (Q, --debug
   when not quiet, --ignore-config-errors only for the word 1, the six
   MERGE_SOURCES parts with their blanks, USEMODULE_/USEPKG_ words)
A3 the recipes run by /bin/sh give Make's bytes: `-` to `_` and upper case
   in Kconfig.dep, one line per word in env.config (a value with blanks is
   split, a word RIOT_x loses RIOT_), `# no external modules` without a
   newline; lazysponge keeps an unchanged file's timestamp
A4 out.config is outdated when missing or when a prerequisite is newer:
   Kconfig.dep, env.config, the external files, genconfig.py, a Kconfig
   file of Kconfiglib's file list (M4), a missing listed file; and when
   Kconfiglib cannot parse the files
A5 Kconfiglib's file list (kconfig_files.py): the root Kconfig, the
   generated Kconfig.dep and the board's Kconfig, absolute; exit 1 for a
   Kconfig that does not parse
A6 one make: messages, mkdir only when GENERATED_DIR is missing, the FORCE
   recipes in Make's order, out.config when outdated, then Make's restart
   (all again); a failing recipe ends with 2
A7 the run: parent make, menuconfig, the sub-make (evaluated with the
   parent's exported environment and command line), autoconf.h when
   missing or older than out.config; -n prints menuconfig and the header
   and runs neither; a failing menuconfig ends with 2 before the sub-make
A8 command line: -C and BOARD are needed; exit 3 for OutOfScope, 2 for
   ResolveError, with `error:` and no `make: ***`
A9 R3, shared modules: the evaluation is term.py's (with the kconfig.mk
   hook of the resolver pipeline), the warning flash.py's, the export rule
   term.py's; no evaluator or export rule of its own
"""

import ast
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import sample as S  # noqa: E402

sys.path.insert(0, S.TOOL)
import menuconfig as M  # noqa: E402
import term as TM  # noqa: E402

LAZYSPONGE = os.path.join(S.TOOLS, "lazysponge", "lazysponge.py")


def variables(**values):
    """Variables as after Makefile.include:290 (RIOTBASE, RIOTTOOLS, BINDIR,
    APPDIR, OS, QUIET, LAZYSPONGE) plus `values` (name: (value, origin))."""
    v = TM.TermVariables(TM.PROVIDERS)
    base = {"RIOTBASE": "/r", "RIOTTOOLS": "/r/dist/tools", "BINDIR": "/b/nrf52840dk",
            "APPDIR": "/r/app", "OS": "Linux", "QUIET": "1", "LAZYSPONGE": LAZYSPONGE,
            "LAZYSPONGE_FLAGS": ""}
    for name, value in base.items():
        v.set(name, value, "simple")
    for name, (value, origin) in values.items():
        if origin == "command line":
            v.command_line(name, value)
        else:
            v.set(name, value, "recursive", origin=origin)
    return v


def kmk(v):
    """kconfig_mk with an evaluator on the variables (the data of
    makefiles/kconfig.build.yaml and makefiles/tools/kconfiglib.build.yaml)."""
    M.kconfig_mk(TM.TermEvaluator(v, "/r/app"))


class KconfigMkTest(unittest.TestCase):
    """A1."""

    def test_defaults(self):
        v = variables()
        kmk(v)
        self.assertEqual(v.get("GENERATED_DIR"), "/b/nrf52840dk/generated")
        for name, file in (("KCONFIG_SYNC_DIR", "deps"),
                           ("KCONFIG_GENERATED_AUTOCONF_HEADER_C", "autoconf.h"),
                           ("KCONFIG_GENERATED_DEPENDENCIES", "Kconfig.dep"),
                           ("KCONFIG_EXTERNAL_MODULE_CONFIGS", "Kconfig.external_modules"),
                           ("KCONFIG_EXTERNAL_PKG_CONFIGS", "Kconfig.external_pkgs"),
                           ("KCONFIG_GENERATED_ENV_CONFIG", "env.config"),
                           ("KCONFIG_OUT_CONFIG", "out.config"),
                           ("KCONFIG_OUT_DEP", "out.config.d")):
            self.assertEqual(v.get(name), f"/b/nrf52840dk/generated/{file}")
        self.assertEqual(v.get("KCONFIG"), "/r/Kconfig")
        self.assertEqual(v.get("MENUCONFIG"), "/r/dist/tools/kconfiglib/riot_menuconfig.py")
        self.assertEqual(v.get("BASE_MENUCONFIG"), "/r/dist/tools/kconfiglib/menuconfig.py")
        self.assertEqual(v.get("GENCONFIG"), "/r/dist/tools/kconfiglib/genconfig.py")
        self.assertEqual(v.get("KCONFIG_APP_CONFIG"), "/r/app/app.config")
        self.assertEqual(v.get("KCONFIG_USER_CONFIG"), "/r/app/user.config")
        self.assertEqual(v.get("SHOULD_RUN_KCONFIG"), "1")
        self.assertEqual(v.get("KCONFIG_AUTOHEADER_HEADER"), "/* RIOT Configuration File */\n")
        self.assertEqual((v.get("Q"), v.get("QQ"), v.get("QUIETER")), ("@", "", "0"))

    def test_flavours(self):
        env = "environment"
        v = variables(MENUCONFIG=("/e/menu", env), KCONFIG=("/e/Kconfig", env),
                      BASE_MENUCONFIG=("/e/base", env), GENCONFIG=("/e/gen", env),
                      GENERATED_DIR=("/e/gen-dir", env), SHOULD_RUN_KCONFIG=("", env))
        kmk(v)
        self.assertEqual((v.get("MENUCONFIG"), v.get("KCONFIG"), v.get("BASE_MENUCONFIG")),
                         ("/e/menu", "/e/Kconfig", "/e/base"))           # ?=
        self.assertEqual(v.get("GENCONFIG"), "/r/dist/tools/kconfiglib/genconfig.py")   # :=
        self.assertEqual(v.get("GENERATED_DIR"), "/b/nrf52840dk/generated")            # =
        self.assertEqual(v.get("SHOULD_RUN_KCONFIG"), "1")                             # :=

    def test_command_line_wins(self):
        cl = "command line"
        v = variables(GENCONFIG=("/c/gen", cl), GENERATED_DIR=("/c/dir", cl),
                      KCONFIG_OUT_CONFIG=("/c/out", cl))
        kmk(v)
        self.assertEqual(v.get("GENCONFIG"), "/c/gen")
        self.assertEqual(v.get("KCONFIG_SYNC_DIR"), "/c/dir/deps")
        self.assertEqual(v.get("KCONFIG_OUT_DEP"), "/c/out.d")

    def test_mingw_header(self):
        for os_name, prefix in (("MINGW64_NT-10.0", "/"), ("CYGWIN_NT", "/"), ("MSYS_NT", "/"),
                                ("Linux", ""), ("Darwin", "")):
            v = variables()
            v.set("OS", os_name, "simple")
            kmk(v)
            with self.subTest(os=os_name):
                self.assertEqual(v.get("KCONFIG_AUTOHEADER_HEADER"),
                                 prefix + "/* RIOT Configuration File */\n")

    def test_quiet(self):
        for quiet, quieter, expected in (("1", None, ("@", "")), ("0", None, ("", "")),
                                         ("1", "1", ("@", "@")), ("", "0", ("", ""))):
            values = {"QUIETER": (quieter, "command line")} if quieter else {}
            v = variables(**values)
            v.set("QUIET", quiet, "simple")
            kmk(v)
            with self.subTest(quiet=quiet, quieter=quieter):
                self.assertEqual((v.get("Q"), v.get("QQ")), expected)

    def test_imacros_appended(self):
        v = variables(CFLAGS=("-DDEVELHELP -Werror", "file"))
        kmk(v)
        v.add("CFLAGS", "-DCPU_FAM_NRF52")
        self.assertEqual(v.get("CFLAGS"), "-DDEVELHELP -Werror -imacros "
                         "'/b/nrf52840dk/generated/autoconf.h' -DCPU_FAM_NRF52")

    def test_exports(self):
        v = variables()
        kmk(v)
        self.assertEqual(sorted(M.kconfig_environment(v)), sorted(M.EXPORTS))
        # the exports of the data are collected in BUILD_EXPORTED
        for name in ("KCONFIG_SYNC_DIR", "KCONFIG_GENERATED_AUTOCONF_HEADER_C",
                     "KCONFIG_AUTOHEADER_HEADER",
                     "KCONFIG_GENERATED_DEPENDENCIES", "KCONFIG_EXTERNAL_MODULE_CONFIGS",
                     "KCONFIG_EXTERNAL_PKG_CONFIGS"):
            self.assertIn(name, v.words("BUILD_EXPORTED"))


class DataSourceTest(unittest.TestCase):
    """A1 (decision A1 of 2026-11-29): the fixed values come from the data
    (makefiles/kconfig.build.yaml, makefiles/tools/kconfiglib.build.yaml),
    which Make reads through the generated adapters; menuconfig.py holds
    none of them."""

    def test_values_follow_the_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, path in (("KCONFIG_DATA", M.KCONFIG_DATA),
                               ("KCONFIGLIB_DATA", M.KCONFIGLIB_DATA)):
                with open(path, encoding="utf-8") as file:
                    text = file.read()
                copy = os.path.join(tmp, os.path.basename(path))
                with open(copy, "w", encoding="utf-8") as file:
                    file.write(text.replace("/generated'", "/generated-x'")
                               .replace("/genconfig.py'", "/genconfig-x.py'"))
                with self.subTest(data=name), mock.patch.object(M, name, copy):
                    v = variables()
                    kmk(v)
                    changed = (v.get("GENERATED_DIR") == "/b/nrf52840dk/generated-x"
                               if name == "KCONFIG_DATA"
                               else v.get("GENCONFIG") == "/r/dist/tools/kconfiglib/genconfig-x.py")
                    self.assertTrue(changed)

    def test_no_value_in_the_code(self):
        with open(os.path.join(S.TOOL, "menuconfig.py"), encoding="utf-8") as file:
            tree = ast.parse(file.read())
        strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)
                   and isinstance(n.value, str)]
        for value in ("${BINDIR}/generated", "/generated", "riot_menuconfig.py",
                      "${GENERATED_DIR}/out.config", "${RIOTBASE}/Kconfig", "genconfig.py",
                      "-imacros", "RIOT Configuration File", "MINGW"):
            with self.subTest(value=value):
                self.assertFalse([s for s in strings if value in s and "\n" not in s])

    def test_data_files_are_registered_build_data(self):
        sys.path.insert(0, os.path.join(S.TOOLS, "config_data"))
        import config_data  # pylint: disable=import-outside-toplevel
        entries = config_data.build_entries()
        self.assertEqual(entries["makefiles/kconfig.build.yaml"],
                         {"make": "makefiles/kconfig.mk", "adapter": "part"})
        self.assertEqual(entries["makefiles/tools/kconfiglib.build.yaml"],
                         {"make": "makefiles/tools/kconfiglib.inc.mk", "adapter": "part"})


class RecipeTextTest(unittest.TestCase):
    """A2."""

    def lines(self, quiet="1", **values):
        v = variables(**values)
        v.set("QUIET", quiet, "simple")
        kmk(v)
        v.set("USEMODULE", "core board-x", "simple")
        v.set("USEPKG", "cmsis", "simple")
        return M.recipes(v)

    def test_quiet(self):
        lines = self.lines()
        for name in ("dir", "Kconfig.dep", "env.config", "Kconfig.external_modules",
                     "Kconfig.external_pkgs", "out.config", "autoconf.h", "menuconfig"):
            with self.subTest(recipe=name):
                self.assertTrue(lines[name].startswith("@"))
        self.assertNotIn("--debug", lines["out.config"] + lines["autoconf.h"])
        self.assertEqual(lines["dir"], "@mkdir -p /b/nrf52840dk/generated")
        self.assertEqual(lines["menuconfig"],
                         "@KCONFIG_CONFIG=/b/nrf52840dk/generated/out.config "
                         "/r/dist/tools/kconfiglib/riot_menuconfig.py /r/Kconfig")

    def test_verbose(self):
        lines = self.lines("0")
        self.assertTrue(lines["out.config"].startswith(" /r/dist/tools/kconfiglib/genconfig.py \\\n"))
        self.assertIn("--kconfig-filename /r/Kconfig --debug \\\n   \\\n", lines["out.config"])
        self.assertIn("--kconfig-filename /r/Kconfig --debug  \\\n    \\\n", lines["autoconf.h"])

    def test_dependencies_words(self):
        self.assertTrue(self.lines()["Kconfig.dep"].startswith(
            '@printf "%s " USEMODULE_core USEMODULE_board-x USEPKG_cmsis \\\n'))

    def test_merge_sources_blanks(self):
        text = self.lines()["out.config"]
        self.assertIn("  --config-sources      /b/nrf52840dk/generated/env.config && \\\n", text)
        self.assertIn("  --file-list /b/nrf52840dk/generated/out.config.d \\\n", text)
        self.assertTrue(text.endswith("  touch /b/nrf52840dk/generated/out.config"))

    def test_ignore_errors_only_for_the_word_1(self):
        for value, expected in (("1", True), ("0", False), ("11", False), ("1 x", True),
                                ("", False)):
            lines = self.lines(KCONFIG_IGNORE_CONFIG_ERRORS=(value, "command line"))
            with self.subTest(value=value):
                self.assertEqual("--ignore-config-errors" in lines["out.config"], expected)
                self.assertEqual("--ignore-config-errors" in lines["autoconf.h"], expected)

    def test_external_recipe_text(self):
        text = self.lines()["Kconfig.external_modules"]
        self.assertEqual(text.split("\n")[:3], ["@\\", 'if [ -n "" ] ; then  \\',
                                                '\tprintf "%s\\n"  \\'])
        self.assertIn('\tprintf "# no external modules" \\\n', text)


class RecipeBytesTest(unittest.TestCase):
    """A3: the recipes run as Make runs them."""

    def run_recipe(self, v, name, cwd):
        res = subprocess.run(["/bin/sh", "-c", M.recipes(v)[name].lstrip("@")], cwd=cwd,
                             capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stderr)

    def setup(self, tmp, **values):
        v = variables(**values)
        v.set("BINDIR", tmp, "simple")
        kmk(v)
        os.makedirs(v.get("GENERATED_DIR"))
        return v

    def read(self, path):
        with open(path, "rb") as file:
            return file.read()

    def test_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            v = self.setup(tmp)
            v.set("USEMODULE", "core_init board-x", "simple")
            v.set("USEPKG", "mpaland-printf", "simple")
            self.run_recipe(v, "Kconfig.dep", tmp)
            self.assertEqual(self.read(v.get("KCONFIG_GENERATED_DEPENDENCIES")),
                             b"config USEMODULE_CORE_INIT\n\tbool\n\tdefault y\n"
                             b"config USEMODULE_BOARD_X\n\tbool\n\tdefault y\n"
                             b"config USEPKG_MPALAND_PRINTF\n\tbool\n\tdefault y\n")

    def test_env_config(self):
        cases = ({}, {"RIOT_CONFIG_A": ("y", "environment")},
                 {"RIOT_CONFIG_S": ("a b RIOT_c", "command line")})
        expected = (b"\n", b"CONFIG_A=y\n", b"CONFIG_S=a\nb\nc\n")
        for values, content in zip(cases, expected):
            with tempfile.TemporaryDirectory() as tmp, self.subTest(values=values):
                v = self.setup(tmp, **values)
                self.run_recipe(v, "env.config", tmp)
                self.assertEqual(self.read(v.get("KCONFIG_GENERATED_ENV_CONFIG")), content)

    def test_external(self):
        with tempfile.TemporaryDirectory() as tmp:
            v = self.setup(tmp)
            self.run_recipe(v, "Kconfig.external_modules", tmp)
            self.run_recipe(v, "Kconfig.external_pkgs", tmp)
            self.assertEqual(self.read(v.get("KCONFIG_EXTERNAL_MODULE_CONFIGS")),
                             b"# no external modules")
            self.assertEqual(self.read(v.get("KCONFIG_EXTERNAL_PKG_CONFIGS")),
                             b"# no external packages")

    def test_lazysponge_keeps_timestamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            v = self.setup(tmp)
            v.set("USEMODULE", "core", "simple")
            self.run_recipe(v, "Kconfig.dep", tmp)
            path = v.get("KCONFIG_GENERATED_DEPENDENCIES")
            os.utime(path, ns=(1, 1))
            self.run_recipe(v, "Kconfig.dep", tmp)
            self.assertEqual(os.stat(path).st_mtime_ns, 1)
            v.set("USEMODULE", "core board", "simple")
            self.run_recipe(v, "Kconfig.dep", tmp)
            self.assertNotEqual(os.stat(path).st_mtime_ns, 1)


class OutdatedTest(unittest.TestCase):
    """A4."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()   # pylint: disable=consider-using-with
        v = variables()
        v.set("BINDIR", self.tmp.name, "simple")
        v.command_line("GENCONFIG", os.path.join(self.tmp.name, "genconfig.py"))
        kmk(v)
        os.makedirs(v.get("GENERATED_DIR"))
        self.kconfig = os.path.join(self.tmp.name, "Kconfig")
        self.v = v
        for path in self.prereqs() + [self.kconfig]:
            self.touch(path, 100)
        self.touch(v.get("KCONFIG_OUT_CONFIG"), 200)

    def tearDown(self):
        self.tmp.cleanup()

    def prereqs(self):
        v = self.v
        return [v.get(M.FORCED_PATHS[n]) for n in M.FORCED] + [v.get("GENCONFIG")]

    @staticmethod
    def touch(path, stamp):
        with open(path, "a", encoding="utf-8"):
            pass
        os.utime(path, ns=(stamp, stamp))

    def outdated(self, files=None):
        cache = {"files": [self.kconfig] if files is None else files}
        return M.out_config_outdated({"v": self.v}, {}, cache)

    def test_up_to_date(self):
        self.assertFalse(self.outdated())

    def test_missing_target(self):
        os.remove(self.v.get("KCONFIG_OUT_CONFIG"))
        self.assertTrue(self.outdated())

    def test_each_newer_prerequisite(self):
        for path in self.prereqs() + [self.kconfig]:
            with self.subTest(prerequisite=os.path.basename(path)):
                self.touch(path, 300)
                self.assertTrue(self.outdated())
                self.touch(path, 100)
        self.touch(self.kconfig, 200)              # the same time is not newer
        self.assertFalse(self.outdated())

    def test_listed_file_missing_or_unparsable(self):
        self.assertTrue(self.outdated([os.path.join(self.tmp.name, "gone")]))
        self.assertTrue(M.out_config_outdated({"v": self.v}, {}, {"files": None}))


@unittest.skipUnless(S.kconfiglib_present(), S.SKIP_REASON)
class KconfigFilesTest(unittest.TestCase):
    """A5."""

    def test_hello_world(self):
        with tempfile.TemporaryDirectory() as tmp:
            environ = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp,
                       "LC_ALL": "C"}
            with mock.patch.dict(os.environ, environ, clear=True):
                level = M.plan(os.path.join(S.RIOTBASE, S.APPS["hello-world"]),
                               {"BOARD": S.BOARD, "BINDIRBASE": os.path.join(tmp, "bin")},
                               environ)
                dep = level["v"].get("KCONFIG_GENERATED_DEPENDENCIES")
                missing = M.kconfig_files(level, environ)
                os.makedirs(os.path.dirname(dep))
                with open(dep, "w", encoding="utf-8"):
                    pass                     # as after the FORCE recipe of Kconfig.dep
                files = M.kconfig_files(level, environ)
        self.assertEqual(files[0], os.path.join(S.RIOTBASE, "Kconfig"))
        self.assertTrue(dep in files and dep not in missing)      # osource: when present
        self.assertTrue(os.path.join(S.RIOTBASE, "boards", S.BOARD, "Kconfig") in files)
        self.assertTrue(all(os.path.isabs(f) for f in files))

    def test_parse_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "Kconfig")
            with open(bad, "w", encoding="utf-8") as file:
                file.write("config X\n\tbool\n\tdefault y if (\n")
            res = subprocess.run([sys.executable, M.KCONFIG_FILES, S.KCONFIGLIB, bad],
                                 capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 1)


class FakeRunner:
    """Records the recipe lines; `fail` names a recipe that fails."""

    def __init__(self, fail=None):
        self.environ, self.dry_run, self.calls, self.fail = {}, False, [], fail

    def line(self, level, text, execute=True):
        name = next(n for n, t in level["recipes"].items() if t == text)
        self.calls.append((level["name"], name, execute))
        return 1 if name == self.fail else 0


def level(name, tmp):
    v = variables()
    v.set("BINDIR", tmp, "simple")
    kmk(v)
    recipes = {k: f"{name}:{k}" for k in ("dir", *M.FORCED, "out.config", "autoconf.h",
                                          "menuconfig")}
    return {"name": name, "v": v, "recipes": recipes, "messages": [f"warning: {name}"],
            "curdir": tmp}


class MakePassTest(unittest.TestCase):
    """A6."""

    def test_restart_after_remaking_out_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            lvl, runner, report = level("p", tmp), FakeRunner(), []
            outdated = iter([True, False])
            with mock.patch.object(M, "out_config_outdated", lambda *a: next(outdated)):
                status = M.make_pass(runner, lvl, report.append, {})
        self.assertEqual(status, 0)
        names = [c[1] for c in runner.calls]
        self.assertEqual(names, ["dir", *M.FORCED, "out.config", "dir", *M.FORCED])
        self.assertEqual(report, ["warning: p", "warning: p"])

    def test_no_mkdir_when_present_and_no_remake(self):
        with tempfile.TemporaryDirectory() as tmp:
            lvl, runner = level("p", tmp), FakeRunner()
            os.makedirs(lvl["v"].get("GENERATED_DIR"))
            with mock.patch.object(M, "out_config_outdated", lambda *a: False):
                self.assertEqual(M.make_pass(runner, lvl, lambda m: None, {}), 0)
        self.assertEqual([c[1] for c in runner.calls], list(M.FORCED))

    def test_failure(self):
        for fail in ("dir", "Kconfig.dep", "env.config", "out.config"):
            with tempfile.TemporaryDirectory() as tmp, self.subTest(fail=fail):
                runner = FakeRunner(fail)
                with mock.patch.object(M, "out_config_outdated", lambda *a: True):
                    self.assertEqual(M.make_pass(runner, level("p", tmp), lambda m: None, {}), 2)
                self.assertEqual(runner.calls[-1][1], fail)


class RunTest(unittest.TestCase):
    """A7."""

    def run_tool(self, dry_run=False, fail=None, header_state="missing"):
        with tempfile.TemporaryDirectory() as tmp:
            parent, sub = level("parent", tmp), level("sub", tmp)
            gen = parent["v"].get("GENERATED_DIR")
            os.makedirs(gen)
            out, header = os.path.join(gen, "out.config"), os.path.join(gen, "autoconf.h")
            OutdatedTest.touch(out, 200)
            if header_state != "missing":
                OutdatedTest.touch(header, 100 if header_state == "older" else 300)
            menu = parent["v"].get("MENUCONFIG")
            runner = FakeRunner(fail)
            seen = {}

            def sub_make(p, environ):
                seen["parent"] = p
                return sub
            with mock.patch.object(M, "plan", lambda *a: parent), \
                    mock.patch.object(M, "sub_make", sub_make), \
                    mock.patch.object(M, "Runner", lambda *a: runner), \
                    mock.patch.object(M, "out_config_outdated", lambda *a: False), \
                    mock.patch.object(M.os.path, "exists",
                                      lambda p, real=os.path.exists: p == menu or real(p)):
                status = M.run("app", {}, {}, dry_run, report=lambda m: None)
        return status, runner.calls, seen

    def test_order(self):
        status, calls, seen = self.run_tool()
        self.assertEqual(status, 0)
        self.assertEqual([(c[0], c[1]) for c in calls],
                         [("parent", n) for n in M.FORCED] + [("parent", "menuconfig")]
                         + [("sub", n) for n in M.FORCED] + [("sub", "autoconf.h")])
        self.assertTrue(all(c[2] for c in calls))
        self.assertEqual(seen["parent"]["name"], "parent")

    def test_header_only_when_older_or_missing(self):
        for state, expected in (("missing", True), ("older", True), ("newer", False)):
            with self.subTest(header=state):
                _status, calls, _seen = self.run_tool(header_state=state)
                self.assertEqual(calls[-1][1] == "autoconf.h", expected)

    def test_dry_run(self):
        _status, calls, _seen = self.run_tool(dry_run=True)
        executed = {c[1]: c[2] for c in calls}
        self.assertFalse(executed["menuconfig"])
        self.assertFalse(executed["autoconf.h"])
        self.assertTrue(all(executed[n] for n in M.FORCED))

    def test_menuconfig_fails(self):
        status, calls, seen = self.run_tool(fail="menuconfig")
        self.assertEqual(status, 2)
        self.assertEqual(calls[-1][1], "menuconfig")
        self.assertEqual(seen, {})                                   # no sub-make

    def test_header_fails(self):
        status, calls, _seen = self.run_tool(fail="autoconf.h")
        self.assertEqual((status, calls[-1][1]), (2, "autoconf.h"))


class CommandLineTest(unittest.TestCase):
    """A8."""

    def main(self, argv, side_effect=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), \
                mock.patch.object(M, "run", side_effect=side_effect):
            try:
                status = M.main(argv)
            except SystemExit as exc:
                status = exc.code
        return status, out.getvalue(), err.getvalue()

    def test_usage(self):
        for argv in ([], ["-C", "a"], ["BOARD=b"], ["-C", "a", "BOARD=b", "x"]):
            with self.subTest(argv=argv):
                self.assertEqual(self.main(argv)[0], 2)

    def test_exit_status(self):
        for error, status in ((M.OutOfScope("outside"), 3), (M.ResolveError("wrong"), 2)):
            got, _out, err = self.main(["-C", "a", "BOARD=b"], error)
            with self.subTest(error=type(error).__name__):
                self.assertEqual(got, status)
                self.assertTrue(err.startswith("error: "))
                self.assertNotIn("make: ***", err)


class SharedModulesTest(unittest.TestCase):
    """A9."""

    def test_uses_term_and_flash(self):
        with open(os.path.join(S.TOOL, "menuconfig.py"), encoding="utf-8") as file:
            tree = ast.parse(file.read())
        calls = {f"{n.func.value.id}.{n.func.attr}" for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and isinstance(n.func.value, ast.Name)}
        for name in ("TM.evaluate", "TM.terminal_environment", "TM.run_line", "TM.die_by",
                     "FL.supported_warning", "FL.shown", "E.child_environment", "E.withheld",
                     "P.command_line"):
            self.assertIn(name, calls)
        classes = [n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
        self.assertEqual(classes, ["Runner"])

    def test_pipeline_calls_the_hook_before_the_features_check(self):
        with open(os.path.join(S.TOOLS, "resolver", "pipeline.py"), encoding="utf-8") as file:
            text = file.read()
        application = text[text.index("def application("):text.index("def expected_errors(")]
        hook = application.index('ev.hooks["makefiles/kconfig.mk"]()')
        self.assertLess(application.index("defaultmodules_regular.inc.yaml"), hook)
        self.assertLess(hook, application.index("features_check(v)"))


if __name__ == "__main__":
    unittest.main()
