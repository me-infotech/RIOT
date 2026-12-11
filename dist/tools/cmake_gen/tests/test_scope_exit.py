# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""R3 (exit 3 before anything is created, step g3-05): a request outside the
data stops `just build` and the commands that build first (`just flash`,
`just bindist`) with exit status 3 and the message of the plan, before a
build directory, BUILD_DIR, a package download or a cmake/ninja process.
The check is plan.check_scope, run by `cmake_gen.py build`; flash and
bindist call that build and pass its exit status 3 on."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, "..", "..", "migration"))
import sample  # noqa: E402
import plan as P  # noqa: E402
import hostenv  # noqa: E402

TOOLS = os.path.join(sample.RIOTBASE, "dist", "tools")
CMAKE_GEN = os.path.join(TOOLS, "cmake_gen", "cmake_gen.py")
FLASH = os.path.join(TOOLS, "flash", "flash.py")
BINDIST = os.path.join(TOOLS, "bindist", "bindist.py")
STUBS = ("cmake", "ninja", "make", "gmake")

# (application, board, variables, text of the message): a board without
# data, an application without data (both: the message of `cmake_gen.py
# plan`) and ARCHIVES (in the data of flash and bindist, outside the build:
# only the check of the build stops it)
OUTSIDE = [("examples/basic/hello-world", "samr21-xpro", [], "is not converted to data"),
           ("examples/basic/blinky", "nrf52840dk", [], "riot-app.yaml"),
           ("examples/advanced/bindist", "nrf52840dk", ["ARCHIVES=x.a"],
            "error: ARCHIVES are outside the build of step G3-1\n")]


class Sandbox:
    """Temporary HOME, BUILD_DIR and PATH with stubs of cmake, ninja and make
    that record their calls, then the system without the board tools of the
    host (hostenv: no real flasher). The applications run as copies in a
    second temporary directory (`apps`, RIOTBASE the real tree), so a check
    that failed would create the build directory, bin/ or bindist/ there and
    never in the repository."""

    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="scope-exit-")
        self.apps = tempfile.mkdtemp(prefix="scope-exit-apps-")
        self.bin = os.path.join(self.root, "bin")
        self.home = os.path.join(self.root, "home")
        self.calls = os.path.join(self.root, "calls")
        self.build_dir = os.path.join(self.root, "build")
        os.makedirs(self.bin)
        os.makedirs(self.home)
        for tool in STUBS:
            path = os.path.join(self.bin, tool)
            with open(path, "w", encoding="utf-8") as file:
                file.write(f'#!/bin/sh\necho "{tool} $*" >> "{self.calls}"\nexit 0\n')
            os.chmod(path, 0o755)

    def env(self) -> dict:
        env = {k: v for k, v in os.environ.items()
               if k not in ("MAKEFLAGS", "MFLAGS", "MAKEFILES", "BUILD_DIR")}
        env.update(PATH=hostenv.system_path(self.bin), HOME=self.home,
                   GIT_ALLOW_PROTOCOL="file")
        return env

    def app(self, app: str) -> str:
        """The copy of the application (without bin/ and bindist/)."""
        copy = os.path.join(self.apps, app)
        if not os.path.isdir(copy):
            shutil.copytree(os.path.join(sample.RIOTBASE, app), copy, symlinks=True,
                            ignore=shutil.ignore_patterns("bin", "bindist"))
        return copy

    def run(self, tool: str, command: str, app: str, board: str, *extra):
        return subprocess.run([sys.executable, tool, command, "-C", self.app(app),
                               f"BOARD={board}", f"RIOTBASE={sample.RIOTBASE}",
                               f"BUILD_DIR={self.build_dir}", *extra],
                              cwd=self.apps, env=self.env(), capture_output=True,
                              text=True, check=False)

    def stub_calls(self) -> list:
        if not os.path.exists(self.calls):
            return []
        with open(self.calls, encoding="utf-8") as file:
            return file.read().splitlines()

    def entries(self) -> list:
        return sorted(os.listdir(self.root))

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.apps, ignore_errors=True)


def repository_state(app: str) -> list:
    """What the real application directory holds of bin/ and bindist/
    (unchanged by every case)."""
    state = []
    for name in ("bin", "bindist"):
        top = os.path.join(sample.RIOTBASE, app, name)
        for dirpath, dirnames, filenames in os.walk(top):
            state += [os.path.join(dirpath, n) for n in sorted(dirnames + filenames)]
    return sorted(state)


