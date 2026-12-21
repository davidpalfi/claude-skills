#!/usr/bin/env python3
"""Check an implementer's branch for changes agents may not make.

Compares the working tree, including uncommitted and untracked files, with
the point where the branch left the base branch (git merge-base).

Errors (exit 1): rules an agent must never break
  - a protected path changed (default: docs/brief.md, docs/requirements.md,
    tools/workflow/ and .claude/)
  - a backlog field other than "items" changed (for example "checks")
  - a backlog item was removed, or a field other than status and notes changed
  - an item got a status agents may not set (draft, ready or done)
  - a new item was added with a status other than draft
Warnings (exit 0): for the reviewer to judge
  - test files deleted or renamed
  - added lines in test files that skip or disable tests
  - existing test files changed (said apart when lines were only added)

Usage (from the project root):
  python3 tools/workflow/backlog_guard.py --base main
Options:
  --backlog FILE       default tasks/backlog.json
  --protect PATH ...   replaces the default list; a path ending in / covers a folder
  --allow-done         also accept "done" (for a branch the dispatcher has finished)

Exit codes: 0 no errors, 1 errors found, 2 not able to check.
"""
import argparse
import json
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True  # no __pycache__ in the project's tools folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from next_task import DEFAULT_FILE  # noqa: E402

DEFAULT_PROTECTED = ["docs/brief.md", "docs/requirements.md", "tools/workflow/", ".claude/"]
AGENT_STATUSES = {"in_progress", "in_review", "needs_input", "blocked"}
EDITABLE_FIELDS = {"status", "notes"}
TEST_FILE = re.compile(r"(^test_.*|.*_test\.\w+$|.*\.(test|spec)\.\w+$|.*Tests?\.\w+$)")
ONLY_ADDED = "lines only added to an existing test file: "
TEST_DIRS = {"tests", "test", "__tests__", "spec"}
SKIP_MARKERS = re.compile(
    r"@pytest\.mark\.(skip|xfail)|@unittest\.(skip|expectedFailure)|\bpytest\.skip\("
    r"|\.(skip|todo)\(|\b(xit|xdescribe|xtest)\(|\bt\.Skip(Now|f)?\("
    r"|@Ignore\b|@Disabled\b|#\[ignore\]")


class GuardError(Exception):
    """Git or the backlog could not be read."""


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise GuardError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def is_test_file(path):
    parts = path.split("/")
    return bool(TEST_FILE.match(parts[-1])) or any(p in TEST_DIRS for p in parts[:-1])


def is_protected(path, protected):
    return any(path.startswith(p) if p.endswith("/") else path == p for p in protected)


def changed_files(mb):
    """[(code, old path, new path)] from mb to the working tree; untracked files count as added."""
    changes = []
    for line in git("diff", "--name-status", "-M", mb).splitlines():
        parts = line.split("\t")
        if parts[0][0] in "RC":
            changes.append((parts[0][0], parts[1], parts[2]))
        else:
            changes.append((parts[0][0], parts[1], parts[1]))
    for path in git("ls-files", "--others", "--exclude-standard").splitlines():
        changes.append(("A", path, path))
    return changes


