# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""The cases of step G2A-1 (info-boards-supported without Make), shared by
record_golden.py and the tests.

A case: the application, the environment (besides PATH, HOME, LC_ALL=C,
GIT_ALLOW_PROTOCOL=file), the command line variables, a setup of the file
and what the tool must do: `parity` (same exit status, stdout, stderr and
file as Make) or `3` (exit 3, nothing written; Make's result is recorded as
the reference of the target Make keeps, R3). @TMP@ is a temporary directory;
BINDIRBASE is always below it, so nothing is written into the tree.
"""

from __future__ import annotations

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
RIOTBASE = os.path.normpath(os.path.join(TOOL, "..", "..", ".."))
CLI = os.path.join(TOOL, "info_boards.py")
GOLDEN = os.path.join(HERE, "golden", "info-boards-supported.txt")
GOAL = "info-boards-supported"
MARKER = ".INFO_BOARDS_SUPPORTED"
BOARD = "nrf52840dk"

APPS = {
    "hello-world": "examples/basic/hello-world",
    "gnrc_networking": "examples/networking/gnrc/networking",
    "bindist": "examples/advanced/bindist",
}
HELLO = APPS["hello-world"]
BIN = "@TMP@/bin"
ONE = {"BOARDS": BOARD}


def case(name, app=HELLO, env=None, cmd=None, expect="parity", setup=None, board=True,
         bindirbase=True):
    variables = dict(cmd or {})
    if board:
        variables = {"BOARD": BOARD, **variables}
    if bindirbase:
        variables["BINDIRBASE"] = BIN
    return name, {"app": app, "env": dict(env or {}), "cmd": variables, "expect": expect,
                  "setup": setup}


CASES = dict([
    # BOARDS from the environment: filtered, one line per supported board (I3)
    *[case(f"env-one-{app}", app_dir, env=ONE) for app, app_dir in APPS.items()],
    case("env-duplicate", env={"BOARDS": f"{BOARD} {BOARD}"}),
    case("env-unsupported", env=ONE, cmd={"BOARDS_UNSUPPORTED": BOARD}),
    case("env-not-in-supported", env=ONE, cmd={"BOARDS_SUPPORTED": "native64"}),
    case("env-missing-feature", env=ONE, cmd={"FEATURES_REQUIRED": "periph_eth"}),
    case("env-empty", env={"BOARDS": ""}),
    case("env-board", env={"BOARD": BOARD, "BOARDS": BOARD}, board=False),
    # BOARDS from the command line: not filtered, the whole value per board (I3)
    case("cmd-one", cmd=ONE),
    case("cmd-duplicate", cmd={"BOARDS": f"{BOARD}  {BOARD}"}),
    case("cmd-unsupported", cmd={**ONE, "BOARDS_UNSUPPORTED": BOARD}),
    case("cmd-missing-feature", cmd={**ONE, "FEATURES_REQUIRED": "periph_eth"}),
    case("cmd-empty", cmd={"BOARDS": ""}),
    case("cmd-over-env", env={"BOARDS": "native64"}, cmd=ONE),
    # errors of the configuration: exit 2, the lines before the error stay (I5)
    case("unknown-board", env={"BOARDS": "no-such-board"}),
    case("known-then-unknown", env={"BOARDS": f"{BOARD} no-such-board"}),
    # the file (I5): rm -rf, mkdir -p, touch; BINDIRBASE ?= $(APPDIR)/bin
    case("stale-file", env=ONE, setup="stale-file"),
    case("directory-in-the-way", env=ONE, setup="directory"),
    case("appdir", env=ONE, cmd={"APPDIR": "@TMP@/app"}, bindirbase=False),
    # the locale of sort (I4)
    case("utf8-locale", env={**ONE, "LC_ALL": "en_US.UTF-8"}),
    # board aliases (D1): the default BOARD=native of the application is
    # native64, Make's message on stderr, BOARDS_(UN)SUPPORTED get native64
    case("alias-default-board", env=ONE, board=False),
    case("alias-default-board-cmd", cmd=ONE, board=False),
    case("alias-unsupported", env={"BOARDS": f"{BOARD} native64", "BOARDS_UNSUPPORTED": "native"},
         board=False),
    case("alias-deprecated", env=ONE, cmd={"BOARD": "feather-nrf52840"}, board=False),
    # outside the data: exit 3 (I1, I2), Make keeps the target (R3)
    case("env-without-data", env={"BOARDS": f"{BOARD} native64"}, expect="3"),
    case("cmd-without-data", cmd={"BOARDS": f"{BOARD} native64"}, expect="3"),
    case("all-boards", expect="3"),
    case("alias-candidate", env={"BOARDS": "native"}, expect="3"),
    case("alias-supported", env={"BOARDS": BOARD, "BOARDS_SUPPORTED": f"native {BOARD}"},
         board=False),
    # with the alias native64 is supported, so it is a candidate (without data)
    case("alias-supported-native64", env={"BOARDS": f"{BOARD} native64",
                                          "BOARDS_SUPPORTED": f"native {BOARD}"},
         board=False, expect="3"),
])

# exit 3 without a reference of Make (the cause is what Make cannot be
# followed in): the tool only
TOOL_ONLY_3 = {
    "makeflags": ({"MAKEFLAGS": "-k", **ONE}, {}),
    "mflags": ({"MFLAGS": "-k", **ONE}, {}),
    "makefiles": ({"MAKEFILES": "/dev/null", **ONE}, {}),
    "boardsdirs": (ONE, {"BOARDSDIRS": "@RIOTBASE@/boards"}),
    "external-board-dirs": (ONE, {"EXTERNAL_BOARD_DIRS": "@TMP@/ext"}),
    "dependency-debug": (ONE, {"DEPENDENCY_DEBUG": "1"}),
}


def environment(tmp: str, extra: dict) -> dict:
    """Nothing but PATH, HOME, the C locale and no network for git."""
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.path.join(tmp, "home"),
           "LC_ALL": "C", "GIT_ALLOW_PROTOCOL": "file"}
    env.update({k: resolve(v, tmp) for k, v in extra.items()})
    return env


def resolve(value: str, tmp: str, root: str = RIOTBASE) -> str:
    return value.replace("@TMP@", tmp).replace("@RIOTBASE@", root)


def variables(c: dict, tmp: str, root: str = RIOTBASE) -> list:
    return [f"{k}={resolve(v, tmp, root)}" for k, v in c["cmd"].items()]


def marker(c: dict, tmp: str) -> str:
    base = c["cmd"].get("BINDIRBASE") or (c["cmd"]["APPDIR"] + "/bin")
    return os.path.join(resolve(base, tmp), MARKER)


def prepare(c: dict, tmp: str):
    os.makedirs(os.path.join(tmp, "home"), exist_ok=True)
    path = marker(c, tmp)
    if c["setup"] == "stale-file":
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write("stale \n")
    elif c["setup"] == "directory":
        os.makedirs(os.path.join(path, "inside"))


def file_state(c: dict, tmp: str) -> list:
    """The file afterwards: `absent`, `directory` or its lines (`|` marks the
    end of each line, so the trailing blank is visible)."""
    path = marker(c, tmp)
    if os.path.isdir(path):
        return ["directory"]
    if not os.path.exists(path):
        return ["absent"]
    with open(path, encoding="utf-8") as file:
        return [line + "|" for line in file.read().split("\n")[:-1]] or ["empty"]


MAKE_ERROR = re.compile(r"^make(\[\d+\])?: \*\*\* ")


def normalize(text: str, tmp: str, root: str) -> str:
    return text.replace(tmp, "@TMP@").replace(root, "@RIOTBASE@")


def golden() -> dict:
    """name -> {"exit": int, "stdout": [...], "stderr": [...], "file": [...]}."""
    entries, current, part = {}, None, None
    with open(GOLDEN, encoding="utf-8") as file:
        for line in file.read().split("\n"):
            if line.startswith("## case: "):
                current = entries.setdefault(line[9:], {"stdout": [], "stderr": [],
                                                        "file": []})
            elif line.startswith("## exit: "):
                current["exit"] = int(line[9:])
            elif line in ("## stdout:", "## stderr:", "## file:"):
                part = line[3:-1]
            elif line.startswith("## ") or line == "## end":
                part = None
            elif current is not None and part:
                current[part].append(line)
    return entries
