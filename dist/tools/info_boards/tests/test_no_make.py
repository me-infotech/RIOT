#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""N1-N4 (R2): info-boards-supported without Make depends on Make in no way.

N1 audit-hook trace of info_boards.py and of `resolver.py
   info-boards-supported` (a supported board, a duplicated command line,
   exit 2, exit 3): no Make file is opened, no process is started at all
   (positive probes for both detectors)
N2 the chain `just info-boards-supported` -> info_boards.py with a stub
   `make`/`gmake` first on PATH that is never called
N3 static check: info_boards.py imports no module that starts processes
   and names no make program
N4 the just recipe has no make call (detector with positive and negative
   samples)
"""

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import sample  # noqa: E402

JUST = shutil.which("just")
RESOLVER = os.path.join(sample.RIOTBASE, "dist", "tools", "resolver", "resolver.py")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "migration"))
from nomake import MAKE_CALL  # noqa: E402,F401  pylint: disable=wrong-import-position
TRACER = textwrap.dedent("""
    import os, sys, json
    LOG = os.environ["G2A_TRACE_LOG"]
    def is_make_file(path):
        base = os.path.basename(str(path))
        return base.startswith("Makefile") or base.endswith(".mk")
    def hook(event, args):
        if event == "open" and args and isinstance(args[0], (str, bytes)) \\
                and is_make_file(os.fsdecode(args[0])):
            with open(LOG, "a") as f:
                f.write(json.dumps(["open", os.fsdecode(args[0])]) + "\\n")
        elif event in ("subprocess.Popen", "os.exec", "os.posix_spawn", "os.system",
                       "os.spawn", "os.fork"):
            with open(LOG, "a") as f:
                f.write(json.dumps(["run", event, str(args[:2])]) + "\\n")
    sys.addaudithook(hook)
""")
RECORD = '#!/bin/sh\necho "$(basename "$0") $*" >> "{log}"\nexit 2\n'


class Traced:
    """sitecustomize.py (the tracer) and a stub make/gmake that records and
    fails."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="g2a-nomake-")  # pylint: disable=consider-using-with
        root = self.tmp.name
        site, self.bin = os.path.join(root, "site"), os.path.join(root, "bin")
        os.makedirs(site)
        os.makedirs(self.bin)
        os.makedirs(os.path.join(root, "home"))
        with open(os.path.join(site, "sitecustomize.py"), "w", encoding="utf-8") as file:
            file.write(TRACER)
        self.trace = os.path.join(root, "trace.log")
        self.make_log = os.path.join(root, "make.log")
        for name in ("make", "gmake"):
            path = os.path.join(self.bin, name)
            with open(path, "w", encoding="utf-8") as file:
                file.write(RECORD.format(log=self.make_log))
            os.chmod(path, 0o755)
        self.env = {"PATH": self.bin + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
                    "HOME": os.path.join(root, "home"), "LC_ALL": "C",
                    "GIT_ALLOW_PROTOCOL": "file", "PYTHONPATH": site, "G2A_TRACE_LOG": self.trace}

    def run(self, argv, **environ):
        return subprocess.run(argv, env={**self.env, **environ}, capture_output=True, text=True,
                              cwd=sample.RIOTBASE, stdin=subprocess.DEVNULL, check=False)

    def events(self):
        if not os.path.exists(self.trace):
            return []
        with open(self.trace, encoding="utf-8") as file:
            return [json.loads(line) for line in file if line.strip()]

    def make_calls(self):
        if not os.path.exists(self.make_log):
            return []
        with open(self.make_log, encoding="utf-8") as file:
            return file.read().splitlines()

    def cleanup(self):
        self.tmp.cleanup()