def plan_message(sandbox: Sandbox, app: str, board: str) -> str:
    res = sandbox.run(CMAKE_GEN, "plan", app, board, "BINDIR=/nonexistent", "--no-packages",
                      "--json", os.devnull)
    assert res.returncode == 3, res.stderr
    return res.stderr


class BuildFirstScopeTest(unittest.TestCase):
    """build, flash, bindist outside the data: exit 3, the plan's message,
    nothing created, no cmake/ninja/make started."""

    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.cleanup)

    def check(self, tool: str, command: str, case: tuple):
        app, board, extra, text = case
        before = repository_state(app)
        expected = text if text.startswith("error:") else plan_message(self.box, app, board)
        res = self.box.run(tool, command, app, board, *extra)
        self.assertEqual(res.returncode, 3, res.stderr)
        self.assertIn(text, res.stderr)
        self.assertEqual(res.stderr, expected)
        self.assertEqual(res.stdout, "")
        self.assertEqual(self.box.stub_calls(), [])
        self.assertEqual(self.box.entries(), ["bin", "home"])   # no BUILD_DIR, no calls
        self.assertEqual(os.listdir(self.box.home), [])
        # the copy had no bin/ and no bindist/: nothing may be created there
        for name in ("bin", "bindist"):
            self.assertFalse(os.path.exists(os.path.join(self.box.app(app), name)), name)
        self.assertEqual(repository_state(app), before)

    def test_build(self):
        for case in OUTSIDE:
            with self.subTest(case=case):
                self.check(CMAKE_GEN, "build", case)

    def test_build_with_build_directory(self):
        app, board, _, text = OUTSIDE[0]
        directory = os.path.join(self.box.root, "b")
        res = self.box.run(CMAKE_GEN, "build", app, board, "-B", directory)
        self.assertEqual(res.returncode, 3, res.stderr)
        self.assertIn(text, res.stderr)
        self.assertFalse(os.path.exists(directory))
        self.assertEqual(self.box.stub_calls(), [])

    def test_flash(self):
        for case in OUTSIDE:
            with self.subTest(case=case):
                self.check(FLASH, "flash", case)

    def test_bindist(self):
        for case in OUTSIDE:
            with self.subTest(case=case):
                self.check(BINDIST, "bindist", case)

    def test_inside_the_data_builds(self):
        """Negative sample: in the data the check lets the build run (stub
        cmake configures and builds in the build directory)."""
        directory = os.path.join(self.box.root, "b")
        res = self.box.run(CMAKE_GEN, "build", sample.APPS["hello-world"], sample.BOARD,
                           "-B", directory)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual([c.split()[:2] for c in self.box.stub_calls()],
                         [["cmake", "-G"], ["cmake", "--build"]])
        self.assertTrue(os.path.isfile(os.path.join(directory, "project", "CMakeLists.txt")))
        self.assertFalse(os.path.exists(self.box.build_dir))


class _Vars:
    def __init__(self, values: dict):
        self.values = values

    def get(self, name: str) -> str:
        return self.values.get(name, "")

    def words(self, name: str) -> list:
        return self.get(name).split()


class CheckScopeTest(unittest.TestCase):
    """plan.check_scope and check_files (shared by check_scope and the plan)."""

    def test_inside_the_data(self):
        P.check_scope(os.path.join(sample.RIOTBASE, sample.APPS["hello-world"]),
                      {"BOARD": sample.BOARD, "BINDIR": "/nonexistent"}, {})

    def test_board_without_data(self):
        with self.assertRaises(P.OutOfScope):
            P.check_scope(os.path.join(sample.RIOTBASE, OUTSIDE[0][0]),
                          {"BOARD": OUTSIDE[0][1], "BINDIR": "/nonexistent"}, {})

    def test_files(self):
        base = {"ELFFILE": "/b/a.elf", "BINFILE": "/b/a.bin"}
        P.check_files(_Vars(dict(base, BUILD_FILES="/b/a.elf /b/a.bin /b/a.elf")))
        for extra in ({"ARCHIVES": "x.a"}, {"BUILD_FILES": "/b/a.elf /b/a.hex"}):
            with self.subTest(extra=extra), self.assertRaises(P.OutOfScope):
                P.check_files(_Vars(dict(base, **extra)))


if __name__ == "__main__":
    unittest.main()
