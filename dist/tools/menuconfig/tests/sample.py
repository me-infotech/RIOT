# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Sample of step G2A-3 (menuconfig without Make) and the run protocol
shared by the golden recorder and the tests.

The applications of the scope on nrf52840dk. A *session* is a list of steps
on one BINDIRBASE (the generated files carry over from step to step); each
step runs `make menuconfig` (or menuconfig.py) in a pseudo terminal
(TERM=xterm, 24x80) and types its keys once the menu is shown:

  QUIT  `Q` (no change: menuconfig quits without asking)
  EDIT  `/` THREAD_NAMES <Enter> (jump to the symbol), <Space> (toggle it),
        `Q`, `y` (save on quit)

A golden file holds per step:

  ## <session>/<step>: menuconfig [...]   the exit status, the output (before
                                          and after the menu; the menu itself
                                          is @TUI@), the generated files
                                          (content, or SHA-256 for out.config.d
                                          and deps/) and which of them changed
  ## <session>/<step>: environment [...]  (environment sessions) what
                                          genconfig.py and riot_menuconfig.py
                                          got: a recorder in place of them logs
                                          the arguments and the environment

Nothing is downloaded (GIT_ALLOW_PROTOCOL=file, BUILD_DIR in the temporary
directory); Kconfiglib (kconfiglib.py, menuconfig.py) must be present in
dist/tools/kconfiglib. Paths: @RIOTBASE@, @BINDIRBASE@, @HOME@, @TMP@.
The file ends with `## end`.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import pty
import re
import select
import shlex
import signal
import struct
import subprocess
import sys
import termios
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
TOOLS = os.path.dirname(TOOL)
RIOTBASE = os.path.normpath(os.path.join(TOOLS, "..", ".."))
GOLDEN = os.path.join(HERE, "golden")
CLI = os.path.join(TOOL, "menuconfig.py")
KCONFIGLIB = os.path.join(TOOLS, "kconfiglib")
BOARD = "nrf52840dk"
APPS = {
    "hello-world": "examples/basic/hello-world",
    "gnrc_networking": "examples/networking/gnrc/networking",
    "bindist": "examples/advanced/bindist",
}
GOAL = "menuconfig"
QUIT = ("Q",)
EDIT = ("/", "THREAD_NAMES", "\r", " ", "Q", "y")
# the programs a recorder stands in for while the environment is recorded
RECORDED = ("genconfig.py", "riot_menuconfig.py")
# GENERATED_DIR files shown with their content (the others by SHA-256)
SHOWN = ("Kconfig.dep", "env.config", "Kconfig.external_modules", "Kconfig.external_pkgs",
         "out.config", "out.config.old", "autoconf.h")
ROWS, COLS = 24, 80
TUI_ON, TUI_OFF = "\x1b[?1049h", "\x1b[?1049l"
ESCAPES = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[()][0-9A-Za-z]|\x1b[=>78]")


def kconfiglib_present() -> bool:
    return all(os.path.isfile(os.path.join(KCONFIGLIB, f))
               for f in ("kconfiglib.py", "menuconfig.py"))


SKIP_REASON = ("Kconfiglib is not in dist/tools/kconfiglib (kconfiglib.py, menuconfig.py "
               "are git-ignored; CI takes them from the pinned clone of the register)")


def step(name, keys=QUIT, variables=None, env=None, dry_run=False, tty=True, outside=False):
    """A step: the keys typed into the menu, command line and environment
    variables, `dry_run` (`-n`), `tty` (False: no terminal, TERM unset),
    `outside` (menuconfig.py exits 3; not recorded with Make)."""
    return {"name": name, "keys": tuple(keys), "vars": dict(variables or {}),
            "env": dict(env or {}), "dry_run": dry_run, "tty": tty, "outside": outside}


