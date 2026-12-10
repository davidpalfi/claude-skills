#!/usr/bin/env python3
"""Change one backlog item's status, and optionally add a note.

Agents use this instead of editing tasks/backlog.json by hand, so no other
field changes by accident. The file is rewritten with 2-space indentation.

Usage:
  python3 set_status.py T-007 in_review
  python3 set_status.py T-007 needs_input --note "Should a locked account get an email?"
Options: --file PATH (default tasks/backlog.json)

Statuses: draft, ready, in_progress, in_review, done, needs_input, blocked.
Exit codes: 0 ok, 1 unknown item or status, 2 file missing or not valid JSON.
"""
import argparse
import os
import sys

sys.dont_write_bytecode = True  # no __pycache__ in the project's tools folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from next_task import DEFAULT_FILE, STATUSES, BacklogError, find_item, read_backlog, write_backlog  # noqa: E402


def add_note(item, note):
    note = note.strip()
    if note:
        old = (item.get("notes") or "").rstrip()
        item["notes"] = f"{old}\n{note}" if old else note


def set_status(item_id, status, note=None, path=DEFAULT_FILE):
    """Set the status (and append a note). Raises BacklogError or ValueError."""
    if status not in STATUSES:
        raise ValueError(f"status '{status}' is not one of {STATUSES}")
    data = read_backlog(path)
    item = find_item(data["items"], item_id)
    if item is None:
        raise ValueError(f"no item {item_id} in {path}")
    item["status"] = status
    if note:
        add_note(item, note)
    write_backlog(data, path)
    return item


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("item_id")
    p.add_argument("status", choices=STATUSES)
    p.add_argument("--note", help="text to add on a new line of the item's notes")
    p.add_argument("--file", default=DEFAULT_FILE)
    args = p.parse_args()
    try:
        set_status(args.item_id, args.status, args.note, args.file)
    except BacklogError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(2)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
    print(f"{args.item_id}: {args.status}")


if __name__ == "__main__":
    main()
