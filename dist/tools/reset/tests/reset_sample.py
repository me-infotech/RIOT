# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Sample of step G2A-2 (reset without Make), the stub tools and the run
protocol shared by the golden recorder and the tests.

The applications of the scope on nrf52840dk (term's sample) and, for each,
the three programmers (jlink, openocd, bmp), the default programmer with and
without J-Link Commander on PATH, the programmer wrapper
(USE_PROGRAMMER_WRAPPER_SCRIPT=1) and the adapter serial
(DEBUG_ADAPTER_ID); for hello-world also the wrapper's verbose output
(PROGRAMMER_QUIET=0, QUIET=0), OPENOCD_CMD_RESET_RUN, BMP_OPTIONS,
MOST_RECENT_PORT=1, variables of the environment and the error cases. A
golden file holds per case:

  ## <case>: make -n reset [...]        the commands of the target
  ## <case>: reset environment [...]    what the reset program gets: a recorder
                                        in place of the scripts of dist/tools
                                        (jlink.sh, openocd.sh, bmp.py,
                                        programmer.py) logs its arguments and
                                        the variables of RESET_READS
  ## <case>: run [...]                  `make reset` with the real scripts and
                                        stub tools on PATH: the output, the
                                        exit status and every stub call with
                                        its arguments (and the J-Link command
                                        file)

Stub tools: JLinkExe (prints `DLL version V7.94e` for the version query),
openocd, pipx (bmp.py's interpreter, log only); date and python3 for ttys.py
come from term's sample. Nothing reaches a probe or the network
(GIT_ALLOW_PROTOCOL=file, BUILD_DIR in the temporary directory). Paths:
@RIOTBASE@, @BINDIRBASE@, @STUBS@, @HOME@, @TMP@; the wrapper's spinner and
duration are @SPIN@ and @DURATION@, escape and carriage return \\e and \\r.
The file ends with `## end`.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
TOOLS = os.path.dirname(TOOL)
sys.path.append(os.path.join(TOOLS, "term", "tests"))
for _sub in ("term", "debug", "flash"):
    if os.path.join(TOOLS, _sub) not in sys.path:
        sys.path.insert(0, os.path.join(TOOLS, _sub))
sys.path.insert(0, TOOL)

# pylint: disable=wrong-import-position
import sample as TS  # noqa: E402  (term's sample: probe stubs, golden format)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "migration"))
import hostenv  # noqa: E402  pylint: disable=wrong-import-position

RIOTBASE = TS.RIOTBASE
GOLDEN = os.path.join(HERE, "golden")
BOARD = TS.BOARD
APPS = TS.APPS
CLI = os.path.join(TOOL, "reset.py")
GOAL = "reset"
PROGRAMMERS = ("jlink", "openocd", "bmp")
# the scripts the reset command runs (RESET of the debugger data, the wrapper)
SCRIPTS = ("dist/tools/jlink/jlink.sh", "dist/tools/openocd/openocd.sh",
           "dist/tools/bmp/bmp.py", "dist/tools/programmer/programmer.py")
# the variables the reset action of each script reads: jlink.sh
# test_config/test_serial/test_version/do_reset, openocd.sh the defaults at
# the top, test_config and do_reset; bmp.py and programmer.py read none (only
# their arguments); plus the variables of the cases
RESET_READS = sorted({
    "FLASH_ADDR", "JLINK", "JLINK_DEVICE", "JLINK_IF", "JLINK_RESET_FILE", "JLINK_SERIAL",
    "JLINK_SERVER", "JLINK_SKIP_VERSION", "JLINK_SPEED", "RIOTTOOLS",
    "OPENOCD", "OPENOCD_ADAPTER_INIT", "OPENOCD_CMD_RESET_RUN", "OPENOCD_CONFIG",
    "OPENOCD_EXTRA_INIT", "OPENOCD_EXTRA_RESET_INIT", "OPENOCD_RESET_USE_CONNECT_ASSERT_SRST",
    "BMP_OPTIONS", "DEBUG_ADAPTER_ID", "PROGRAMMER", "PROGRAMMER_QUIET", "QUIET",
    "USE_PROGRAMMER_WRAPPER_SCRIPT"})
STUB_TOOLS = ("JLinkExe", "openocd", "pipx")
NO_JLINK = ("openocd", "pipx")
SPIN_RE = re.compile(r"(?:\r \x1b\[36;1m.\x1b\[0m [^\r\n]*)+")
DURATION_RE = re.compile(r"duration: [0-9]+\.[0-9]+s")


def case(variables=None, env=None, tools=STUB_TOOLS, apps=tuple(APPS), tty=None, status=0,
         outside=False, error=None, record=True):
    """A case: command line and environment variables, the stub tools on
    PATH, the applications, the answer of ttys.py, the exit status of the
    stub tool that resets (G2A_STATUS), `outside` (reset.py exits 3; only
    `make -n` is recorded), `error` (the texts of Make's `$(error)`, exit 2;
    only `make -n` is recorded), `record` (False: Make is not run for it)."""
    return {"vars": dict(variables or {}), "env": dict(env or {}), "tools": tuple(tools),
            "apps": tuple(apps), "tty": tty, "status": status, "outside": outside,
            "error": error, "record": record}


HELLO = ("hello-world",)
SERIAL = "000683123456"
CASES = {
    "jlink": case({"PROGRAMMER": "jlink"}),
    "openocd": case({"PROGRAMMER": "openocd"}),
    "bmp": case({"PROGRAMMER": "bmp"}),
    # the board's default: jlink when JLinkExe is found, else openocd
    "default-jlink": case(),
    "default-openocd": case(tools=NO_JLINK),
    # the wrapper dist/tools/programmer/programmer.py (R6)
    "jlink-wrapper": case({"PROGRAMMER": "jlink", "USE_PROGRAMMER_WRAPPER_SCRIPT": "1"}),
    "openocd-wrapper": case({"PROGRAMMER": "openocd", "USE_PROGRAMMER_WRAPPER_SCRIPT": "1"}),
    # the adapter serial (exported to reset by the flash data's target exports)
    "jlink-serial": case({"PROGRAMMER": "jlink", "DEBUG_ADAPTER_ID": SERIAL}),
    "openocd-serial": case({"PROGRAMMER": "openocd", "DEBUG_ADAPTER_ID": SERIAL}),
    # hello-world only
    "wrapper-verbose": case({"PROGRAMMER": "openocd", "USE_PROGRAMMER_WRAPPER_SCRIPT": "1",
                             "PROGRAMMER_QUIET": "0"}, apps=HELLO),
    "wrapper-quiet-0": case({"PROGRAMMER": "jlink", "USE_PROGRAMMER_WRAPPER_SCRIPT": "1",
                             "QUIET": "0"}, apps=HELLO),
    "openocd-reset-run": case({"PROGRAMMER": "openocd",
                               "OPENOCD_CMD_RESET_RUN": "-c 'reset halt'"}, apps=HELLO),
    "bmp-options": case({"PROGRAMMER": "bmp", "BMP_OPTIONS": "--port /dev/ttyACM0"},
                        apps=HELLO),
    "most-recent-jlink": case({"PROGRAMMER": "jlink", "MOST_RECENT_PORT": "1"}, tty="found",
                              apps=HELLO),
    # variables of the environment, as Make takes them
    "env-programmer": case(env={"PROGRAMMER": "openocd"}, apps=HELLO),
    "env-reset-run": case({"PROGRAMMER": "openocd"},
                          env={"OPENOCD_CMD_RESET_RUN": "-c 'reset init'"}, apps=HELLO),
    "env-wrapper": case({"PROGRAMMER": "jlink"}, env={"USE_PROGRAMMER_WRAPPER_SCRIPT": "1"},
                        apps=HELLO),
    # errors of the run: exit 2 as Make
    "openocd-fails": case({"PROGRAMMER": "openocd"}, status=1, apps=HELLO),
    "jlink-fails": case({"PROGRAMMER": "jlink"}, status=1, apps=HELLO),
    "wrapper-fails": case({"PROGRAMMER": "openocd", "USE_PROGRAMMER_WRAPPER_SCRIPT": "1"},
                          status=1, apps=HELLO),
    "reset-missing": case({"PROGRAMMER": "openocd", "RESET": "no-such-reset"}, apps=HELLO),
    "pipx-missing": case({"PROGRAMMER": "bmp"}, tools=("JLinkExe", "openocd"), apps=HELLO),
    # errors of the configuration: Make's $(error), exit 2
    "unknown-programmer": case({"PROGRAMMER": "nosuch"}, apps=HELLO,
                               error=("FLASHFILE is not defined for this board: nrf52840dk",)),
    "features-missing": case({"FEATURES_REQUIRED": "periph_eth"}, apps=HELLO,
                             error=("There are unsatisfied feature requirements: periph_eth",
                                    "You can let the build continue on expected errors by "
                                    "setting CONTINUE_ON_EXPECTED_ERRORS=1 to the command "
                                    "line.")),
    # outside the data: exit 3 (R5)
    "pyocd": case({"PROGRAMMER": "pyocd"}, outside=True, apps=HELLO),
    "iotlab": case({"IOTLAB_NODE": "m3-1.grenoble.iot-lab.info"}, outside=True, apps=HELLO),
    "emulate": case({"EMULATE": "1"}, outside=True, apps=HELLO),
    "native64": case({"BOARD": "native64"}, outside=True, apps=HELLO),
    "makeflags": case(env={"MAKEFLAGS": "-j2"}, outside=True, record=False, apps=HELLO),
    "makefiles": case(env={"MAKEFILES": "/dev/null"}, outside=True, record=False, apps=HELLO),
}


def cases(app: str) -> dict:
    return {name: c for name, c in CASES.items() if app in c["apps"]}


def golden_path(app: str) -> str:
    return os.path.join(GOLDEN, f"{app}__{BOARD}.txt")


def board(c: dict) -> str:
    return c["vars"].get("BOARD", BOARD)


def title(name: str, app_dir: str, c: dict, what: str) -> str:
    shown = " ".join(shlex.quote(f"{k}={v}") for k, v in c["vars"].items() if k != "BOARD")
    env = " ".join(shlex.quote(f"env:{k}={v}") for k, v in c["env"].items())
    words = " ".join(w for w in (app_dir, f"BOARD={board(c)}", shown, env) if w)
    return f"## {name}: {what} [{words}]"


# --- stubs ------------------------------------------------------------------------
STUB = """#!/bin/sh
# stub of {tool} (step G2A-2 tests): records its arguments and the variables
# of RESET_READS it gets
{{
  printf '%s' '{tool}'
  for a in "$@"; do printf ' [%s]' "$a"; done
  printf '\\n'
  for n in {names}; do
    eval "set=\\${{$n+x}}"
    if [ -n "$set" ]; then eval "printf '  %s=[%s]\\n' $n \\"\\$$n\\""; fi
  done
}} >> "$G2A_STUB_LOG"
prev=
for a in "$@"; do
  if [ "$prev" = "-commandfile" ] && [ -f "$a" ]; then
    sed 's/^/  commandfile: /' "$a" >> "$G2A_STUB_LOG"
  fi
  prev="$a"
done
if [ '{tool}' = JLinkExe ] && ! printf '%s' "$*" | grep -q commandfile; then
  echo "DLL version V7.94e, compiled Jan  1 2026 00:00:00"
  exit 0
fi
echo "{tool}: stub reset"
exit "${{G2A_STATUS:-0}}"
"""

RECORDER = """#!/bin/sh
# recorder in place of a reset script (golden files of step G2A-2)
{{
  printf 'reset program %s' '{name}'
  for a in "$@"; do printf ' [%s]' "$a"; done
  printf '\\n'
  for n in {names}; do
    eval "set=\\${{$n+x}}"
    if [ -n "$set" ]; then eval "printf '%s=[%s]\\n' $n \\"\\$$n\\""; else printf '%s unset\\n' $n; fi
  done
}} >> "$G2A_ENV_LOG"
exit 0
"""


def make_stubs(root: str, tools) -> dict:
    """`probe` (date, python3 of term's sample) and `tools` (the stubs of the case)."""
    dirs = TS.make_stubs(root, ())
    dirs["tools"] = os.path.join(root, "tools")
    os.makedirs(dirs["tools"], exist_ok=True)
    for tool in tools:
        TS.write_executable(os.path.join(dirs["tools"], tool),
                            STUB.format(tool=tool, names=" ".join(RESET_READS)))
    return dirs


def stub_path(dirs: dict) -> str:
    """The stubs first, then the system without the board tools of the host
    (hostenv: an installed JLinkExe must not change the programmer)."""
    return hostenv.system_path(dirs["probe"], dirs["tools"])


def make_argv(app_dir: str, c: dict, bindirbase: str, extra: list) -> list:
    return (["make", "--no-print-directory", "-C", app_dir, f"BOARD={board(c)}",
             f"BINDIRBASE={bindirbase}"]
            + [f"{k}={v}" for k, v in c["vars"].items() if k != "BOARD"] + extra)


def tool_argv(app_dir: str, c: dict, bindirbase: str, options=()) -> list:
    return ([sys.executable, CLI, *options, "-C", app_dir, f"BOARD={board(c)}",
             f"BINDIRBASE={bindirbase}"]
            + [f"{k}={v}" for k, v in c["vars"].items() if k != "BOARD"])


def norm_output(text: str) -> str:
    """The wrapper's spinner (time dependent) and duration, escape and
    carriage return shown."""
    text = DURATION_RE.sub("duration: @DURATION@", SPIN_RE.sub("@SPIN@", text))
    return text.replace("\x1b", "\\e").replace("\r", "\\r")


class Run:
    """The temporary directory of one case: HOME, BINDIRBASE, BUILD_DIR, the stubs."""

    def __init__(self, root: str, app_dir: str, c: dict, tmp: str):
        self.root, self.app_dir, self.c, self.tmp = root, app_dir, c, tmp
        self.home = os.path.join(tmp, "home")
        os.makedirs(self.home, exist_ok=True)
        self.bindirbase = os.path.join(tmp, "bin")
        self.stubs = os.path.join(tmp, "stubs")
        self.path = stub_path(make_stubs(self.stubs, c["tools"]))
        self.stub_log = os.path.join(tmp, "stub.log")
        self.env_log = os.path.join(tmp, "env.log")
        self.tty_log = os.path.join(tmp, "tty.log")
        self.pairs = [(root, "@RIOTBASE@"), (self.bindirbase, "@BINDIRBASE@"),
                      (self.stubs, "@STUBS@"), (self.home, "@HOME@"), (tmp, "@TMP@")]

    def norm(self, text: str) -> str:
        return norm_output(TS.normalise(text, self.pairs))

    def env(self) -> dict:
        """env -i PATH HOME LC_ALL USER TMPDIR, what keeps the run offline,
        the logs, the case's environment."""
        env = {"PATH": self.path, "HOME": self.home, "LC_ALL": "C", "USER": TS.USER,
               "TMPDIR": self.tmp, "GIT_ALLOW_PROTOCOL": "file",
               "BUILD_DIR": os.path.join(self.tmp, "build"),
               "G2A_STUB_LOG": self.stub_log, "G2A_ENV_LOG": self.env_log,
               "G2B_TTY_LOG": self.tty_log}
        if self.c["tty"]:
            env["G2B_TTY"] = self.c["tty"]
        if self.c["status"]:
            env["G2A_STATUS"] = str(self.c["status"])
        env.update(self.c["env"])
        return env

    def make_argv(self, extra: list) -> list:
        return make_argv(self.app_dir, self.c, self.bindirbase, extra)

    def tool_argv(self, options=()) -> list:
        return tool_argv(self.app_dir, self.c, self.bindirbase, options)

    def capture(self, argv: list) -> tuple:
        res = subprocess.run(argv, cwd=self.root, env=self.env(), capture_output=True,
                             text=True, stdin=subprocess.DEVNULL, check=False)
        return res.returncode, res.stdout, res.stderr

    def lines(self, path: str) -> list:
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as file:
            return [self.norm(line) for line in file.read().split("\n") if line]

    def run(self, argv: list) -> tuple:
        """(exit status, output lines, stub lines): the golden `run` section
        (stdout and stderr merged, `make: ***` lines left out); only the
        calls of this run are logged."""
        self.clear()
        res = subprocess.run(argv, cwd=self.root, env=self.env(), stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, check=False)
        text = self.norm(res.stdout.decode("utf-8", "replace"))
        out = [f"out: {line}" for line in text.split("\n")
               if line and not line.startswith("make: ***")]
        return res.returncode, out, self.lines(self.stub_log) + self.lines(self.tty_log)

    def clear(self):
        """Empty the logs (one Run serves `-n`, the environment and the run)."""
        for path in (self.stub_log, self.env_log, self.tty_log):
            if os.path.exists(path):
                os.remove(path)

    def environment_lines(self) -> list:
        return self.lines(self.env_log)


def runs(c: dict) -> bool:
    """The case runs the reset program (not only `make -n`)."""
    return not (c["outside"] or c["error"])


def term_test_module(name: str):
    """A test module of term (its helpers), loaded under another name."""
    import importlib.util   # pylint: disable=import-outside-toplevel
    path = os.path.join(TOOLS, "term", "tests", f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"term_tests_{name}", path)
    module = importlib.util.module_from_spec(spec)
    saved = list(sys.path)
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = saved          # its own directory stays behind this one
    return module


def tool_environment(run: Run) -> list:
    """The golden form of the reset environment for reset.py: the recorder's
    lines, computed in this process with the environment of the case
    (reset.py runs the line with environment.child_environment, so a
    variable a Make file unexports is gone)."""
    import shlex as _shlex            # pylint: disable=import-outside-toplevel
    import reset as RS                # pylint: disable=import-outside-toplevel
    import environment as E           # pylint: disable=import-outside-toplevel
    import flash as FL                # pylint: disable=import-outside-toplevel
    environ = run.env()
    variables = {"BOARD": board(run.c), "BINDIRBASE": run.bindirbase}
    variables.update({k: v for k, v in run.c["vars"].items() if k != "BOARD"})
    from unittest import mock         # pylint: disable=import-outside-toplevel
    with mock.patch.dict(os.environ, environ, clear=True):    # the probes' shell
        result = RS.plan_reset(os.path.join(run.root, run.app_dir), variables, environ,
                               isatty=lambda _fd: False)
    env = E.child_environment(environ, result["env"], result["unset"])
    argv = _shlex.split(FL.shown(result["recipe"][1]))
    script = os.path.relpath(argv[0], run.root)
    lines = [run.norm("reset program " + script + "".join(f" [{a}]" for a in argv[1:]))]
    return lines + [run.norm(f"{n}=[{env[n]}]") if n in env else f"{n} unset"
                    for n in RESET_READS]
