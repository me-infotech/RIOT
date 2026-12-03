#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""T1-T6: how `menuconfig` moves out of Make.

T1 (R4) `just menuconfig <app> <board> [VAR=VALUE…]` runs menuconfig.py
   (the parameters of `just flash`), public
T2 (R3) Make keeps menuconfig for everything outside the data: the rule
   and the recipes of makefiles/kconfig.mk are the base's text; its fixed
   values and those of makefiles/tools/kconfiglib.inc.mk are build data
   (decision A1, the header text with schema 5 `lines`), the two Make
   files include the generated adapters where the values were
T3 (R3) live Make of this tree gives the golden output of the base
   (sessions main and dry-run of hello-world): the shared modules changed by
   this step (the kconfig.mk hook of the resolver pipeline, term.py) do not
   change Make
T4 (R4) the callers are not switched: the guides still say `make
   menuconfig`; `just menuconfig` is named only by this step's files
T5 the register lists step g2a-03-menuconfig: group 2A, target menuconfig,
   no hardware, and Kconfiglib as a pinned clone (M8): the commit and URL of
   dist/tools/kconfiglib/Makefile, the SHA-256 of the local files
T6 the build without Make does not read out.config (limit of M3: a check in
   `just build` is a separate step): no module of dist/tools/cmake_gen names
   out.config or autoconf.h
