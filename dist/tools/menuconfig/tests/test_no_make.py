#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""N1-N5: menuconfig without Make depends on Make in no way (the detectors
of step G2B-1, dist/tools/term/tests/test_no_make.py).

N1 audit-hook trace of menuconfig.py and of every Python program it starts
   (Kconfiglib's file list, lazysponge.py, genconfig.py, the menu) for every
   application, with -n and with a run (a recorder as MENUCONFIG, no
   terminal needed): no Make file is opened (out.config.d is written by
   genconfig.py, never read), no make process is started
N2 `just menuconfig` -> menuconfig.py -> the Kconfig programs, with a stub
   `make`/`gmake` first on PATH that is never called
N3 static check: no module of dist/tools/menuconfig names make as a
   program; only menuconfig.py starts processes (the recipe lines through
   term.py's run_line, Kconfiglib's file list)
N4 the just recipe has no make call
N5 the recipe detector finds `make`, `gmake`, `$(MAKE)`, `@make` and
   `"make"`, and not `just menuconfig`, `cmake`, `makefile` or `make_x`
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import sample as S  # noqa: E402


def term_test_module(name: str):
    """A test module of term (its detectors), loaded under another name."""
    path = os.path.join(S.TOOLS, "term", "tests", f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"term_tests_{name}", path)
    module = importlib.util.module_from_spec(spec)
    saved = list(sys.path)
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = saved
    return module


TN = term_test_module("test_no_make")
JUST = shutil.which("just")
# term's tracer, which also logs every opening of out.config.d with its mode:
# genconfig.py writes it for Make, nothing may read it (Make syntax, M4)
TRACER = TN.TRACER + """
def hook_dep(event, args):
    if event == "open" and args and isinstance(args[0], (str, bytes)) \\
            and os.fsdecode(args[0]).endswith("out.config.d"):
        with open(LOG, "a") as f:
            f.write(json.dumps(["open-dep", os.fsdecode(args[0]), str(args[1])]) + "\\n")
sys.addaudithook(hook_dep)
"""


def dep_reads(events) -> list:
    """The openings of out.config.d for reading."""
    return [e[1] for e in events if e[0] == "open-dep" and not set(e[2]) & set("wax+")]


STUB_MENU = "#!/bin/sh\necho \"menu $*\" >> \"$G2A_MENU_LOG\"\n"


class Traced:
    """sitecustomize.py (term's tracer), a stub make/gmake that fails and
    records, a stub menu program."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="g2a-menuconfig-nomake-")   # pylint: disable=consider-using-with
        root = self.tmp.name
        self.site, self.bin = os.path.join(root, "site"), os.path.join(root, "bin")
        os.makedirs(self.site)
        os.makedirs(self.bin)
        with open(os.path.join(self.site, "sitecustomize.py"), "w", encoding="utf-8") as file:
            file.write(TRACER)
        self.trace = os.path.join(root, "trace.log")
        self.make_log = os.path.join(root, "make.log")
        self.menu_log = os.path.join(root, "menu.log")
        for name in ("make", "gmake"):
            with open(os.path.join(self.bin, name), "w", encoding="utf-8") as file:
                file.write(TN.RECORD.format(log=self.make_log, status=2))
            os.chmod(os.path.join(self.bin, name), 0o755)
        self.menu = os.path.join(self.bin, "menu-stub")
        with open(self.menu, "w", encoding="utf-8") as file:
            file.write(STUB_MENU)
        os.chmod(self.menu, 0o755)
        self.run_ = S.Run(S.RIOTBASE, S.APPS["hello-world"], os.path.join(root, "c"))
        self.bindirbase = self.run_.bindirbase
        env = self.run_.env(S.step("x", ()))
        self.env = dict(env, PATH=self.bin + os.pathsep + env["PATH"], PYTHONPATH=self.site,
                        G2B_TRACE_LOG=self.trace, G2A_MENU_LOG=self.menu_log)

    def run(self, argv):
        return subprocess.run(argv, env=self.env, capture_output=True, text=True,
                              cwd=S.RIOTBASE, stdin=subprocess.DEVNULL, check=False)

    def events(self):
        if not os.path.exists(self.trace):
            return []
        with open(self.trace, encoding="utf-8") as file:
            return [json.loads(line) for line in file if line.strip()]

    def cleanup(self):
        self.tmp.cleanup()


@unittest.skipUnless(S.kconfiglib_present(), S.SKIP_REASON)
class TraceTest(unittest.TestCase):
    """N1."""

    def test_opens_no_make_file_and_starts_no_make(self):
        for app_dir in S.APPS.values():
            for options in (["-n"], []):
                t = Traced()
                try:
                    res = t.run([sys.executable, S.CLI, *options, "-C", app_dir,
                                 f"BOARD={S.BOARD}", f"BINDIRBASE={t.bindirbase}",
                                 f"MENUCONFIG={t.menu}"])
                    events = t.events()
                    programs = {os.path.basename(e[1][-1] if e[1][0].endswith("sh") else e[1][0])
                                for e in events if e[0] == "run"}
                    with self.subTest(app=app_dir, options=options):
                        self.assertEqual(res.returncode, 0, res.stderr[-2000:])
                        self.assertTrue(any(e[0] == "run" for e in events))   # tracer works
                        self.assertIn("kconfig_files.py", " ".join(
                            " ".join(e[1]) for e in events if e[0] == "run"))
                        self.assertTrue(programs)
                        self.assertEqual(os.path.exists(t.menu_log), not options)
                        self.assertEqual(TN.make_events(events), ([], []))
                        self.assertEqual(TN.Traced.lines(t.make_log), [])
                        # out.config.d: written by genconfig.py, never read
                        self.assertTrue(any(e[0] == "open-dep" for e in events))
                        self.assertEqual(dep_reads(events), [])
                finally:
                    t.cleanup()

    def test_dep_detector(self):
        events = [["open-dep", "/b/out.config.d", "w"], ["open-dep", "/b/out.config.d", "r"],
                  ["open-dep", "/b/out.config.d", "None"]]
        self.assertEqual(dep_reads(events), ["/b/out.config.d", "/b/out.config.d"])
        self.assertEqual(dep_reads(events[:1]), [])


@unittest.skipIf(JUST is None, "just is not installed")
@unittest.skipUnless(S.kconfiglib_present(), S.SKIP_REASON)
class ChainTest(unittest.TestCase):
    """N2."""

    def test_just_menuconfig_without_make(self):
        t = Traced()
        try:
            res = t.run([JUST, "menuconfig", S.APPS["hello-world"], S.BOARD,
                         f"BINDIRBASE={t.bindirbase}", f"MENUCONFIG={t.menu}"])
            self.assertEqual(res.returncode, 0, res.stderr[-2000:])
            self.assertTrue(os.path.exists(t.menu_log))
            self.assertTrue(os.path.isfile(os.path.join(t.bindirbase, S.BOARD, "generated",
                                                        "autoconf.h")))
            self.assertEqual(TN.make_events(t.events()), ([], []))
            self.assertEqual(TN.Traced.lines(t.make_log), [])
        finally:
            t.cleanup()


class StaticTest(unittest.TestCase):
    """N3."""

    MAY_START_PROCESSES = {"menuconfig.py"}

    def test_no_make_and_processes_only_in_menuconfig_py(self):
        for name in sorted(f for f in os.listdir(S.TOOL) if f.endswith(".py")):
            with open(os.path.join(S.TOOL, name), encoding="utf-8") as file:
                process, makes = TN.StaticTest.problems(file.read())
            with self.subTest(module=name):
                self.assertEqual(makes, [])
                if name not in self.MAY_START_PROCESSES:
                    self.assertEqual(process, [])

    def test_detector(self):
        process, makes = TN.StaticTest.problems("import subprocess\nsubprocess.run(['make'])\n")
        self.assertEqual((process, makes), (["subprocess"], ["make"]))
        self.assertEqual(TN.StaticTest.problems("x = 'cmake'\n"), ([], []))


@unittest.skipIf(JUST is None, "just is not installed")
class RecipeTest(unittest.TestCase):
    """N4."""

    def test_recipe_has_no_make_call(self):
        res = subprocess.run([JUST, "--justfile", os.path.join(S.RIOTBASE, "justfile"),
                              "--dump", "--dump-format", "json"], capture_output=True,
                             text=True, check=True)
        body = json.dumps(json.loads(res.stdout)["recipes"]["menuconfig"]["body"])
        self.assertIn("dist/tools/menuconfig/menuconfig.py", body)
        self.assertEqual(TN.MAKE_CALL.findall(body), [])


class DetectorTest(unittest.TestCase):
    """N5."""

    def test_positive(self):
        for text in ("make menuconfig", "@make menuconfig", "x; make -C a menuconfig",
                     "$(MAKE) autoconf.h", "${MAKE} x", "gmake menuconfig", '"make" menuconfig',
                     "(make menuconfig)", "a && make"):
            with self.subTest(text=text):
                self.assertTrue(TN.MAKE_CALL.findall(text))

    def test_negative(self):
        for text in ("just menuconfig", "cmake --build x", "makefile", "make_x menuconfig",
                     "./dist/tools/menuconfig/menuconfig.py -C a", "remake"):
            with self.subTest(text=text):
                self.assertEqual(TN.MAKE_CALL.findall(text), [])


if __name__ == "__main__":
    unittest.main()
