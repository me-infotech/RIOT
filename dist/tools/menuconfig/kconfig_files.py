#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""Print the Kconfig files of a configuration as a JSON list (step G2A-3).

  kconfig_files.py <kconfiglib directory> <root Kconfig>

Kconfiglib's API (`Kconfig.kconfig_filenames` of RiotKconfig, as
genconfig.py writes them to out.config.d, absolute) instead of reading
out.config.d, which is Make syntax (decision M4 of 2026-11-22). Run with
the environment and in the directory of genconfig.py: the root Kconfig
sources files named by variables of the environment ($(APPDIR), …).
Exit 1 if Kconfiglib cannot parse the files.
"""

import json
import os
import sys


def main(argv: list) -> int:
    libdir, kconfig = argv
    sys.path.insert(0, libdir)
    # pylint: disable=import-outside-toplevel,import-error
    from riot_kconfig import RiotKconfig
    import kconfiglib
    try:
        kconf = RiotKconfig(kconfig, warn=False)
    except (OSError, kconfiglib.KconfigError) as err:
        print(str(err).strip(), file=sys.stderr)
        return 1
    print(json.dumps([os.path.abspath(path) for path in kconf.kconfig_filenames]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
