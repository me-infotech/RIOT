#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Record the golden files of step G2A-3 from GNU Make (see sample.py).

Run on an unchanged tree of the base commit with Kconfiglib copied in
(dist/tools/kconfiglib/kconfiglib.py and menuconfig.py, git-ignored; never
downloaded), one Make at a time:

  git archive <base> | tar -x -C <dir>
  cp <kconfiglib.py> <menuconfig.py> <dir>/dist/tools/kconfiglib/
  record_golden.py --root <dir> --commit <base>

The tree is changed only while the environment sessions run: genconfig.py
and riot_menuconfig.py are replaced by a recorder (with their timestamps)
that logs and runs the original, and restored afterwards (checked by
SHA-256). Nothing is built or downloaded.
"""

import argparse
import datetime
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sample as S  # noqa: E402  pylint: disable=wrong-import-position


def first_line(argv: list) -> str:
    try:
        res = subprocess.run(argv, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return "not installed"
    return (res.stdout.splitlines() or ["not installed"])[0]


def sha256(path: str) -> str:
    with open(path, "rb") as file:
        return hashlib.sha256(file.read()).hexdigest()


def header(commit: str, root: str) -> list:
    lib = os.path.join(root, "dist", "tools", "kconfiglib")
    return [
        "# golden output of GNU Make for the parity tests of step G2A-3 (menuconfig without Make)",
        "# generator: dist/tools/menuconfig/tests/record_golden.py",
        f"# commit: {commit} (git archive; genconfig.py and riot_menuconfig.py replaced "
        "only for the environment sessions)",
        f"# date: {datetime.date.today().isoformat()}",
        f"# make: {first_line(['make', '--version'])}",
        f"# python: {sys.version.split()[0]}",
        f"# kconfiglib.py sha256 {sha256(os.path.join(lib, 'kconfiglib.py'))}",
        f"# menuconfig.py sha256 {sha256(os.path.join(lib, 'menuconfig.py'))}",
        "# environment: env -i PATH HOME LC_ALL=C TMPDIR GIT_ALLOW_PROTOCOL=file BUILD_DIR "
        "G2A_ENV_LOG [TERM=xterm]; pseudo terminal 24x80;",
        "#   output as written to the terminal, the menu as @TUI@; BINDIRBASE outside the tree",
    ]


class Recorders:
    """genconfig.py and riot_menuconfig.py of the tree replaced by the
    recorder, restored on exit."""

    def __init__(self, root: str, keep: str):
        self.root, self.keep, self.sums = root, keep, {}
        self.lib = os.path.join(root, "dist", "tools", "kconfiglib")

    def __enter__(self):
        for name in S.RECORDED:
            path = os.path.join(self.lib, name)
            self.sums[name] = sha256(path)
            shutil.copy2(path, os.path.join(self.keep, name))
            S.write_recorder(path, name, os.path.join(self.keep, name))
        return self

    def __exit__(self, *exc):
        for name in S.RECORDED:
            path = os.path.join(self.lib, name)
            shutil.copy2(os.path.join(self.keep, name), path)
            if sha256(path) != self.sums[name]:
                raise RuntimeError(f"{name} was not restored")


def record_session(root: str, session: str, steps: list, app_dir: str, environment: bool) -> list:
    lines = []
    with tempfile.TemporaryDirectory(prefix="g2a-menuconfig-") as tmp:
        run = S.Run(root, app_dir, tmp)
        for s in steps:
            if environment:
                keep = os.path.join(tmp, "keep")
                os.makedirs(keep, exist_ok=True)
                with Recorders(root, keep):
                    status, _out = run.run(run.make_argv(s), s)
                lines += [S.title(session, s, app_dir, "environment"), f"## exit: {status}"]
                lines += run.environment_lines()
                continue
            status, out = run.run(run.make_argv(s), s)
            lines += [S.title(session, s, app_dir, S.GOAL), f"## exit: {status}"]
            lines += [f"out: {line}" for line in out] + run.file_lines()
    return lines


def record(root: str, commit: str) -> None:
    os.makedirs(S.GOLDEN, exist_ok=True)
    for app, app_dir in S.APPS.items():
        lines = header(commit, root)
        for session, steps in S.sessions(app).items():
            lines += record_session(root, session, steps, app_dir, False)
        for session, steps in S.sessions(app, S.ENV_SESSIONS).items():
            lines += record_session(root, session, steps, app_dir, True)
        with open(S.golden_path(app), "w", encoding="utf-8") as file:
            file.write("\n".join(lines + ["## end"]) + "\n")
        print(f"wrote {os.path.relpath(S.golden_path(app), S.RIOTBASE)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    record(os.path.abspath(args.root), args.commit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
