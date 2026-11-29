#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""N1-N5: the reset without Make depends on Make in no way (the detectors
of step G2B-1, dist/tools/term/tests/test_no_make.py).

N1 audit-hook trace of reset.py for every application (dry run, environment,
   a run with each programmer and the wrapper): no Make file is opened, no
   make process is started
N2 `just reset` -> reset.py -> the scripts, with a stub `make`/`gmake` first
   on PATH that is never called
N3 static check: no module of dist/tools/reset starts a process itself
   (term.py's run does) or names make as a program
N4 the just recipe has no make call
N5 the recipe detector finds `make`, `gmake`, `$(MAKE)`, `@make` and
   `"make"`, and not `just reset`, `cmake`, `makefile` or `make_x`
"""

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
import reset_sample as S  # noqa: E402

TN = S.term_test_module("test_no_make")
JUST = shutil.which("just")


class Traced:
    """sitecustomize.py (term's tracer), a stub make/gmake that fails and
    records, the stub tools of this step."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="g2a-reset-nomake-")   # pylint: disable=consider-using-with
        root = self.tmp.name
        self.site, self.bin = os.path.join(root, "site"), os.path.join(root, "bin")
        os.makedirs(self.site)
        os.makedirs(self.bin)
        with open(os.path.join(self.site, "sitecustomize.py"), "w", encoding="utf-8") as file:
            file.write(TN.TRACER)
        self.trace = os.path.join(root, "trace.log")
        self.make_log = os.path.join(root, "make.log")
        for name in ("make", "gmake"):
            S.TS.write_executable(os.path.join(self.bin, name),
                                  TN.RECORD.format(log=self.make_log, status=2))
        self.run_ = S.Run(S.RIOTBASE, S.APPS["hello-world"], S.case(), os.path.join(root, "c"))
        self.bindirbase = self.run_.bindirbase
        self.env = dict(self.run_.env(), PATH=self.bin + os.pathsep + self.run_.path,
                        PYTHONPATH=self.site, G2B_TRACE_LOG=self.trace, G2B_TTY="found")

    def run(self, argv):
        return subprocess.run(argv, env=self.env, capture_output=True, text=True,
                              cwd=S.RIOTBASE, stdin=subprocess.DEVNULL, check=False)

    def events(self):
        if not os.path.exists(self.trace):
            return []
        with open(self.trace, encoding="utf-8") as file:
            return [json.loads(line) for line in file if line.strip()]

    def stubs(self):
        return self.run_.lines(self.run_.stub_log)

    def cleanup(self):
        self.tmp.cleanup()


class TraceTest(unittest.TestCase):
    """N1."""

    RUNS = ((["-n"], ["PROGRAMMER=jlink"]),
            (["--print-env"], ["MOST_RECENT_PORT=1", "PROGRAMMER=jlink"]),
            ([], ["PROGRAMMER=openocd"]),
            ([], ["PROGRAMMER=jlink"]),
            ([], ["PROGRAMMER=bmp"]),
            ([], ["PROGRAMMER=openocd", "USE_PROGRAMMER_WRAPPER_SCRIPT=1"]))

    def test_reset_opens_no_make_file_and_starts_no_make(self):
        for app_dir in S.APPS.values():
            for options, variables in self.RUNS:
                t = Traced()
                try:
                    res = t.run([sys.executable, S.CLI, *options, "-C", app_dir,
                                 f"BOARD={S.BOARD}", f"BINDIRBASE={t.bindirbase}", *variables])
                    events = t.events()
                    with self.subTest(app=app_dir, options=options, variables=variables):
                        self.assertEqual(res.returncode, 0, res.stderr[-2000:])
                        self.assertTrue(any(e[0] == "run" for e in events))   # tracer works
                        if not options:                                        # stubs ran
                            self.assertTrue(t.stubs())
                        self.assertEqual(TN.make_events(events), ([], []))
                        self.assertEqual(TN.Traced.lines(t.make_log), [])
                finally:
                    t.cleanup()


@unittest.skipIf(JUST is None, "just is not installed")
class ChainTest(unittest.TestCase):
    """N2."""

    def test_just_reset_without_make(self):
        for variables in (["PROGRAMMER=openocd"], ["PROGRAMMER=jlink"],
                          ["PROGRAMMER=jlink", "USE_PROGRAMMER_WRAPPER_SCRIPT=1"]):
            t = Traced()
            try:
                res = t.run([JUST, "reset", S.APPS["hello-world"], S.BOARD,
                             f"BINDIRBASE={t.bindirbase}", *variables])
                with self.subTest(variables=variables):
                    self.assertEqual(res.returncode, 0, res.stderr[-2000:])
                    self.assertTrue(t.stubs())
                    self.assertEqual(TN.make_events(t.events()), ([], []))
                    self.assertEqual(TN.Traced.lines(t.make_log), [])
            finally:
                t.cleanup()


class StaticTest(unittest.TestCase):
    """N3."""

    def test_no_process_and_no_make(self):
        for name in sorted(f for f in os.listdir(S.TOOL) if f.endswith(".py")):
            with open(os.path.join(S.TOOL, name), encoding="utf-8") as file:
                process, makes = TN.StaticTest.problems(file.read())
            with self.subTest(module=name):
                self.assertEqual(process, [])
                self.assertEqual(makes, [])

    def test_detector(self):
        process, makes = TN.StaticTest.problems("import subprocess\nsubprocess.run(['make'])\n")
        self.assertEqual((process, makes), (["subprocess"], ["make"]))


@unittest.skipIf(JUST is None, "just is not installed")
class RecipeTest(unittest.TestCase):
    """N4."""

    def test_recipe_has_no_make_call(self):
        res = subprocess.run([JUST, "--justfile", os.path.join(S.RIOTBASE, "justfile"),
                              "--dump", "--dump-format", "json"], capture_output=True,
                             text=True, check=True)
        body = json.dumps(json.loads(res.stdout)["recipes"]["reset"]["body"])
        self.assertIn("dist/tools/reset/reset.py", body)
        self.assertEqual(TN.MAKE_CALL.findall(body), [])


class DetectorTest(unittest.TestCase):
    """N5."""

    def test_positive(self):
        for text in ("make reset", "@make reset", "x; make -C a reset", "$(MAKE) reset",
                     "${MAKE} reset", "gmake reset", '"make" reset', "(make reset)",
                     "a && make"):
            with self.subTest(text=text):
                self.assertTrue(TN.MAKE_CALL.findall(text))

    def test_negative(self):
        for text in ("just reset", "cmake --build x", "makefile", "make_x reset",
                     "./dist/tools/reset/reset.py -C a", "remake"):
            with self.subTest(text=text):
                self.assertEqual(TN.MAKE_CALL.findall(text), [])


if __name__ == "__main__":
    unittest.main()
