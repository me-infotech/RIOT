#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""A1-A7: the algorithm of reset.py, case by case.

A1 the recipe: check_cmd with "Reset program", Make's colours (only on a
   terminal; CC_NOCOLOR=1 none), PROGRAMMER_RESET as the second line; `@`
   of the wrapper hides the line, `-n` prints it without `@`
A2 R3, shared modules: reset.py evaluates with term.py (the flash evaluator
   plus the debugger data), takes check_programmer of debug.py, the warning
   of flash.py, the export rule and the run of term.py; it defines no
   evaluator, export rule or check_cmd runner of its own
A3 exit 3 (R5): a programmer without debugger data (pyocd), IOTLAB_NODE,
   EMULATE=1, a board without terminal data (native64), MAKEFLAGS, MFLAGS or
   MAKEFILES in the environment; nothing is run
A4 exit 2 (R5): Make's `$(error)` (unknown programmer: FLASHFILE; missing
   features, at evaluation like Makefile.include:835), a missing reset
   program (check_cmd text kept), a failing one; no `make: ***` line
A5 the target exports for the goal `reset`: OPENOCD_CMD_RESET_RUN (only
   reset), JLINK_SERIAL and the OPENOCD_TARGETS variables (JLINK_TARGETS,
   OPENOCD_TARGETS name reset), not the variables of the flash or debug
   targets
A6 the default programmer: jlink when JLinkExe is found, else openocd
A7 command line: -C and BOARD are needed (usage error), -n and --print-env
   run nothing
