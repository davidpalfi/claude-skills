#!/usr/bin/env python3
"""Gather the agenda for a backlog refinement session.

Prints what needs the user's attention: items waiting on them (needs_input,
blocked) with their notes, whether the ready queue is running low, drafts to
refine, items left in progress or in review, unmerged item branches, the
lessons file, and the gaps trace.py finds.

Usage (from the project root):
  python3 tools/workflow/agenda.py            # "running low" below 3 ready items
  python3 tools/workflow/agenda.py --low 5
Options: --file PATH (default tasks/backlog.json)
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True  # no __pycache__ in the project's tools folder
sys.path.insert(0, HERE)
from next_task import DEFAULT_FILE, BacklogError, read_backlog, ready_items, summary, validate  # noqa: E402

LESSONS_FILE = "tasks/lessons.md"


def section(title, lines):
    if lines:
        print(f"\n## {title}")
        print("\n".join(lines))


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def indent(text):
    return "\n".join(f"    {line}" for line in (text or "").strip().splitlines())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file", default=DEFAULT_FILE)
    p.add_argument("--low", type=int, default=3, help="warn when fewer items than this are ready")
    args = p.parse_args()
    try:
        data = read_backlog(args.file)
    except BacklogError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(2)
    items = data["items"]
    errors = validate(data)

    print(f"# Refinement agenda\n\nBacklog: {summary(items)}")
    section("Fix the backlog file first (next_task.py --check)", [f"- {e}" for e in errors])

    branches = (git("for-each-ref", "--format=%(refname:short)|%(committerdate:relative)", "refs/heads/item/") or "")
    branches = dict(line.split("|", 1) for line in branches.splitlines() if "|" in line)

    waiting = []
    for i in items:
        if isinstance(i, dict) and i.get("status") in ("needs_input", "blocked"):
            waiting.append(f"- {i.get('id')} ({i['status']}): {i.get('title')}")
            if i.get("notes"):
                waiting.append(indent(i["notes"]))
            branch = f"item/{i.get('id')}"
            if branch in branches and git("cat-file", "-e", f"{branch}:tasks/reviews/{i.get('id')}.md") is not None:
                waiting.append(f"    Reviews: git show {branch}:tasks/reviews/{i.get('id')}.md")
    section("Waiting on you", waiting)

    if not errors:
        ready = ready_items(items)
        head = f"{len(ready)} item(s) ready to start."
        if len(ready) < args.low:
            head += " Running low: refine drafts or add items so agents don't run out."
        section("Ready queue", [head] + [f"- P{i['priority']} {i['id']}: {i['title']}" for i in ready])

    drafts = [f"- {i.get('id')}: {i.get('title')}" for i in items
              if isinstance(i, dict) and i.get("status") == "draft"]
    section("Drafts to refine (check each against the Definition of Ready)", drafts)

    busy = [f"- {i.get('id')} ({i['status']}): {i.get('title')}" for i in items
            if isinstance(i, dict) and i.get("status") in ("in_progress", "in_review")]
    if busy:
        busy.append("If no agent is working on these, a stopped session left them behind.")
    section("In progress or in review on this branch", busy)

    section("Unmerged item branches", [f"- {b} (last commit {when})" for b, when in sorted(branches.items())])

    if os.path.exists(LESSONS_FILE):
        with open(LESSONS_FILE, encoding="utf-8") as f:
            count = sum(1 for line in f if line.lstrip().startswith(("-", "*")))
        section("Lessons", [f"{LESSONS_FILE} has {count} entries. Move ones that keep coming up into CLAUDE.md "
                            "or the skill; drop ones that no longer apply."])

    if os.path.exists("docs/requirements.md"):
        r = subprocess.run([sys.executable, os.path.join(HERE, "trace.py")], capture_output=True, text=True)
        section("Traceability (trace.py)", (r.stdout + r.stderr).strip().splitlines())


if __name__ == "__main__":
    main()
