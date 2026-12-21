#!/usr/bin/env python3
"""The gate every backlog item must pass before it is reviewed or merged.

Runs, against the current branch:
  1. backlog_guard.py's rules (changes agents may not make),
  2. a search for merge conflict markers left in changed files,
  3. the item's verify commands and the backlog's "checks" commands.
The commands are read from the commit where the branch left the base branch, so
nothing on the branch can change them. "check:" steps are not commands: the
reviewer does them.

The implementer runs this to know when it is finished; the dispatcher runs the
same thing before the reviewer and again before a merge if the base has moved.

Usage (from the project root):
  python3 tools/workflow/gate.py T-007
Options: --base main, --timeout 60 (minutes per command)

Exit codes: 0 passed, 1 failed, 2 could not run.
"""
import argparse
import json
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True  # no __pycache__ in the project's tools folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backlog_guard  # noqa: E402
from backlog_guard import GuardError, changed_files, git, is_test_file  # noqa: E402
from next_task import DEFAULT_FILE, find_item  # noqa: E402

CONFLICT_MARKER = re.compile(r"^(<{7}|>{7}) ", re.MULTILINE)
MAX_UNREVIEWED_LINES = 200


class Gate:
    """The result: failures (Markdown texts) and warnings for the reviewer."""

    def __init__(self, failures, warnings, commands):
        self.failures, self.warnings, self.commands = failures, warnings, commands


def is_command(step):
    return not step.strip().lower().startswith("check:")


def base_backlog(base, path=DEFAULT_FILE):
    """The backlog at the point where the branch left the base branch."""
    mb = git("merge-base", base, "HEAD").strip()
    try:
        return json.loads(git("show", f"{mb}:{path}"))
    except json.JSONDecodeError as e:
        raise GuardError(f"{path} on {base} is not valid JSON: {e}")


def base_item(item_id, base):
    item = find_item(base_backlog(base).get("items", []), item_id)
    if item is None:
        raise GuardError(f"no item {item_id} in {DEFAULT_FILE} on {base}")
    return item


def run_command(cmd, timeout):
    """Returns None if the command passed, otherwise a description of the failure."""
    try:
        r = subprocess.run(cmd, shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout * 60)
        if r.returncode == 0:
            return None
        output = r.stdout.decode(errors="replace")
    except subprocess.TimeoutExpired:
        output = f"timed out after {timeout} min"
    tail = "\n".join(output.strip().splitlines()[-40:])
    return f"The command `{cmd}` failed:\n```\n{tail}\n```"


def run(item_id, base="main", timeout=60, report=lambda line: None):
    """Run the gate. Raises GuardError when it can't be run."""
    if subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], capture_output=True).returncode == 0:
        raise GuardError("a merge is in progress: commit it first, then run the gate")
    data, item = base_backlog(base), base_item(item_id, base)
    errors, warnings = backlog_guard.check(base)
    failures = []
    if errors:
        failures.append("backlog_guard.py found changes agents may not make:\n" + "\n".join(f"- {e}" for e in errors))
    marked = []
    for code, _, path in changed_files(git("merge-base", base, "HEAD").strip()):
        if code != "D" and os.path.isfile(path):
            with open(path, encoding="utf-8", errors="ignore") as f:
                if CONFLICT_MARKER.search(f.read()):
                    marked.append(path)
    if marked:
        failures.append(f"Merge conflict markers are left in: {', '.join(marked)}")
    commands = list(dict.fromkeys([s for s in item.get("verify", []) if is_command(s)] + data.get("checks", [])))
    for cmd in commands:
        failure = run_command(cmd, timeout)
        report(f"{'FAILED' if failure else 'passed'}: {cmd}")
        if failure:
            failures.append(failure)
    return Gate(failures, warnings, commands)


def review_reason(item_id, base, result):
    """Why this item needs the reviewer, or None when passing the gate is enough.

    Only an item the user marked "review": "auto" can go without, and only while
    the change itself still looks low-risk."""
    item = base_item(item_id, base)
    if item.get("review", "always") != "auto":
        return "the item asks for a review"
    if not result.commands or not all(is_command(s) for s in item.get("verify", [])):
        return "not every verify step is a command"
    notable = [w for w in result.warnings if not w.startswith(backlog_guard.ONLY_ADDED)]
    if notable:
        return f"the guard has a warning: {notable[0]}"
    mb = git("merge-base", base, "HEAD").strip()
    if item.get("requirements") and not any(code != "D" and is_test_file(new) for code, _, new in changed_files(mb)):
        return "it delivers a requirement but changes no test"
    lines = 0
    for row in git("diff", "--numstat", "--no-renames", mb).splitlines():
        added, removed, path = row.split("\t", 2)
        if path.startswith("tasks/") or is_test_file(path):
            continue
        if added == "-":
            return f"it changes a binary file: {path}"
        lines += int(added) + int(removed)
    if lines > MAX_UNREVIEWED_LINES:
        return f"it changes {lines} lines outside tests (limit {MAX_UNREVIEWED_LINES})"
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("item_id")
    p.add_argument("--base", default="main")
    p.add_argument("--timeout", type=int, default=60, help="minutes per command")
    args = p.parse_args()
    try:
        os.chdir(git("rev-parse", "--show-toplevel").strip())
        result = run(args.item_id, args.base, args.timeout, lambda line: print(line, flush=True))
    except GuardError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    for w in result.warnings:
        print(f"for the reviewer: {w}")
    for n, f in enumerate(result.failures, 1):
        print(f"\n{n}. {f}")
    print(f"\nGATE: {'FAILED' if result.failures else 'PASSED'}")
    return 1 if result.failures else 0


if __name__ == "__main__":
    sys.exit(main())