"""

import ast
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import reset_sample as S  # noqa: E402
import reset as RS  # noqa: E402
import term as TM  # noqa: E402

HELLO = os.path.join(S.RIOTBASE, S.APPS["hello-world"])
NO_TTY = lambda _fd: False   # noqa: E731
TTY = lambda _fd: True       # noqa: E731


class FakeVariables:
    def __init__(self, **values):
        self.values = values

    def get(self, name):
        return self.values.get(name, "")


def plan(variables=None, environ=None, **kwargs):
    return RS.plan_reset(HELLO, dict({"BOARD": S.BOARD}, **(variables or {})),
                         dict(environ or {}), isatty=kwargs.get("isatty", NO_TTY))


def cli(*variables, env=None, tools=S.STUB_TOOLS, options=()):
    """reset.py in a temporary directory with the stub tools on PATH."""
    with tempfile.TemporaryDirectory(prefix="g2a-reset-") as tmp:
        run = S.Run(S.RIOTBASE, S.APPS["hello-world"], S.case(tools=tools), tmp)
        environ = dict(run.env(), **(env or {}))
        res = subprocess.run([sys.executable, S.CLI, *options, "-C", HELLO,
                              f"BOARD={S.BOARD}", f"BINDIRBASE={run.bindirbase}", *variables],
                             env=environ, capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, check=False)
        stubs = run.lines(run.stub_log)
        left = sorted(set(os.listdir(tmp)) - {"home", "stubs", "stub.log", "tty.log"})
    return res, stubs, left


class RecipeTest(unittest.TestCase):
    """A1."""

    def test_lines(self):
        v = FakeVariables(RESET="/r.sh", PROGRAMMER_RESET="/r.sh reset", OS="Linux")
        lines, sh = RS.recipe(v, NO_TTY)
        self.assertEqual(lines, [
            "@command -v /r.sh >/dev/null 2>&1 || { /usr/bin/env echo 'Reset program /r.sh is "
            "required but not found in PATH.  Aborting.'; exit 1;}", "/r.sh reset"])
        self.assertEqual(sh, "/bin/sh")

    def test_colours(self):
        v = FakeVariables(RESET="/r.sh", PROGRAMMER_RESET="x", OS="Linux")
        lines, _ = RS.recipe(v, TTY)
        self.assertIn(r"/usr/bin/env echo -e '\033[1;31mReset program /r.sh", lines[0])
        self.assertIn(r"Aborting.\033[0m'", lines[0])
        v = FakeVariables(RESET="/r.sh", PROGRAMMER_RESET="x", OS="Linux", CC_NOCOLOR="1")
        self.assertNotIn(r"\033", RS.recipe(v, TTY)[0][0])
        v = FakeVariables(RESET="/r.sh", PROGRAMMER_RESET="x", OS="Darwin")
        self.assertEqual(RS.recipe(v, TTY)[1], "bash")

    def test_wrapper_line_is_hidden(self):
        result = plan({"PROGRAMMER": "jlink", "USE_PROGRAMMER_WRAPPER_SCRIPT": "1"})
        self.assertTrue(result["recipe"][1].startswith("@"))
        res, _stubs, _ = cli("PROGRAMMER=jlink", "USE_PROGRAMMER_WRAPPER_SCRIPT=1",
                             options=("-n",))
        self.assertEqual(res.returncode, 0)
        self.assertTrue(res.stdout.split("\n")[1].startswith(
            os.path.join(S.RIOTBASE, "dist/tools/programmer/programmer.py --action Resetting")))

    def test_direct_line_is_echoed(self):
        res, stubs, _ = cli("PROGRAMMER=openocd")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.split("\n")[0],
                         os.path.join(S.RIOTBASE, "dist/tools/openocd/openocd.sh") + " reset")
        self.assertTrue(stubs[0].startswith("openocd "))


class SharedModulesTest(unittest.TestCase):
    """A2 (R3)."""

    def test_reuses_and_defines_nothing_of_its_own(self):
        with open(S.CLI, encoding="utf-8") as file:
            tree = ast.parse(file.read())
        functions = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        classes = {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
        self.assertEqual(functions, {"recipe", "plan_reset", "parse", "main"})
        self.assertEqual(classes, set())
        calls = {f"{n.func.value.id}.{n.func.attr}" for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and isinstance(n.func.value, ast.Name)}
        for used in ("TM.evaluate", "TM.colours", "TM.terminal_environment", "TM.run",
                     "DB.check_programmer", "FL.supported_warning", "FL.shown", "E.withheld"):
            self.assertIn(used, calls)

    def test_run_is_terms(self):
        with mock.patch.object(TM, "run", return_value=0) as run, \
                redirect_stdout(io.StringIO()):
            self.assertEqual(RS.main(["-C", HELLO, f"BOARD={S.BOARD}", "PROGRAMMER=openocd"]), 0)
        result = run.call_args[0][0]
        self.assertEqual(result["recipe"][1],
                         os.path.join(S.RIOTBASE, "dist/tools/openocd/openocd.sh") + " reset")


class OutsideTest(unittest.TestCase):
    """A3."""

    def test_exit_3(self):
        for variables, env, text in (
                (["PROGRAMMER=pyocd"], {}, "programmer pyocd"),
                (["IOTLAB_NODE=m3-1"], {}, "IOTLAB_NODE"),
                (["EMULATE=1"], {}, "EMULATE=1"),
                (["BOARD=native64"], {}, "board native64"),
                ([], {"MAKEFLAGS": "-j2"}, "MAKEFLAGS"),
                ([], {"MFLAGS": "-j2"}, "MFLAGS"),
                ([], {"MAKEFILES": "/dev/null"}, "MAKEFILES")):
            res, stubs, left = cli(*variables, env=env)
            with self.subTest(variables=variables, env=env):
                self.assertEqual(res.returncode, 3, res.stderr)
                self.assertTrue(res.stderr.startswith("error: "), res.stderr)
                self.assertIn(text, res.stderr)
                self.assertIn("make", res.stderr)
                self.assertEqual(res.stdout, "")
                self.assertEqual((stubs, left), ([], []))


class ErrorTest(unittest.TestCase):
    """A4."""

    def test_configuration_errors(self):
        for variables, texts in (
                (["PROGRAMMER=nosuch"], ["FLASHFILE is not defined for this board: nrf52840dk"]),
                (["FEATURES_REQUIRED=periph_eth"],
                 ["There are unsatisfied feature requirements: periph_eth",
                  "CONTINUE_ON_EXPECTED_ERRORS=1"])):
            res, stubs, _ = cli(*variables)
            with self.subTest(variables=variables):
                self.assertEqual(res.returncode, 2)
                for text in texts:
                    self.assertIn(text, res.stderr)
                self.assertNotIn("make: ***", res.stderr)
                self.assertEqual(stubs, [])

    def test_warning_before_the_error(self):
        """Makefile.include:336 warns before :471 stops, as Make."""
        res, _, _ = cli("PROGRAMMER=nosuch")
        self.assertEqual(res.stderr.split("\n")[:2], [
            "warning: 'nosuch' programmer is not supported by this board. Supported "
            "programmers: 'openocd bmp jlink'",
            "error: FLASHFILE is not defined for this board: nrf52840dk"])

    def test_missing_and_failing_program(self):
        res, stubs, _ = cli("PROGRAMMER=openocd", "RESET=no-such-reset")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(res.stdout, "Reset program no-such-reset is required but not found "
                                     "in PATH.  Aborting.\n")
        self.assertEqual(stubs, [])
        res, stubs, _ = cli("PROGRAMMER=openocd", env={"G2A_STATUS": "1"})
        self.assertEqual(res.returncode, 2)
        self.assertTrue(stubs[0].startswith("openocd "))
        self.assertNotIn("make", res.stderr)
        res, _, _ = cli("PROGRAMMER=bmp", tools=("openocd",))
        self.assertEqual(res.returncode, 2)


class ExportTest(unittest.TestCase):
    """A5."""

    def test_reset_run_only_for_reset(self):
        result = plan({"PROGRAMMER": "openocd", "OPENOCD_CMD_RESET_RUN": "-c 'reset halt'"})
        self.assertEqual(result["env"]["OPENOCD_CMD_RESET_RUN"], "-c 'reset halt'")
        self.assertEqual(result["env"]["OPENOCD_CONFIG"],
                         os.path.join(S.RIOTBASE, "boards/common/nrf52/dist/openocd.cfg"))
        term = TM.evaluate(HELLO, {"BOARD": S.BOARD, "PROGRAMMER": "openocd"}, {},
                           goals=("debug",), termdeps=False)
        env = TM.terminal_environment(term, "debug", {})
        self.assertNotIn("OPENOCD_CMD_RESET_RUN", env)

    def test_jlink_targets(self):
        result = plan({"PROGRAMMER": "jlink", "DEBUG_ADAPTER_ID": S.SERIAL})
        self.assertEqual(result["env"]["JLINK_SERIAL"], S.SERIAL)
        self.assertEqual(result["env"]["JLINK_DEVICE"], "nrf52840_xxaa")
        # only for flash and flash-only (JLINK_FLASH_TARGETS), not for reset
        self.assertNotIn("JLINK_PRE_FLASH", plan({"PROGRAMMER": "jlink"})["env"])

    def test_flash_only_variables_not_exported(self):
        env = plan({"PROGRAMMER": "openocd", "IMAGE_OFFSET": "0x1000"})["env"]
        self.assertEqual(env.get("IMAGE_OFFSET"), "0x1000")       # command line: always
        env = plan({"PROGRAMMER": "openocd"})["env"]
        self.assertNotIn("OPENOCD_SKIP_VERIFY", env)


class DefaultProgrammerTest(unittest.TestCase):
    """A6."""

    def test_default(self):
        res, stubs, _ = cli()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(stubs[0].startswith("JLinkExe "))
        res, stubs, _ = cli(tools=S.NO_JLINK)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(stubs[0].startswith("openocd "))


class CommandLineTest(unittest.TestCase):
    """A7."""

    def test_usage(self):
        for argv in ([], ["-C", HELLO], [f"BOARD={S.BOARD}"], ["-C", HELLO, "BOARD"]):
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    RS.parse(argv)
                self.assertEqual(raised.exception.code, 2)

    def test_dry_run_and_print_env_run_nothing(self):
        res, stubs, _ = cli("PROGRAMMER=jlink", options=("-n",))
        self.assertEqual((res.returncode, stubs), (0, []))
        self.assertEqual(len(res.stdout.strip().split("\n")), 2)
        res, stubs, _ = cli("PROGRAMMER=jlink", options=("--print-env",))
        self.assertEqual((res.returncode, stubs), (0, []))
        self.assertIn("JLINK_DEVICE=nrf52840_xxaa", res.stdout.split("\n"))


if __name__ == "__main__":
    unittest.main()