ALL, HELLO = tuple(APPS), ("hello-world",)
NOPE = {"RIOT_CONFIG_NOPE": "y"}
SESSIONS = {
    # the files, their timestamps (lazysponge) and the edits of menuconfig
    "main": (ALL, [step("fresh"), step("again"), step("edit", EDIT), step("edit-kept"),
                   step("riot-config", env={"RIOT_CONFIG_THREAD_NAMES": "n"}),
                   step("riot-config-removed")]),
    "dry-run": (ALL, [step("dry-run", (), dry_run=True), step("after-dry-run")]),
    "quiet-0": (HELLO, [step("quiet-0", variables={"QUIET": "0"}),
                        step("quiet-0-again", variables={"QUIET": "0"})]),
    "dry-run-quiet-0": (HELLO, [step("dry-run-quiet-0", (), variables={"QUIET": "0"},
                                     dry_run=True)]),
    "riot-config-cmdline": (HELLO, [step("cmdline", variables={"RIOT_CONFIG_THREAD_NAMES": "y"}),
                                    step("edit-off", EDIT,
                                         variables={"RIOT_CONFIG_THREAD_NAMES": "y"})]),
    # exit 2 as Make
    "config-error": (HELLO, [step("config-error", env=NOPE)]),
    "config-error-existing": (HELLO, [step("fresh"), step("config-error", env=NOPE)]),
    "ignore-errors": (HELLO, [step("ignore-errors", env=NOPE,
                                   variables={"KCONFIG_IGNORE_CONFIG_ERRORS": "1"})]),
    "no-tty": (HELLO, [step("no-tty", (), tty=False)]),
    "menuconfig-fails": (HELLO, [step("menuconfig-fails", (),
                                      variables={"MENUCONFIG": "/bin/false"})]),
}
# environment sessions: recorders in place of genconfig.py and riot_menuconfig.py
ENV_SESSIONS = {
    "env": (ALL, [step("fresh")]),
    "env-vars": (HELLO, [step("quiet-0", variables={"QUIET": "0"},
                              env={"RIOT_CONFIG_THREAD_NAMES": "y", "PORT": "/dev/ttyG2A3"})]),
}
# outside the data: menuconfig.py exits 3 (Make not recorded)
OUTSIDE = {
    "two-riot-config": ({}, {"RIOT_CONFIG_THREAD_NAMES": "y", "RIOT_CONFIG_X": "1"}),
    "config-in-env": ({}, {"CONFIG_THREAD_NAMES": "y"}),
    "kconfig-add-config": ({"KCONFIG_ADD_CONFIG": "/dev/null"}, {}),
    "kconfig-board-config": ({"KCONFIG_BOARD_CONFIG": "/dev/null"}, {}),
    "kconfig-cpu-config": ({"KCONFIG_CPU_CONFIG": "/dev/null"}, {}),
    "should-run-kconfig": ({"SHOULD_RUN_KCONFIG": ""}, {}),
    "merge-sources": ({"MERGE_SOURCES": "/dev/null"}, {}),
    "external-module-kconfigs": ({"EXTERNAL_MODULE_KCONFIGS": "/dev/null"}, {}),
    "external-pkg-kconfigs": ({"EXTERNAL_PKG_KCONFIGS": "/dev/null"}, {}),
    "kconfiglib-missing": ({"BASE_MENUCONFIG": "/nonexistent/menuconfig.py"}, {}),
    "makeflags": ({}, {"MAKEFLAGS": "-j2"}),
    "makefiles": ({}, {"MAKEFILES": "/dev/null"}),
    "pyocd": ({"PROGRAMMER": "pyocd"}, {}),
    "emulate": ({"EMULATE": "1"}, {}),
    "iotlab": ({"IOTLAB_NODE": "m3-1.grenoble.iot-lab.info"}, {}),
    "native64": ({"BOARD": "native64"}, {}),
}


def sessions(app: str, table=None) -> dict:
    return {name: steps for name, (apps, steps) in (table or SESSIONS).items() if app in apps}


def golden_path(app: str) -> str:
    return os.path.join(GOLDEN, f"{app}__{BOARD}.txt")


def title(session: str, s: dict, app_dir: str, what: str) -> str:
    shown = " ".join(shlex.quote(f"{k}={v}") for k, v in s["vars"].items())
    env = " ".join(shlex.quote(f"env:{k}={v}") for k, v in s["env"].items())
    opts = " ".join(w for w in ("-n" if s["dry_run"] else "", "no-tty" if not s["tty"] else "",
                                "keys:" + "".join(s["keys"]).replace("\r", "<CR>").replace(" ", "<SP>")
                                if s["keys"] else "") if w)
    words = " ".join(w for w in (app_dir, f"BOARD={BOARD}", shown, env, opts) if w)
    return f"## {session}/{s['name']}: {what} [{words}]"


