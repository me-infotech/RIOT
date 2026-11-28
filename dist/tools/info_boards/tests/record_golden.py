#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Record golden/info-boards-supported.txt: `make info-boards-supported` for
every case of sample.py (exit status, stdout, stderr, the file
$(BINDIRBASE)/.INFO_BOARDS_SUPPORTED afterwards).

Record on an unchanged tree of the base commit, never in the working tree,
one Make at a time:

  git archive <base> | tar -x -C <dir>
  record_golden.py --root <dir> --commit <base>

BINDIRBASE (or APPDIR) points into a temporary directory, so Make writes
nothing into the tree; HOME is temporary and GIT_ALLOW_PROTOCOL=file, so
nothing can be downloaded.
"""

import argparse
import datetime
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sample  # noqa: E402  pylint: disable=wrong-import-position


def first_line(argv: list) -> str:
    res = subprocess.run(argv, capture_output=True, text=True, check=False)
    return (res.stdout.splitlines() or ["?"])[0]


def quoted(value: str) -> str:
    return f"'{value}'" if (" " in value or not value) else value


def command(c: dict) -> str:
    env = " ".join(f"{k}={quoted(v)}" for k, v in c["env"].items())
    cmd = " ".join(f"{k}={quoted(v)}" for k, v in c["cmd"].items())
    return (f"{env + ' ' if env else ''}make --no-print-directory -C {c['app']} "
            f"{sample.GOAL}{' ' + cmd if cmd else ''}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    root = os.path.abspath(args.root)
    lines = ["# golden output of GNU Make for the parity tests of step G2A-1 "
             "(info-boards-supported without Make)",
             "# generator: dist/tools/info_boards/tests/record_golden.py",
             f"# commit: {args.commit} (git archive, unchanged)",
             f"# date: {datetime.date.today().isoformat()}",
             f"# make: {first_line(['make', '--version'])}",
             f"# sort: {first_line(['sort', '--version'])}",
             "# environment: env -i PATH HOME LC_ALL=C GIT_ALLOW_PROTOCOL=file and the case's;",
             "#   @TMP@ a temporary directory (HOME, BINDIRBASE); lines end with `|`;",
             "#   file: the file $(BINDIRBASE)/.INFO_BOARDS_SUPPORTED afterwards",
             "# expect: parity (the tool as Make) or 3 (the tool exits 3; Make's result is",
             "#   the reference of the target Make keeps)"]
    for name, c in sample.CASES.items():
        with tempfile.TemporaryDirectory(prefix="g2a-golden-") as tmp:
            sample.prepare(c, tmp)
            argv = (["make", "--no-print-directory", "-C", c["app"], sample.GOAL]
                    + sample.variables(c, tmp, root))
            res = subprocess.run(argv, cwd=root, env=sample.environment(tmp, c["env"]),
                                 capture_output=True, text=True, check=False,
                                 stdin=subprocess.DEVNULL)
            lines += [f"## case: {name}", f"## command: {command(c)}",
                      f"## expect: {c['expect']}", f"## exit: {res.returncode}", "## stdout:"]
            lines += [sample.normalize(line, tmp, root) + "|"
                      for line in res.stdout.split("\n")[:-1]]
            lines += ["## stderr:"]
            lines += [sample.normalize(line, tmp, root) + "|"
                      for line in res.stderr.split("\n")[:-1]]
            lines += ["## file:"] + sample.file_state(c, tmp)
    lines.append("## end")
    os.makedirs(os.path.dirname(sample.GOLDEN), exist_ok=True)
    with open(sample.GOLDEN, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")
    print(f"wrote {os.path.relpath(sample.GOLDEN, sample.RIOTBASE)} ({len(sample.CASES)} cases)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
