# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""The make call detector of the migration tests.

The tests of every migrated target check that a recipe, a generated file
or a command line holds no call of make: `make`, `gmake`, `$(MAKE)` or
`${MAKE}` as a word of its own (after the start of a line, a blank, `;`,
`&`, `|`, `(`, a quote, `=`, `@` or a backtick; before a blank, the end,
a quote, `;`, `)` or a backtick). Words that only contain make are no
calls: cmake, remake, makefiles/…, Makefile.include, CMAKE_MAKE_PROGRAM,
-DMODULE_MAKE_X.

Before this module each test file held its own copy (six equal ones and
an older one in task_layer without quotes); the samples of all copies are
in tests/test_nomake.py.

  import nomake
  assert not nomake.MAKE_CALL.findall(text)
"""

import re

MAKE_CALL = re.compile(
    r"(?:^|[\s;&|(\"'=@`])(?:\$\(MAKE\)|\$\{MAKE\}|g?make)(?=\s|$|[\"';)`])", re.M)


# Message texts that name a make command for the user and call nothing;
# they are Make's own texts, kept word for word (decision of 2026-12-03).
# make_calls() leaves them out; everything else on such a line is checked.
MESSAGES = (
    # justfile, _doc-doxygen-version: Make's warning (doc-ci is still in Make)
    "You can use 'make doc-ci' to build",
)


def make_calls(text: str) -> list:
    """The make calls in `text` (empty: none), the MESSAGES left out."""
    for message in MESSAGES:
        text = text.replace(message, "")
    return MAKE_CALL.findall(text)
