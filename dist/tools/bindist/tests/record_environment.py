#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Record the golden file of the environment cases of bindist (step g3-04,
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


def record(root: str, commit: str) -> None:
    lines = R.header(commit)
    lines[0] = "# golden output of GNU Make for the environment cases of bindist (step g3-04)"
    lines[1] = "# generator: dist/tools/bindist/tests/record_environment.py"
    lines.insert(-2, "#   plus the variables of the case in the environment")
    for case in sample.ENV_CASES:
        with tempfile.TemporaryDirectory(prefix="g3-bindist-golden-") as tmp:
            lines += sample.run_case(case, tmp, make_root=root)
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
