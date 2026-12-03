# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""A host-independent PATH for the migration unit tests.

The tests compare Make with its replacement and with golden files recorded
on a host without board tools. Make probes the host (`command -v
arm-none-eabi-gcc`, compiler options of the toolchain, `pyserial-miniterm`
before `miniterm`, ...), so a cross toolchain, a debugger or a serial
terminal installed on the host would change what Make does. The tests
therefore run with this PATH: the system directories /usr/local/bin,
/usr/bin and /bin, mirrored by symbolic links without the board tools
(BOARD_TOOLS), so the tests give the same result with and without them.

The mirror lies under a temporary root that keeps the directory names
(<root>/usr/bin/objcopy -> /usr/bin/objcopy); unmirror() removes the root
from a text, so a path Make found on PATH reads as on the host.

Make also searches host directories outside PATH: newlib's headers in
NEWLIB_INCLUDE_PATTERNS (/usr/arm-none-eabi/include, ...). make_variables()
points these searches into the mirror root, where nothing matches, as on a
host without the toolchain.

  import hostenv
  env = {"PATH": hostenv.system_path(stub_dir), ...}
  env.update(hostenv.make_variables())
  text = hostenv.unmirror(output)
"""

import atexit
import fnmatch
import os
import shutil
import tempfile

SYSTEM_DIRS = ("/usr/local/bin", "/usr/bin", "/bin")
# board tools: cross toolchains, debuggers, flashers and serial terminals
BOARD_TOOLS = (
    "*-none-eabi-*", "*-elf-*", "*-unknown-elf-*", "avr-*", "msp430-*", "xtensa-*",
    "riscv*-*", "gdb-multiarch", "openocd", "JLink*", "pyocd", "edbg", "bossac*",
    "avrdude", "dfu-util", "st-flash", "nrfjprog", "esptool*", "uniflash*",
    "picocom", "socat", "socat1", "miniterm", "miniterm.py", "pyserial-miniterm",
    "pyserial-ports",
)

# makefiles/libc/newlib.mk
NEWLIB_INCLUDE_PATTERNS = (
    "/etc/alternatives/gcc-$(TARGET_ARCH)-include",
    "/usr/$(TARGET_ARCH)/include",
    "/usr/local/opt/$(TARGET_ARCH)*/$(TARGET_ARCH)/include",
    "/usr/local/opt/gcc-*/$(TARGET_ARCH)/include",
)

_ROOT = []


def is_board_tool(name: str) -> bool:
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in BOARD_TOOLS)


def mirror_root() -> str:
    """The root of the mirror (created once per process, removed at exit)."""
    if not _ROOT:
        root = tempfile.mkdtemp(prefix="riot-hostenv-")
        atexit.register(shutil.rmtree, root, True)
        for directory in SYSTEM_DIRS:
            target = root + directory
            os.makedirs(target, exist_ok=True)
            if not os.path.isdir(directory):
                continue
            for name in sorted(os.listdir(directory)):
                if not is_board_tool(name):
                    os.symlink(os.path.join(directory, name), os.path.join(target, name))
        _ROOT.append(root)
    return _ROOT[0]


def system_dirs() -> list:
    return [mirror_root() + directory for directory in SYSTEM_DIRS]


def system_path(*first: str) -> str:
    """PATH: the directories `first` (stubs), then the mirrored system."""
    return os.pathsep.join([*first, *system_dirs()])


def make_variables() -> dict:
    """Environment variables for Make: its searches of host directories
    outside PATH, inside the mirror root."""
    root = mirror_root()
    return {"NEWLIB_INCLUDE_PATTERNS": " ".join(root + p for p in NEWLIB_INCLUDE_PATTERNS)}


def unmirror(text: str) -> str:
    """The text with the mirror's paths as the host paths they stand for."""
    return text.replace(mirror_root() + "/", "/") if _ROOT else text
