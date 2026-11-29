#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Record the golden files of step G2A-2 from GNU Make (see reset_sample.py).

Run on an unchanged tree of the base commit, one Make at a time:

  git archive <base> | tar -x -C <dir>
  record_golden.py --root <dir> --commit <base>

The tree is changed only while the reset environment is recorded: the
scripts of reset_sample.SCRIPTS are replaced by a recorder and restored
afterwards (checked by SHA-256). No board is needed: the stub tools stand for
JLinkExe, openocd and pipx; nothing is built or downloaded.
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
import reset_sample as S  # noqa: E402  pylint: disable=wrong-import-position


def first_line(argv: list) -> str:
    try:
        res = subprocess.run(argv, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return "not installed"
    return (res.stdout.splitlines() or ["not installed"])[0]


def header(commit: str) -> list:
    return [
        "# golden output of GNU Make for the parity tests of step G2A-2 (reset without Make)",
        "# generator: dist/tools/reset/tests/record_golden.py",
        f"# commit: {commit} (git archive; reset scripts replaced only for the environment)",
        f"# date: {datetime.date.today().isoformat()}",
        f"# make: {first_line(['make', '--version'])}",
        "# stubs: JLinkExe (DLL version V7.94e), openocd, pipx (reset_sample.STUB); "
        f"ttys.py -> '{S.TS.TTY_ANSWER}'; USER={S.TS.USER}",
        "# environment: env -i PATH HOME LC_ALL=C USER TMPDIR GIT_ALLOW_PROTOCOL=file "
        "BUILD_DIR G2A_* (PATH: stub directories first);",
        "#   stdout and stderr merged, `make: ***` lines left out; BINDIRBASE outside the tree",
        f"# reset environment: {' '.join(S.RESET_READS)}",
    ]


def sha256(path: str) -> str:
    with open(path, "rb") as file:
        return hashlib.sha256(file.read()).hexdigest()


class Recorders:
    """The reset scripts of the tree replaced by the recorder, restored on exit."""

    def __init__(self, root: str, keep: str):
        self.root, self.keep, self.sums = root, keep, {}

    def __enter__(self):
        for rel in S.SCRIPTS:
            path = os.path.join(self.root, rel)
            self.sums[rel] = sha256(path)
            shutil.copy2(path, os.path.join(self.keep, rel.replace("/", "_")))
            S.TS.write_executable(path, S.RECORDER.format(name=rel,
                                                          names=" ".join(S.RESET_READS)))
        return self

    def __exit__(self, *exc):
        for rel in S.SCRIPTS:
            path = os.path.join(self.root, rel)
            shutil.copy2(os.path.join(self.keep, rel.replace("/", "_")), path)
            if sha256(path) != self.sums[rel]:
                raise RuntimeError(f"{rel} was not restored")


def record_case(root, name, app_dir, c, tmp) -> list:
    run = S.Run(root, app_dir, c, tmp)
    status, out, err = run.capture(run.make_argv(["-n", S.GOAL]))
    lines = [S.title(name, app_dir, c, f"make -n {S.GOAL}"), f"## exit: {status}",
             run.norm((out + err).rstrip("\n"))]
    if not S.runs(c):
        return lines
    keep = os.path.join(tmp, "keep")
    os.makedirs(keep)
    run.clear()
    with Recorders(root, keep):
        status, _out, _err = run.capture(run.make_argv([S.GOAL]))
    lines += [S.title(name, app_dir, c, "reset environment"), f"## exit: {status}"]
    lines += run.environment_lines()
    status, out, stubs = run.run(run.make_argv([S.GOAL]))
    return lines + [S.title(name, app_dir, c, "run"), f"## exit: {status}"] + out + stubs


def record(root: str, commit: str) -> None:
    os.makedirs(S.GOLDEN, exist_ok=True)
    for app, app_dir in S.APPS.items():
        lines = header(commit)
        for name, c in S.cases(app).items():
            if not c["record"]:
                continue
            with tempfile.TemporaryDirectory(prefix="g2a-reset-") as tmp:
                lines += record_case(root, name, app_dir, c, tmp)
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
