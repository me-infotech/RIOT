# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""`sort` of GNU coreutils (with the GNU C library) in the locale of an
environment; shared by info-boards-supported (`cat … | sort`, decision I4)
and the link order of the build (`find … | sort`, Makefile.include:504-506,
step g3-06, decision of 2026-11-30).

  category_locale  the locale the C library takes for a category: LC_ALL >
                   LC_<category> > LANG (set and not empty), else C
  collation        the locale named for LC_COLLATE
  sort_locale      the locale `sort` collates with: the one of collation(),
                   C when setlocale(LC_ALL, "") fails, i.e. when any
                   category names a locale that is not installed
  sort_lines       strcoll in that locale, equal lines by their bytes
                   (decision I4; GNU `sort` itself keeps their input order)
"""

from __future__ import annotations

import locale
import platform

# the categories of the GNU C library: setlocale(LC_ALL, "") resolves each
# (LC_ALL > LC_<category> > LANG > C) and fails as a whole, i.e. the program
# stays in the C locale, when one of them is not installed
CATEGORIES = ("LC_CTYPE", "LC_NUMERIC", "LC_TIME", "LC_COLLATE", "LC_MONETARY",
              "LC_MESSAGES", "LC_PAPER", "LC_NAME", "LC_ADDRESS", "LC_TELEPHONE",
              "LC_MEASUREMENT", "LC_IDENTIFICATION")


def category_locale(environ: dict, category: str) -> str:
    """The locale the C library takes for `category`: LC_ALL, the category,
    LANG (the first one set and not empty), else C."""
    for name in ("LC_ALL", category, "LANG"):
        if (environ or {}).get(name):
            return environ[name]
    return "C"


def collation(environ: dict) -> str:
    """The locale named for collating (POSIX: LC_ALL, LC_COLLATE, LANG)."""
    return category_locale(environ, "LC_COLLATE")


def sort_locale(environ: dict) -> str:
    """The locale `sort` collates with in the environment `environ`: the one
    of collation(), or C when setlocale(LC_ALL, "") would fail there (a
    category names a locale that is not installed)."""
    names = {c: category_locale(environ, c) for c in CATEGORIES}
    if any(";" in n or "=" in n for n in names.values()):
        return "C"
    old = locale.setlocale(locale.LC_ALL)
    try:
        if platform.libc_ver()[0] == "glibc":
            locale.setlocale(locale.LC_ALL, ";".join(f"{c}={n}" for c, n in names.items()))
        else:   # other C libraries: only the collation is checked
            locale.setlocale(locale.LC_COLLATE, names["LC_COLLATE"])
    except locale.Error:
        return "C"
    finally:
        locale.setlocale(locale.LC_ALL, old)
    return names["LC_COLLATE"]


def sort_lines(lines: list, name: str) -> list:
    """`sort` of GNU coreutils: strcoll in the locale `name` (C if it is
    not available), equal lines by their bytes (decision I4)."""
    old = locale.setlocale(locale.LC_COLLATE)
    try:
        try:
            locale.setlocale(locale.LC_COLLATE, name)
        except locale.Error:
            locale.setlocale(locale.LC_COLLATE, "C")
        return sorted(lines, key=lambda line: (locale.strxfrm(line),
                                               line.encode("utf-8", "surrogateescape")))
    finally:
        locale.setlocale(locale.LC_COLLATE, old)