"""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import unittest

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# pylint: disable=wrong-import-position
import sample as S  # noqa: E402
import test_parity as TP  # noqa: E402

JUST = shutil.which("just")
MAKE = shutil.which("make")
RULE = ("menuconfig: $(MENUCONFIG) $(KCONFIG_OUT_CONFIG)\n"
        "\t$(Q)KCONFIG_CONFIG=$(KCONFIG_OUT_CONFIG) $(MENUCONFIG) $(KCONFIG)\n"
        "\t$(MAKE) $(KCONFIG_GENERATED_AUTOCONF_HEADER_C)\n")


def just_json() -> dict:
    res = subprocess.run([JUST, "--justfile", os.path.join(S.RIOTBASE, "justfile"), "--dump",
                          "--dump-format", "json"], capture_output=True, text=True, check=True)
    return yaml.safe_load(res.stdout)["recipes"]


@unittest.skipIf(JUST is None, "just is not installed")
class JustTest(unittest.TestCase):
    """T1."""

    def test_recipe(self):
        res = subprocess.run([JUST, "--justfile", os.path.join(S.RIOTBASE, "justfile"),
                              "--dry-run", "menuconfig", "examples/basic/hello-world",
                              "nrf52840dk", "QUIET=0"], cwd=S.RIOTBASE, capture_output=True,
                             text=True, check=True)
        self.assertEqual(res.stderr.strip(),
                         "./dist/tools/menuconfig/menuconfig.py -C 'examples/basic/hello-world' "
                         "BOARD='nrf52840dk' QUIET=0")

    def test_same_parameters_as_flash(self):
        recipes = just_json()
        names = lambda r: [p["name"] for p in recipes[r]["parameters"]]  # noqa: E731
        self.assertEqual(names("menuconfig"), names("flash"))
        self.assertFalse(recipes["menuconfig"]["private"])


def base_text(path: str):
    res = subprocess.run(["git", "-C", S.RIOTBASE, "show", f"{TP.BASE}:{path}"],
                         capture_output=True, text=True, check=False)
    return res.stdout if res.returncode == 0 else None


class MakeKeepsMenuconfigTest(unittest.TestCase):
    """T2."""

    def text(self, rel):
        with open(os.path.join(S.RIOTBASE, rel), encoding="utf-8") as file:
            return file.read()

    def test_rule_and_recipes_unchanged(self):
        text = self.text("makefiles/kconfig.mk")
        self.assertEqual(text.count(RULE), 1)
        base = base_text("makefiles/kconfig.mk")
        if base is None:                                # not a git checkout with the base
            return
        # from MERGE_SOURCES on the text of the base, but for the include of
        # the section flags in place of `CFLAGS += -imacros …`
        mark = "# Add configurations to merge"
        restored = text[text.index(mark):].replace(FLAGS_INCLUDE, FLAGS_BASE)
        self.assertEqual(restored, base[base.index(mark):])
        for rel in ("dist/tools/kconfiglib/Makefile", "Makefile.include"):
            with self.subTest(file=rel):
                self.assertEqual(base_text(rel), self.text(rel))

    def test_owners_include_the_adapters(self):
        kconfig = self.text("makefiles/kconfig.mk")
        self.assertIn("RIOT_BUILD_SECTION := values\ninclude $(RIOTMAKE)/kconfig.build.mk\n",
                      kconfig)
        self.assertIn(FLAGS_INCLUDE, kconfig)
        self.assertLess(kconfig.index("kconfig.build.mk"), kconfig.index("kconfiglib.inc.mk"))
        lib = self.text("makefiles/tools/kconfiglib.inc.mk")
        self.assertIn("include $(RIOTMAKE)/tools/kconfiglib.build.mk\n", lib)
        self.assertIn("$(BASE_MENUCONFIG):", lib)                  # the download stays
        for rel in ("makefiles/kconfig.build.mk", "makefiles/tools/kconfiglib.build.mk"):
            self.assertTrue(self.text(rel).startswith("# Generated from "))

    def test_header_text_is_data(self):
        """The header text of autoconf.h (a value with a final newline) is
        data (schema 5 `lines`); Make reads it as `define` from the adapter."""
        self.assertNotIn("KCONFIG_AUTOHEADER_HEADER", self.text("makefiles/kconfig.mk"))
        self.assertIn("  define KCONFIG_AUTOHEADER_HEADER\n$(if $(filter MINGW% CYGWIN% "
                      "MSYS%,$(OS)),/)/* RIOT Configuration File */\n\n  endef\n"
                      "  export KCONFIG_AUTOHEADER_HEADER\n",
                      self.text("makefiles/kconfig.build.mk"))


FLAGS_INCLUDE = ("# Include configuration header when building (build data, section flags)\n"
                 "RIOT_BUILD_SECTION := flags\ninclude $(RIOTMAKE)/kconfig.build.mk\n")
FLAGS_BASE = ("# Include configuration header when building\n"
              "CFLAGS += -imacros '$(KCONFIG_GENERATED_AUTOCONF_HEADER_C)'\n")


def make(run, s):
    return run.make_argv(s)


@unittest.skipIf(MAKE is None, "GNU Make is not installed")
@unittest.skipUnless(S.kconfiglib_present(), S.SKIP_REASON)
class LiveMakeTest(unittest.TestCase):
    """T3."""

    def test_hello_world(self):
        for session in ("main", "dry-run"):
            TP.run_session(self, "hello-world", session, S.SESSIONS[session][1], make,
                           made_by_make=True)


class CallersTest(unittest.TestCase):
    """T4."""

    def test_guides_still_name_make(self):
        for rel in ("doc/guides/build-system/kconfig.md", "cpu/cc26xx_cc13xx/doc.md"):
            with open(os.path.join(S.RIOTBASE, rel), encoding="utf-8") as file:
                self.assertIn("make menuconfig", file.read())

    def test_no_caller_switched_yet(self):
        res = subprocess.run(["git", "-C", S.RIOTBASE, "grep", "--untracked", "-l",
                              "just menuconfig"], capture_output=True, text=True, check=False)
        files = sorted(f for f in res.stdout.split("\n") if f)
        self.assertTrue(all(f == "justfile" or f.startswith("dist/tools/menuconfig/")
                            or f == "dist/tools/migration/steps.yaml"
                            or f == "doc/guides/build-system/build_system.mdx"  # step R4
                            for f in files), files)


def make_value(path: str, name: str) -> str:
    """NAME=value of a Make file (the test reads it, the tool does not)."""
    with open(path, encoding="utf-8") as file:
        return re.search(rf"^{name}=(\S+)$", file.read(), re.M).group(1)


class RegisterTest(unittest.TestCase):
    """T5."""

    def test_step(self):
        with open(os.path.join(S.RIOTBASE, "dist", "tools", "migration", "steps.yaml"),
                  encoding="utf-8") as file:
            steps = {s["id"]: s for s in yaml.safe_load(file)["steps"]}
        step = steps["g2a-03-menuconfig"]
        self.assertEqual(step["group"], "2A")
        self.assertEqual(step["tests"], ["dist/tools/menuconfig/tests"])
        self.assertEqual(step["docs"], "dist/tools/menuconfig/README.md")
        (target,) = step["targets"]
        self.assertEqual(target["name"], "menuconfig")
        self.assertFalse(target["hardware"])
        self.assertTrue(target["now"].startswith("just menuconfig <application> <board>"))
        (source,) = step["requires"]["git"]
        makefile = os.path.join(S.KCONFIGLIB, "Makefile")
        self.assertEqual(source["commit"], make_value(makefile, "PKG_VERSION"))
        self.assertEqual(source["url"], make_value(makefile, "PKG_URL"))
        self.assertEqual(sorted(f["to"] for f in source["files"]),
                         ["dist/tools/kconfiglib/kconfiglib.py",
                          "dist/tools/kconfiglib/menuconfig.py"])
        if S.kconfiglib_present():
            for entry in source["files"]:
                with open(os.path.join(S.RIOTBASE, entry["to"]), "rb") as file:
                    with self.subTest(file=entry["to"]):
                        self.assertEqual(hashlib.sha256(file.read()).hexdigest(),
                                         entry["sha256"])

    def test_pinned_files_are_ignored_by_git(self):
        for rel in ("dist/tools/kconfiglib/kconfiglib.py", "dist/tools/kconfiglib/menuconfig.py"):
            res = subprocess.run(["git", "-C", S.RIOTBASE, "check-ignore", "-q", rel],
                                 check=False)
            if res.returncode != 128:                   # 128: not a git checkout
                with self.subTest(file=rel):
                    self.assertEqual(res.returncode, 0)


class BuildDoesNotReadOutConfigTest(unittest.TestCase):
    """T6: the build without Make does not read out.config or autoconf.h.
    Since decision M3 (2026-12-03) plan.py checks whether out.config exists
    (`just build` exits 3 then, test_kconfig_scope); only there the name
    occurs, and never in an open()."""

    def test_cmake_gen(self):
        directory = os.path.join(S.TOOLS, "cmake_gen")
        for name in sorted(f for f in os.listdir(directory) if f.endswith(".py")):
            with open(os.path.join(directory, name), encoding="utf-8") as file:
                text = file.read()
            with self.subTest(module=name):
                self.assertNotIn("autoconf.h", text)
                if name != "plan.py":
                    self.assertNotIn("out.config", text)
                for line in text.splitlines():
                    if "out.config" in line or "kconfig_out_config" in line:
                        self.assertNotIn("open(", line)


if __name__ == "__main__":
    unittest.main()
