#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Record the golden file of the environment cases of the build (step
g3-04, sample.ENV_CASES) from GNU Make.

Run once on an unchanged tree of the base commit, one Make at a time:

  git archive <base> | tar -x -C /tmp/base
  record_environment.py --root /tmp/base --commit <base>

Per case Make runs with the variables of the case in its environment (and
on the command line), BUILD_DIR and BINDIRBASE outside the tree and the
packages stood in by empty files (test_parity.stand_in_packages, offline):
first riotbuild.h, then `make -n -k`. The file holds Make's exit status, the
number of objects, the digest of the normalised commands
(makeparity.digest) and the compile command of the application's objects.
"""

import argparse
import datetime
import os
import shlex
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
# pylint: disable=wrong-import-position
import makeparity as M  # noqa: E402
import record_golden  # noqa: E402
import sample  # noqa: E402
import test_parity  # noqa: E402


def body(cmds: dict, app: str) -> list:
    out = [f"objects {len(cmds['compile'])}", f"digest {M.digest(cmds)}"]
    name = os.path.basename(sample.APPS[app])
    for obj in sorted(cmds["compile"]):
        if f"/application_{name}/" in obj:
            out.append(f"compile {obj}: {shlex.join(cmds['compile'][obj])}")
    return out


def record(root: str, commit: str) -> None:
    lines = [
        "# golden output of GNU Make for the environment cases of the build (step g3-04)",
        "# generator: dist/tools/cmake_gen/tests/record_environment.py",
        f"# commit: {commit} (git archive, unchanged)",
        f"# date: {datetime.date.today().isoformat()}",
        f"# make: {record_golden.first_line(['make', '--version'])}",
        f"# arm-none-eabi-gcc: {record_golden.first_line(['arm-none-eabi-gcc', '--version'])}",
        "# environment: env -i PATH HOME LC_ALL=C plus the case's variables; packages",
        "#   stood in by empty files; BUILD_DIR and BINDIRBASE outside the tree",
    ]
    for case, (app, environ, variables) in sample.ENV_CASES.items():
        app_dir = sample.APPS[app]
        with tempfile.TemporaryDirectory() as tmp:
            build_dir, bindirbase = os.path.join(tmp, "build"), os.path.join(tmp, "bin")
            bindir = os.path.join(bindirbase, sample.BOARD)
            test_parity.stand_in_packages(test_parity.plan_of(app, build_dir, bindir))
            extra = [f"BUILD_DIR={build_dir}", f"BINDIRBASE={bindirbase}"] + \
                [f"{k}={v}" for k, v in variables.items()]
            env = dict(sample.environment(), **environ)
            header = os.path.join(bindir, "riotbuild", "riotbuild.h")
            for goals in ([header], ["-n", "-k"]):
                res = subprocess.run(sample.make_argv(app_dir, extra + goals), cwd=root,
                                     env=env, capture_output=True, text=True, check=False)
            mapping = {bindir: "@BINDIR@", build_dir: "@BUILD_DIR@", root: "@RIOTBASE@"}
            cmds = M.make_commands(res.stdout + res.stderr, mapping, sample.CC, sample.CC)
        lines += [sample.env_title(case), f"## exit: {res.returncode}"] + body(cmds, app)
    with open(sample.env_golden_path(), "w", encoding="utf-8") as file:
        file.write("\n".join(lines + ["## end"]) + "\n")
    print(f"wrote {os.path.relpath(sample.env_golden_path(), sample.RIOTBASE)}")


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
