#!/usr/bin/env python3
"""Pick the next backlog item to work on.

Reads tasks/backlog.json (or the path given with --file), validates it, and
prints the highest-priority "ready" item whose dependencies are all "done".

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

DEFAULT_FILE = "tasks/backlog.json"
STATUSES = ["draft", "ready", "in_progress", "in_review", "done", "needs_input", "blocked"]
REQUIRED = {"id", "title", "requirements", "priority", "status", "verify"}


class BacklogError(Exception):
    """The backlog file is missing or is not a backlog."""


def id_sort_key(item_id):
    m = re.search(r"(\d+)", str(item_id))
    return (int(m.group(1)) if m else float("inf"), str(item_id))


def read_backlog(path=DEFAULT_FILE):
    """Return the whole backlog object. Raises BacklogError."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise BacklogError(f"{path} not found")
    except json.JSONDecodeError as e:
        raise BacklogError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise BacklogError(f'{path} must be an object with an "items" list')
    return data


def write_backlog(data, path=DEFAULT_FILE):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def find_item(items, item_id):
    for item in items:
        if isinstance(item, dict) and item.get("id") == item_id:
            return item
    return None


def is_str_list(value, allow_empty=True):
    return (isinstance(value, list) and (allow_empty or value)
            and all(isinstance(v, str) and v.strip() for v in value))


def find_cycles(items):
    """Return dependency cycles as lists of ids, e.g. [["T-001", "T-002", "T-001"]]."""
    deps = {i["id"]: [d for d in (i.get("depends_on") or []) if isinstance(d, str)]
            for i in items if isinstance(i, dict) and "id" in i}
    state, stack, cycles, seen = {}, [], [], set()

    def visit(node):
        state[node] = "open"
        stack.append(node)
        for dep in deps.get(node, []):
            if dep not in deps:
                continue
            if state.get(dep) == "open":
                cycle = stack[stack.index(dep):] + [dep]
                key = frozenset(cycle)
                if key not in seen:
                    seen.add(key)
                    cycles.append(cycle)
            elif dep not in state:
                visit(dep)
        stack.pop()
        state[node] = "closed"

    for node in sorted(deps, key=id_sort_key):
        if node not in state:
            visit(node)
    return cycles


def validate(data):
    errors = []
    items = data["items"]
    for key in ("checks", "setup"):
        if key in data and not is_str_list(data[key]):
            errors.append(f'"{key}" must be a list of commands')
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
            errors.append(f"{label}: status '{item['status']}' is not one of {STATUSES}")
        if "priority" in item and not (isinstance(item["priority"], int) and not isinstance(item["priority"], bool)):
            errors.append(f"{label}: priority must be an integer")
        if "verify" in item and not is_str_list(item["verify"], allow_empty=False):
            errors.append(f"{label}: verify must be a non-empty list of steps")
        if item.get("review", "always") not in ("always", "auto"):
            errors.append(f"{label}: review must be \"always\" or \"auto\"")
        if "requirements" in item and not is_str_list(item["requirements"]):
            errors.append(f"{label}: requirements must be a list of ids")
        for field in ("scope", "notes", "title"):
            if field in item and not isinstance(item[field], str):
                errors.append(f"{label}: {field} must be text")
        deps = item.get("depends_on", [])
        if deps is not None and not isinstance(deps, list):
            errors.append(f"{label}: depends_on must be a list")
            continue
        for dep in deps or []:
            if dep == item.get("id"):
                errors.append(f"{label}: depends on itself")
            elif dep not in ids:
                errors.append(f"{label}: depends on unknown item {dep}")
    if not errors:
        for cycle in find_cycles(items):
            errors.append(f"dependency cycle: {' -> '.join(cycle)} (none of these can ever be ready)")
    return errors


def ready_items(items):
    status = {i["id"]: i.get("status") for i in items}
    ready = [
        i for i in items
        if i.get("status") == "ready"
        and all(status.get(d) == "done" for d in (i.get("depends_on") or []))
    ]
    return sorted(ready, key=lambda i: (i["priority"], id_sort_key(i["id"])))


def summary(items):
    counts = {s: sum(1 for i in items if i.get("status") == s) for s in STATUSES}
    return ", ".join(f"{v} {k}" for k, v in counts.items() if v) or "empty"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file", default=DEFAULT_FILE)
    p.add_argument("--list", action="store_true", help="list every ready item")
    p.add_argument("--check", action="store_true", help="only validate the file")
    args = p.parse_args()

    try:
        data = read_backlog(args.file)
    except BacklogError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(2)
    items = data["items"]
    errors = validate(data)
    if errors:
        print(f"{args.file}: {len(errors)} problem(s)", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    if args.check:
        print(f"{args.file}: OK ({len(items)} items: {summary(items)})")
        return

    busy = [i["id"] for i in items if i["status"] in ("in_progress", "in_review")]
    if busy:
        print(f"note: already being worked on: {', '.join(busy)}", file=sys.stderr)

    ready = ready_items(items)
    if not ready:
        print(f"nothing ready ({summary(items)}). Items may be waiting on dependencies, on you "
              "(needs_input, blocked) or on refinement (draft).", file=sys.stderr)
        sys.exit(3)

    if args.list:
        for i in ready:
            print(f"P{i['priority']}  {i['id']}  {i['title']}  [{', '.join(i['requirements'])}]")
    else:
        print(json.dumps(ready[0], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
