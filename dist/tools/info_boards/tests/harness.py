# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Run the tool (or live Make) for one case of sample.py in a temporary
directory, normalised like the golden file."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

import sample


class Run:
    """One run: exit status, stdout/stderr lines (ending with `|`), the file."""

    def __init__(self, c: dict, argv_of, root: str = sample.RIOTBASE, env=None, setup=None):
        with tempfile.TemporaryDirectory(prefix="g2a-info-boards-") as tmp:
            sample.prepare(c, tmp)
            if setup:
                setup(tmp)
            res = subprocess.run(argv_of(c, tmp), cwd=root,
                                 env=sample.environment(tmp, {**c["env"], **(env or {})}),
                                 capture_output=True, text=True, check=False,
                                 stdin=subprocess.DEVNULL)
            self.exit = res.returncode
            self.stdout = [sample.normalize(line, tmp, root) + "|"
                           for line in res.stdout.split("\n")[:-1]]
            self.stderr = [sample.normalize(line, tmp, root) + "|"
                           for line in res.stderr.split("\n")[:-1]]
            self.file = sample.file_state(c, tmp)
            self.tmp_entries = sorted(os.listdir(tmp))


def tool_argv(c: dict, tmp: str) -> list:
    return [sys.executable, sample.CLI, sample.GOAL, "-C", c["app"]] + sample.variables(c, tmp)


def make_argv(c: dict, tmp: str) -> list:
    return (["make", "--no-print-directory", "-C", c["app"], sample.GOAL]
            + sample.variables(c, tmp))


def tool(c: dict, **kw) -> Run:
    return Run(c, tool_argv, **kw)


def make(c: dict, **kw) -> Run:
    return Run(c, make_argv, **kw)