# --- running ----------------------------------------------------------------------------
def pty_run(argv: list, env: dict, cwd: str, keys=(), timeout: float = 180.0) -> tuple:
    """Run argv in a pseudo terminal of ROWS x COLS; type the keys one after
    another once the menu is on screen and the output rests. Returns (exit
    status, the bytes written to the terminal)."""
    pid, fd = pty.fork()
    if pid == 0:                                    # child
        try:
            os.chdir(cwd)
            os.execvpe(argv[0], argv, env)
        finally:
            os._exit(127)                            # pylint: disable=protected-access
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
    out, pending, last = b"", list(keys), time.monotonic()
    start = last
    while True:
        ready, _, _ = select.select([fd], [], [], 0.1)
        if ready:
            try:
                data = os.read(fd, 65536)
            except OSError:
                break
            if not data:
                break
            out += data
            last = time.monotonic()
        elif pending and TUI_ON.encode() in out and time.monotonic() - last > 0.4:
            os.write(fd, pending.pop(0).encode())
            last = time.monotonic()
        if time.monotonic() - start > timeout:
            os.kill(pid, signal.SIGKILL)
            break
    os.close(fd)
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status), out


def plain_run(argv: list, env: dict, cwd: str) -> tuple:
    res = subprocess.run(argv, env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    return res.returncode, res.stdout


def screen_text(data: bytes) -> list:
    """The output lines: before and after the menu (the menu is @TUI@),
    without terminal escapes and carriage returns."""
    text = data.decode("utf-8", "replace")
    first, last = text.find(TUI_ON), text.rfind(TUI_OFF)
    if first >= 0 and last >= 0:
        text = text[:first] + "\n@TUI@\n" + text[last + len(TUI_OFF):]
    text = ESCAPES.sub("", text).replace("\r", "")
    return [line for line in text.split("\n") if line.strip()]


class Run:
    """The temporary directory of one session: HOME, BINDIRBASE, BUILD_DIR."""

    def __init__(self, root: str, app_dir: str, tmp: str):
        self.root, self.app_dir, self.tmp = root, app_dir, tmp
        self.home = os.path.join(tmp, "home")
        os.makedirs(self.home, exist_ok=True)
        self.bindirbase = os.path.join(tmp, "bin")
        self.env_log = os.path.join(tmp, "env.log")
        self.generated = os.path.join(self.bindirbase, BOARD, "generated")
        self.pairs = [(root, "@RIOTBASE@"), (self.bindirbase, "@BINDIRBASE@"),
                      (self.home, "@HOME@"), (tmp, "@TMP@")]
        self.before: dict = {}

    def norm(self, text: str) -> str:
        for path, name in sorted(self.pairs, key=lambda p: -len(p[0])):
            text = text.replace(path, name)
        return text

    def env(self, s: dict) -> dict:
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": self.home, "LC_ALL": "C",
               "TMPDIR": self.tmp, "GIT_ALLOW_PROTOCOL": "file",
               "BUILD_DIR": os.path.join(self.tmp, "build"), "G2A_ENV_LOG": self.env_log}
        if s["tty"]:
            env["TERM"] = "xterm"
        env.update(s["env"])
        return env

    def make_argv(self, s: dict) -> list:
        return (["make", "--no-print-directory", "-C", self.app_dir, f"BOARD={BOARD}",
                 f"BINDIRBASE={self.bindirbase}"]
                + [f"{k}={v}" for k, v in s["vars"].items()]
                + (["-n"] if s["dry_run"] else []) + [GOAL])

    def tool_argv(self, s: dict, options=()) -> list:
        return ([sys.executable, CLI, *options, "-C", self.app_dir, f"BOARD={BOARD}",
                 f"BINDIRBASE={self.bindirbase}"]
                + [f"{k}={v}" for k, v in s["vars"].items()]
                + (["-n"] if s["dry_run"] else []))

    def run(self, argv: list, s: dict, env: dict = None) -> tuple:
        """(exit status, normalised output lines)."""
        env = env or self.env(s)
        if s["tty"]:
            status, data = pty_run(argv, env, self.root, s["keys"])
        else:
            status, data = plain_run(argv, env, self.root)
        return status, [self.norm(line) for line in screen_text(data)]

    # -- the generated files -------------------------------------------------------------
    def snapshot(self) -> dict:
        """{relative path: (mtime_ns, normalised content)} of GENERATED_DIR."""
        files = {}
        for directory, _dirs, names in os.walk(self.generated):
            for name in names:
                path = os.path.join(directory, name)
                with open(path, "rb") as file:
                    content = self.norm(file.read().decode("utf-8", "replace"))
                files[os.path.relpath(path, self.generated)] = (os.stat(path).st_mtime_ns,
                                                                 content)
        return files

    def file_lines(self) -> list:
        """The golden form of GENERATED_DIR and of what changed since the
        last call (an unchanged file keeps its timestamp: lazysponge,
        genconfig.py)."""
        now = self.snapshot()
        top = sorted({p.split("/")[0] + ("/" if "/" in p else "") for p in now})
        changed = sorted({p.split("/")[0] + ("/" if "/" in p else "") for p, v in now.items()
                          if self.before.get(p) != v}
                         | {p.split("/")[0] + ("/" if "/" in p else "") for p in self.before
                            if p not in now})
        self.before = now
        lines = [f"files: {' '.join(top) or '-'}", f"changed: {' '.join(changed) or '-'}"]
        for name in SHOWN:
            if name in now:
                lines.append(f"file {name}:")
                lines += [f"  |{line}" for line in now[name][1].split("\n")]
        if "out.config.d" in now:
            lines.append(f"sha256 out.config.d: {digest(now['out.config.d'][1])}")
        deps = sorted((p, c) for p, (_m, c) in now.items() if p.startswith("deps/"))
        if deps:
            lines.append(f"deps: {len(deps)} files, sha256 {digest(json.dumps(deps))}")
        return lines

    def environment_lines(self) -> list:
        """The recorder's log: per program call its arguments and environment."""
        if not os.path.exists(self.env_log):
            return []
        lines = []
        with open(self.env_log, encoding="utf-8") as file:
            for entry in (json.loads(line) for line in file if line.strip()):
                lines.append(self.norm(f"program {entry['prog']} "
                                       + " ".join(f"[{a}]" for a in entry["argv"])))
                lines += [self.norm(f"{k}={json.dumps(v)}") for k, v in sorted(entry["env"].items())]
        os.remove(self.env_log)
        return lines


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- the recorder ---------------------------------------------------------------------------
RECORDER = """#!/usr/bin/env python3
# recorder in place of {name} (golden files of step G2A-3): logs the
# arguments and the environment, then runs the original program
import json, os, sys
with open(os.environ["G2A_ENV_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({{"prog": {name!r}, "argv": sys.argv[1:], "env": dict(os.environ)}}) + "\\n")
os.environ["PYTHONPATH"] = {libdir!r} + os.pathsep + os.environ.get("PYTHONPATH", "")
os.execvp("python3", ["python3", {orig!r}] + sys.argv[1:])
"""


def write_recorder(path: str, name: str, orig: str):
    """The recorder at path, with path's timestamps (out.config depends on
    genconfig.py)."""
    stat = os.stat(path)
    with open(path, "w", encoding="utf-8") as file:
        file.write(RECORDER.format(name=name, libdir=os.path.dirname(path), orig=orig))
    os.chmod(path, 0o755)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))


# --- golden files ------------------------------------------------------------------------
def read_golden(path: str) -> tuple:
    """(header lines, {section title: [lines]})."""
    with open(path, encoding="utf-8") as file:
        lines = file.read().split("\n")
    if "## end" not in lines:
        raise ValueError(f"{path}: no `## end` line")
    lines = lines[:lines.index("## end")]
    first = next(i for i, line in enumerate(lines) if line.startswith("## "))
    head, sections, name, body = lines[:first], {}, None, []
    for line in lines[first:]:
        if line.startswith("## ") and not line.startswith("## exit:"):
            if name:
                sections[name] = body
            name, body = line, []
        else:
            body.append(line)
    if name:
        sections[name] = body
    return head, sections
