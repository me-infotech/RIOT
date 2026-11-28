#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Record the golden file of the environment cases of the flash (step g3-04,
sample.ENV_CASES) from GNU Make, as record_golden.py does for the command
line cases: the variables of the case are in Make's environment.

  git archive <base> | tar -x -C /tmp/base
  record_environment.py --root /tmp/base --commit <base>
"""

import argparse
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# pylint: disable=wrong-import-position
import record_golden as R  # noqa: E402
import sample  # noqa: E402


def record_case(root: str, case: str, tmp: str) -> list:
    environ, variables, jlink_found = sample.ENV_CASES[case]
    app_dir = sample.APPS[sample.ENV_APP]
    bindirbase = os.path.join(tmp, "bin")
    bindir = os.path.join(bindirbase, sample.BOARD)
    dirs = sample.make_stubs(os.path.join(tmp, "stubs"))
    path = sample.stub_path(dirs, jlink_found)
    pairs = [(root, "@RIOTBASE@"), (bindir, "@BINDIR@"), (bindirbase, "@BINDIRBASE@"),
             (os.path.join(tmp, "stubs"), "@STUBS@")]
    out = []
    status, text = R.run(root, app_dir, variables, bindirbase, ["-n", "-o", "all", "flash"],
                         sample.environment(path, **environ))
    out += [sample.env_title(case, "make -n -o all flash"), f"## exit: {status}",
            sample.normalise(text, pairs)]
    sample.fake_image(bindir, app_dir)
    env_log, keep = os.path.join(tmp, "env.log"), os.path.join(tmp, "keep")
    os.makedirs(keep, exist_ok=True)
    with R.Recorders(root, keep, sample.ENV_RECORDED):
        status, text = R.run(root, app_dir, variables, bindirbase, ["-o", "all", "flash"],
                             sample.environment(path, **environ, G3_ENV_LOG=env_log))
    out += [sample.env_title(case, "flasher environment"), f"## exit: {status}",
            sample.normalise(R.read(env_log), pairs)]
    stub_log = os.path.join(tmp, "stub.log")
    status, text = R.run(root, app_dir, variables, bindirbase, ["-o", "all", "flash"],
                         sample.environment(path, **environ, G3_STUB_LOG=stub_log))
    out += [sample.env_title(case, "stub calls"), f"## exit: {status}",
            sample.normalise(R.read(stub_log), pairs)]
    return out


def record(root: str, commit: str) -> None:
    lines = R.header(commit)
    lines[0] = "# golden output of GNU Make for the environment cases of the flash (step g3-04)"
    lines[1] = "# generator: dist/tools/flash/tests/record_environment.py"
    lines[-1] = f"# flasher environment: {' '.join(sample.ENV_RECORDED)}"
    lines.insert(-1, "#   plus the variables of the case in the environment")
    for case in sample.ENV_CASES:
        with tempfile.TemporaryDirectory() as tmp:
            lines += record_case(root, case, tmp)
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