class TraceTest(unittest.TestCase):
    """N1."""

    RUNS = (({"BOARDS": "nrf52840dk"}, ["BOARD=nrf52840dk"], 0),
            ({}, ["BOARD=nrf52840dk", "BOARDS=nrf52840dk nrf52840dk"], 0),
            ({"BOARDS": "nrf52840dk no-such-board"}, ["BOARD=nrf52840dk"], 2),
            ({"BOARDS": "nrf52840dk native64"}, ["BOARD=nrf52840dk"], 3),
            ({}, ["BOARD=nrf52840dk"], 3))

    def test_no_make_file_and_no_process(self):
        for cli in ([sys.executable, sample.CLI, sample.GOAL, "-C"],
                    [sys.executable, RESOLVER, sample.GOAL, "-C"]):
            for app_dir in sample.APPS.values():
                for environ, variables, status in self.RUNS:
                    t = Traced()
                    try:
                        res = t.run(cli + [app_dir, f"BINDIRBASE={t.tmp.name}/bin", *variables],
                                    **environ)
                        with self.subTest(cli=cli[1], app=app_dir, variables=variables):
                            self.assertEqual(res.returncode, status, res.stderr)
                            self.assertEqual(t.events(), [])
                            self.assertEqual(t.make_calls(), [])
                    finally:
                        t.cleanup()

    def test_probes_of_the_detectors(self):
        t = Traced()
        try:
            script = ("import subprocess; open('Makefile.include').read(); "
                      "subprocess.run(['make', '--version'])")
            t.run([sys.executable, "-c", script])
            kinds = sorted({e[0] for e in t.events()})
            self.assertEqual(kinds, ["open", "run"])
            self.assertEqual(t.make_calls(), ["make --version"])
        finally:
            t.cleanup()


@unittest.skipIf(JUST is None, "just is not installed")
class JustChainTest(unittest.TestCase):
    """N2."""

    def test_stub_make_never_called(self):
        t = Traced()
        try:
            res = t.run([JUST, "--justfile", os.path.join(sample.RIOTBASE, "justfile"),
                         sample.GOAL, sample.HELLO, "BOARD=nrf52840dk",
                         f"BINDIRBASE={t.tmp.name}/bin", "BOARDS=nrf52840dk  nrf52840dk"])
            self.assertEqual((res.returncode, res.stdout), (0, "nrf52840dk nrf52840dk\n"),
                             res.stderr)
            self.assertEqual(t.make_calls(), [])
            self.assertEqual([e for e in t.events() if e[0] == "open"], [])
        finally:
            t.cleanup()


class StaticTest(unittest.TestCase):
    """N3."""

    PROCESS_MODULES = {"subprocess", "pty", "multiprocessing", "pexpect"}

    def imports(self, path):
        with open(path, encoding="utf-8") as file:
            tree = ast.parse(file.read())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        return names, tree

    def test_no_process_and_no_make(self):
        names, tree = self.imports(sample.CLI)
        self.assertFalse(names & self.PROCESS_MODULES)
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Attribute)
                 and n.func.attr in ("system", "popen", "execv", "execvp", "spawnv")]
        self.assertEqual(calls, [])
        strings = [n.value for n in ast.walk(tree)
                   if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        self.assertEqual([s for s in strings if s in ("make", "gmake")], [])

    def test_probe(self):
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as file:
            file.write("import subprocess\nimport os\nos.system('x')\nX = 'make'\n")
        try:
            names, tree = self.imports(file.name)
            self.assertIn("subprocess", names)
            self.assertTrue([n for n in ast.walk(tree) if isinstance(n, ast.Call)
                             and isinstance(n.func, ast.Attribute) and n.func.attr == "system"])
        finally:
            os.remove(file.name)


@unittest.skipIf(JUST is None, "just is not installed")
class RecipeTest(unittest.TestCase):
    """N4."""

    def test_recipe_has_no_make_call(self):
        res = subprocess.run([JUST, "--justfile", os.path.join(sample.RIOTBASE, "justfile"),
                              "--dump", "--dump-format", "json"], capture_output=True, text=True,
                             check=True)
        recipe = json.loads(res.stdout)["recipes"][sample.GOAL]
        text = "\n".join("".join(part if isinstance(part, str) else json.dumps(part)
                                 for part in line) for line in recipe["body"])
        self.assertIn("info_boards.py", text)
        self.assertIsNone(MAKE_CALL.search(text))

    def test_detector_samples(self):
        for text in ("make -C x info-boards-supported", "@make info", "a; make x",
                     "$(MAKE) x", "${MAKE} -C x", "\"make\" x", "x | gmake -s"):
            with self.subTest(positive=text):
                self.assertIsNotNone(MAKE_CALL.search(text))
        for text in ("./dist/tools/info_boards/info_boards.py info-boards-supported",
                     "cmake --build", "makefile", "remake x", "make_thing", "# make-up"):
            with self.subTest(negative=text):
                self.assertIsNone(MAKE_CALL.search(text))


if __name__ == "__main__":
    unittest.main()
