#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Record the golden files of the environment cases of clean and distclean
(step g3-04: sample.ENV_CASES here, dsample.ENV_CASES of
dist/tools/distclean/tests) from GNU Make: `make -n <goal>` with the
variables of the case in Make's environment.

  git clone -q --shared --no-checkout <repository> /tmp/base
  git -C /tmp/base checkout -q <base>
  record_environment.py --root /tmp/base --commit <base>
"""

import argparse
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "distclean", "tests"))
# pylint: disable=wrong-import-position
import dsample  # noqa: E402
import record_golden as R  # noqa: E402
import sample  # noqa: E402


def record(root: str, commit: str) -> None:
    for cases, path in ((sample.ENV_CASES, sample.env_golden_path()),
                        (dsample.ENV_CASES, sample.env_golden_path(dsample.GOLDEN))):
        lines = R.header(commit)[:6]
        lines[0] = "# golden output of GNU Make for the environment cases of " + \
            ("distclean" if cases is dsample.ENV_CASES else "clean") + " (step g3-04)"
        lines[1] = "# generator: dist/tools/clean/tests/record_environment.py"
        lines.append("#   plus the variables of the case in the environment")
        for case in cases:
            with tempfile.TemporaryDirectory(prefix="g2c-env-golden-") as tmp:
                status, out = sample.env_dry_case(case, tmp, make_root=root, cases=cases)
            lines += [sample.env_dry_title(case, cases), f"## exit: {status}"] + out
        with open(path, "w", encoding="utf-8") as file:
            file.write("\n".join(lines + ["## end"]) + "\n")
        print(f"wrote {os.path.relpath(path, sample.RIOTBASE)}")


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
