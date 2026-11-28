#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Record golden/environment.txt: `make info-*` with Make variables in the
environment (decision 5 of correction g3-04, aligned with step G2A-1), the
reference of test_environment.py.

Record on an unchanged tree of the base commit, never in the working tree:

  git archive <base> | tar -x -C <dir>
  record_environment.py --root <dir> --commit <base>
"""

import argparse
import datetime
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDEN = os.path.join(HERE, "golden", "environment.txt")
APP = "examples/basic/hello-world"

# name: (environment, command line, target)
CASES = {
    "board-from-environment": ({"BOARD": "nrf52840dk"}, {}, "info-modules"),
    "cpu-board-from-environment": ({"BOARD": "nrf52840dk"}, {}, "info-cpu"),
    "command-line-wins": ({"BOARD": "native64"}, {"BOARD": "nrf52840dk"}, "info-cpu"),
    "environment-appended": ({"BOARD": "nrf52840dk", "USEMODULE": "ztimer_msec"}, {},
                             "info-modules"),
    "conditional-keeps-environment": ({"BOARD": "nrf52840dk", "DEVELHELP": "0"}, {},
                                      "info-debug-variable-DEVELHELP"),
}


def argv(c) -> list:
    _, cmd, target = c
    return (["make", "--no-print-directory", "-C", APP, target]
            + [f"{k}={v}" for k, v in cmd.items()])


def environment(tmp: str, extra: dict) -> dict:
    return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp, "LC_ALL": "C",
            "GIT_ALLOW_PROTOCOL": "file", **extra}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    root = os.path.abspath(args.root)
    make = subprocess.run(["make", "--version"], capture_output=True, text=True, check=False)
    lines = ["# golden output of GNU Make for the environment tests of the resolver CLI",
             "# generator: dist/tools/resolver/tests/record_environment.py",
             f"# commit: {args.commit} (git archive, unchanged)",
             f"# date: {datetime.date.today().isoformat()}",
             f"# make: {make.stdout.splitlines()[0]}",
             "# environment: env -i PATH HOME LC_ALL=C GIT_ALLOW_PROTOCOL=file and the case's;",
             "#   stdout only"]
    for name, c in CASES.items():
        with tempfile.TemporaryDirectory(prefix="g2a-env-") as tmp:
            res = subprocess.run(argv(c), cwd=root, env=environment(tmp, c[0]),
                                 capture_output=True, text=True, check=False,
                                 stdin=subprocess.DEVNULL)
        lines += [f"## case: {name}", f"## exit: {res.returncode}"]
        lines += res.stdout.replace(root, "@RIOTBASE@").splitlines()
    lines.append("## end")
    with open(GOLDEN, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")
    print(f"wrote {os.path.relpath(GOLDEN)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
