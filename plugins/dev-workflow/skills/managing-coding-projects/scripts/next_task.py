#!/usr/bin/env python3
"""Pick the next backlog item to work on.

Reads tasks/backlog.json (or the path given with --file), validates it, and
prints the highest-priority "todo" item whose dependencies are all "done".

Usage:
  python3 next_task.py            # print the next ready item as JSON
  python3 next_task.py --list     # list every ready item, best first
  python3 next_task.py --check    # only validate the file
  python3 next_task.py --file path/to/backlog.json

Exit codes: 0 ok, 1 validation errors, 2 file missing or not valid JSON,
3 nothing ready to work on.
"""
import argparse
import json
import re
import sys

STATUSES = {"todo", "in_progress", "done", "blocked"}
REQUIRED = {"id", "title", "requirements", "priority", "status", "verify"}


def id_sort_key(item_id):
    m = re.search(r"(\d+)", str(item_id))
    return (int(m.group(1)) if m else float("inf"), str(item_id))


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        print(f"error: {path} not found", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        print(f"error: {path} is not valid JSON: {e}", file=sys.stderr)
        sys.exit(2)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        print(f'error: {path} must be an object with an "items" list', file=sys.stderr)
        sys.exit(2)
    return data["items"]


def validate(items):
    errors = []
    ids = [i.get("id") for i in items if isinstance(i, dict)]
    seen = set()
    for n, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"item #{n + 1} is not an object")
            continue
        label = item.get("id", f"item #{n + 1}")
        missing = REQUIRED - item.keys()
        if missing:
            errors.append(f"{label}: missing fields {sorted(missing)}")
        if item.get("id") in seen:
            errors.append(f"{label}: duplicate id")
        seen.add(item.get("id"))
        if "status" in item and item["status"] not in STATUSES:
            errors.append(f"{label}: status '{item['status']}' not one of {sorted(STATUSES)}")
        if "priority" in item and not (isinstance(item["priority"], int) and not isinstance(item["priority"], bool)):
            errors.append(f"{label}: priority must be an integer")
        if "verify" in item and not (isinstance(item["verify"], list) and item["verify"]):
            errors.append(f"{label}: verify must be a non-empty list")
        if "requirements" in item and not isinstance(item["requirements"], list):
            errors.append(f"{label}: requirements must be a list")
        for dep in item.get("depends_on", []) or []:
            if dep not in ids:
                errors.append(f"{label}: depends on unknown item {dep}")
            if dep == item.get("id"):
                errors.append(f"{label}: depends on itself")
    return errors


def ready_items(items):
    status = {i["id"]: i.get("status") for i in items}
    ready = [
        i for i in items
        if i.get("status") == "todo"
        and all(status.get(d) == "done" for d in (i.get("depends_on") or []))
    ]
    return sorted(ready, key=lambda i: (i["priority"], id_sort_key(i["id"])))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file", default="tasks/backlog.json")
    p.add_argument("--list", action="store_true", help="list every ready item")
    p.add_argument("--check", action="store_true", help="only validate the file")
    args = p.parse_args()

    items = load(args.file)
    errors = validate(items)
    if errors:
        print(f"{args.file}: {len(errors)} problem(s)", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    counts = {s: sum(1 for i in items if i["status"] == s) for s in sorted(STATUSES)}
    summary = ", ".join(f"{v} {k}" for k, v in counts.items() if v)
    if args.check:
        print(f"{args.file}: OK ({len(items)} items: {summary})")
        return

    in_progress = [i["id"] for i in items if i["status"] == "in_progress"]
    if in_progress:
        print(f"note: already in progress: {', '.join(in_progress)}", file=sys.stderr)

    ready = ready_items(items)
    if not ready:
        print(f"nothing ready ({summary}). Blocked or waiting on dependencies, or the backlog needs re-planning.",
              file=sys.stderr)
        sys.exit(3)

    if args.list:
        for i in ready:
            print(f"P{i['priority']}  {i['id']}  {i['title']}  [{', '.join(i['requirements'])}]")
    else:
        print(json.dumps(ready[0], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