def check_backlog(mb, path, allow_done):
    try:
        base = json.loads(git("show", f"{mb}:{path}"))
    except (GuardError, json.JSONDecodeError):
        return []  # no usable backlog at the base: nothing to compare against
    try:
        with open(path, encoding="utf-8") as f:
            cur = json.load(f)
    except FileNotFoundError:
        return [f"{path} was deleted"]
    except json.JSONDecodeError as e:
        return [f"{path} is not valid JSON: {e}"]
    if not isinstance(cur, dict) or not isinstance(cur.get("items"), list):
        return [f'{path} is no longer an object with an "items" list']

    errors = []
    allowed = AGENT_STATUSES | ({"done"} if allow_done else set())
    for key in sorted(set(base) | set(cur)):
        if key != "items" and base.get(key) != cur.get(key):
            errors.append(f'{path}: "{key}" changed; only the user changes it')
    old_items = {i.get("id"): i for i in base.get("items", []) if isinstance(i, dict)}
    new_items = {i.get("id"): i for i in cur["items"] if isinstance(i, dict)}
    for item_id, old in old_items.items():
        new = new_items.get(item_id)
        if new is None:
            errors.append(f"{item_id}: removed from the backlog")
            continue
        changed = sorted(k for k in set(old) | set(new) if k not in EDITABLE_FIELDS and old.get(k) != new.get(k))
        if changed:
            errors.append(f"{item_id}: {', '.join(changed)} changed; agents may change only status and notes")
        if new.get("status") != old.get("status") and new.get("status") not in allowed:
            errors.append(f"{item_id}: status set to {new.get('status')}; agents may set only {', '.join(sorted(allowed))}")
    for item_id, new in new_items.items():
        if item_id not in old_items and new.get("status") != "draft":
            errors.append(f"{item_id}: new item with status {new.get('status')}; agents may add items only as draft")
    return errors


def check_tests(mb, changes):
    warnings = []
    for code, old, new in changes:
        if code == "D" and is_test_file(old):
            warnings.append(f"test file deleted: {old}")
        elif code == "R" and is_test_file(old):
            warnings.append(f"test file renamed: {old} -> {new}")
        elif code == "M" and is_test_file(new):
            removed = git("diff", "--numstat", mb, "--", new).split("\t")[1:2]
            warnings.append(f"{ONLY_ADDED}{new}" if removed == ["0"] else
                            f"existing test file changed: {new} (check that no assertion was weakened)")

    def scan(path, lines):
        for line in lines:
            if SKIP_MARKERS.search(line):
                warnings.append(f"test skipped or disabled in {path}: {line.strip()}")

    tracked = [new for code, _, new in changes if code in "MRC" and is_test_file(new)]
    if tracked:
        current, added = None, {}
        for line in git("diff", "-U0", mb, "--", *tracked).splitlines():
            if line.startswith("+++ "):
                current = line[6:] if line.startswith("+++ b/") else None
            elif line.startswith("+") and current:
                added.setdefault(current, []).append(line[1:])
        for path, lines in added.items():
            scan(path, lines)
    for code, _, new in changes:
        if code == "A" and is_test_file(new) and os.path.isfile(new):
            with open(new, encoding="utf-8", errors="ignore") as f:
                scan(new, f.read().splitlines())
    return warnings


def check(base, backlog=DEFAULT_FILE, protected=None, allow_done=False):
    """Return (errors, warnings). Run from the project root. Raises GuardError."""
    protected = DEFAULT_PROTECTED if protected is None else protected
    mb = git("merge-base", base, "HEAD").strip()
    changes = changed_files(mb)
    errors = []
    for path in sorted({p for _, old, new in changes for p in (old, new)}):
        if is_protected(path, protected):
            errors.append(f"{path}: protected; only the user changes it")
    errors += check_backlog(mb, backlog, allow_done)
    return errors, check_tests(mb, changes)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", default="main")
    p.add_argument("--backlog", default=DEFAULT_FILE)
    p.add_argument("--protect", nargs="+", metavar="PATH")
    p.add_argument("--allow-done", action="store_true")
    args = p.parse_args()
    try:
        os.chdir(git("rev-parse", "--show-toplevel").strip())
        errors, warnings = check(args.base, args.backlog, args.protect, args.allow_done)
    except GuardError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(2)
    if errors:
        print("Changes agents may not make:")
        print("\n".join(f"  - {e}" for e in errors))
    if warnings:
        print("For the reviewer to judge:")
        print("\n".join(f"  - {w}" for w in warnings))
    print(f"{len(errors)} error(s)." if errors else "OK: no rule broken.")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
