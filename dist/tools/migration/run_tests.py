#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 RIOT contributors
# SPDX-License-Identifier: LGPL-2.1-only
"""
Run the unit tests of the migration steps listed in steps.yaml.

Examples (from the repository root):

    dist/tools/migration/run_tests.py --list
    dist/tools/migration/run_tests.py                       # all steps
    dist/tools/migration/run_tests.py --step p3-task-layer-group1
    dist/tools/migration/run_tests.py --group 1
    dist/tools/migration/run_tests.py --target print-versions
    dist/tools/migration/run_tests.py --matrix              # CI job matrix
    dist/tools/migration/run_tests.py --step <id> --fetch   # CI: pinned sources

Every test directory runs in its own `python -m unittest discover`, so test
modules of different steps never share a process or a module name.

`requires: git:` names files a step's tests need that are not in git (e.g.
Kconfiglib, which Make downloads): a repository, the commit it is pinned to
and per file its place in the tree and its SHA-256. `--fetch` (CI only)
clones the repository at that commit and copies the files; `--fetch
--dry-run` prints the commands.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
RIOTBASE = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
STEPS_FILE = os.path.join(HERE, "steps.yaml")

# G0: foundation (configuration as data, resolver); it migrates no Make
# target but provides data and commands the groups build on
GROUPS = ("G0", "1", "2A", "2B", "2C", "3")
FOUNDATION = "G0"
STEP_KEYS = {"id", "title", "group", "targets", "tests", "requires", "docs"}
OPTIONAL_STEP_KEYS = {"provides"}
TARGET_KEYS = {"name", "now", "hardware", "board_test"}
REQUIRES_KEYS = {"pip", "tools", "git"}
GIT_KEYS = {"url", "commit", "files"}
GIT_FILE_KEYS = {"from", "to", "sha256"}
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
# `p3-topic` (roadmap phase) or `g0-01-topic` (group and number, like the branch)
ID_PATTERN = re.compile(r"^(p[0-9]+|g(0|1|2a|2b|2c|3)-[0-9]{2})-[a-z0-9]+(-[a-z0-9]+)*$")


def load(path=STEPS_FILE):
    with open(path, encoding="utf-8") as file:
        return yaml.safe_load(file)["steps"]


def validate(steps, root=RIOTBASE):
    """Return a list of problems; empty if the register is consistent."""
    problems = []
    seen_ids, seen_targets = set(), {}
    for step in steps:
        sid = step.get("id", "<no id>")
        where = f"step {sid}"
        problems += [f"{where}: unknown key {k!r}"
                     for k in sorted(set(step) - STEP_KEYS - OPTIONAL_STEP_KEYS)]
        problems += [f"{where}: missing key {k!r}" for k in sorted(STEP_KEYS - set(step))]
        if not ID_PATTERN.match(str(sid)):
            problems.append(f"{where}: id must look like p3-topic-words or g0-01-topic-words")
        if sid in seen_ids:
            problems.append(f"{where}: duplicate id")
        seen_ids.add(sid)
        if str(step.get("group")) not in GROUPS:
            problems.append(f"{where}: group must be one of {', '.join(GROUPS)}")
        if str(step.get("group")) == FOUNDATION:
            if step.get("targets"):
                problems.append(f"{where}: a {FOUNDATION} step migrates no target "
                                "(targets: [])")
            if not step.get("provides"):
                problems.append(f"{where}: a {FOUNDATION} step needs 'provides'")
        elif not step.get("targets"):
            problems.append(f"{where}: no targets")
        elif "provides" in step:
            problems.append(f"{where}: 'provides' only in a {FOUNDATION} step")
        for target in (step.get("targets") or []) + (step.get("provides") or []):
            name = target.get("name", "<no name>")
            problems += [f"{where}: target {name}: unknown key {k!r}"
                         for k in sorted(set(target) - TARGET_KEYS)]
            if "now" not in target or "hardware" not in target:
                problems.append(f"{where}: target {name}: needs 'now' and 'hardware'")
            if target.get("hardware") and not target.get("board_test"):
                problems.append(f"{where}: target {name}: hardware target needs 'board_test'")
            if name in seen_targets:
                problems.append(f"{where}: target {name} already in step {seen_targets[name]}")
            seen_targets[name] = sid
        if not step.get("tests"):
            problems.append(f"{where}: no tests")
        for test_dir in step.get("tests") or []:
            path = os.path.join(root, test_dir)
            if not os.path.isdir(path):
                problems.append(f"{where}: test directory {test_dir} does not exist")
            elif not any(f.startswith("test_") and f.endswith(".py") for f in os.listdir(path)):
                problems.append(f"{where}: {test_dir} has no test_*.py")
        docs = step.get("docs")
        if docs and not os.path.isfile(os.path.join(root, docs)):
            problems.append(f"{where}: docs file {docs} does not exist")
        problems += requires_problems(where, step.get("requires"))
    return problems


def requires_problems(where, requires):
    """The form of `requires` (pip, tools, git: pinned files not in git)."""
    if not isinstance(requires, dict):
        return [] if requires is None else [f"{where}: requires must be a mapping"]
    problems = [f"{where}: requires: unknown key {k!r}"
                for k in sorted(set(requires) - REQUIRES_KEYS)]
    for source in requires.get("git") or []:
        url = source.get("url", "<no url>")
        problems += [f"{where}: requires git {url}: unknown key {k!r}"
                     for k in sorted(set(source) - GIT_KEYS)]
        problems += [f"{where}: requires git {url}: missing key {k!r}"
                     for k in sorted(GIT_KEYS - set(source))]
        if not str(url).startswith("https://"):
            problems.append(f"{where}: requires git {url}: url must be https://")
        if not COMMIT_PATTERN.match(str(source.get("commit", ""))):
            problems.append(f"{where}: requires git {url}: commit must be a full SHA-1")
        for entry in source.get("files") or []:
            problems += [f"{where}: requires git {url}: file needs {k!r}"
                         for k in sorted(GIT_FILE_KEYS - set(entry))]
            if not SHA256_PATTERN.match(str(entry.get("sha256", ""))):
                problems.append(f"{where}: requires git {url}: sha256 of {entry.get('to')} "
                                "must be 64 hex digits")
            to = str(entry.get("to", ""))
            if to.startswith("/") or ".." in to.split("/"):
                problems.append(f"{where}: requires git {url}: {to} is not inside the tree")
        if not source.get("files"):
            problems.append(f"{where}: requires git {url}: no files")
    return problems


def entries(step):
    """Migrated targets and (G0) provided commands of a step."""
    return (step.get("targets") or []) + (step.get("provides") or [])


def select(steps, step=None, group=None, target=None):
    chosen = steps
    if step:
        chosen = [s for s in chosen if s["id"] == step]
    if group:
        chosen = [s for s in chosen if str(s["group"]) == group]
    if target:
        chosen = [s for s in chosen if any(t["name"] == target for t in entries(s))]
    return chosen


def matrix(steps):
    return {"include": [{
        "id": s["id"],
        "group": str(s["group"]),
        "pip": " ".join(s["requires"].get("pip", [])),
        "tools": ",".join(s["requires"].get("tools", [])),
        "fetch": "1" if s["requires"].get("git") else "",
    } for s in steps]}


def fetch_commands(source, workdir):
    """The commands that get the pinned commit of one `requires: git:`
    source into workdir (no history, only that commit)."""
    return [["git", "init", "-q", workdir],
            ["git", "-C", workdir, "fetch", "-q", "--depth", "1", source["url"], source["commit"]],
            ["git", "-C", workdir, "checkout", "-q", "FETCH_HEAD"]]


def sha256(path):
    with open(path, "rb") as file:
        return hashlib.sha256(file.read()).hexdigest()


def fetch(steps, dry_run=False, root=RIOTBASE):
    """Clone each pinned source at its commit and copy its files into the
    tree, checking their SHA-256 (CI). Returns a list of problems."""
    problems = []
    for step in steps:
        for source in step["requires"].get("git") or []:
            with tempfile.TemporaryDirectory(prefix="migration-fetch-") as workdir:
                for cmd in fetch_commands(source, workdir):
                    if dry_run:
                        print(" ".join(cmd))
                    elif subprocess.run(cmd, check=False).returncode != 0:
                        return problems + [f"{step['id']}: {' '.join(cmd)} failed"]
                for entry in source["files"]:
                    target = os.path.join(root, entry["to"])
                    if dry_run:
                        print(f"cp {entry['from']} {entry['to']}  # sha256 {entry['sha256']}")
                        continue
                    shutil.copyfile(os.path.join(workdir, entry["from"]), target)
                    if sha256(target) != entry["sha256"]:
                        problems.append(f"{step['id']}: {entry['to']}: SHA-256 differs from "
                                        "the register")
    return problems


def run_step(step, verbosity):
    ok = True
    for test_dir in step["tests"]:
        print(f"== {step['id']} (group {step['group']}): {test_dir}", flush=True)
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", test_dir, "-t", test_dir]
        if verbosity:
            cmd.append("-v")
        ok &= subprocess.run(cmd, cwd=RIOTBASE, check=False).returncode == 0
    return ok


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--step")
    parser.add_argument("--group", choices=GROUPS)
    parser.add_argument("--target")
    parser.add_argument("--list", action="store_true", help="list steps and targets")
    parser.add_argument("--matrix", action="store_true", help="print the CI job matrix")
    parser.add_argument("--fetch", action="store_true",
                        help="CI: get the pinned files of `requires: git:` into the tree")
    parser.add_argument("--dry-run", action="store_true", help="with --fetch: print only")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    steps = load()
    problems = validate(steps)
    if problems:
        print("steps.yaml is inconsistent:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 2

    chosen = select(steps, args.step, args.group, args.target)
    if not chosen:
        print("no step matches", file=sys.stderr)
        return 2
    if args.matrix:
        print(json.dumps(matrix(chosen)))
        return 0
    if args.fetch:
        problems = fetch(chosen, args.dry_run)
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1 if problems else 0
    if args.list:
        for s in chosen:
            names = ", ".join(t["name"] for t in entries(s))
            print(f"{s['id']:<32} group {s['group']:<3} {names}")
        return 0

    results = [(s["id"], run_step(s, args.verbose)) for s in chosen]
    print("\nSummary:")
    for sid, ok in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {sid}")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
