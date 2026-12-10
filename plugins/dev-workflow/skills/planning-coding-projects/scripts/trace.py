#!/usr/bin/env python3
"""Check the chain from requirements to tests and backlog items.

Reads requirement ids from docs/requirements.md (headings like
"## REQ-012: ..."), finds tests whose code mentions a requirement id
(REQ-012, REQ012 or REQ_012, in capitals), and reads tasks/backlog.json.

A requirement counts as tested when its id appears in a test file. That
shows a test exists, not that it passes or covers every acceptance
criterion: the reviewer checks those.

Reports:
  - requirements with no tests
  - requirements not covered by any backlog item
  - backlog items or tests pointing to requirements that don't exist

Usage:
  python3 trace.py                     # search tests/, test/, src/, app/, lib/
  python3 trace.py path/to/tests ...   # search these folders instead
Options: --requirements FILE, --backlog FILE

Exit code 0 when nothing is missing, 1 when gaps were found, 2 on missing files.
"""
import argparse
import json
import os
import re
import sys

REQ_HEADING = re.compile(r"^#{1,6}\s*REQ[-_]?(\d+)\b(.*)$", re.MULTILINE)
# Capitals only, and not the end of a longer word: "req2 = make_request()" is
# not a requirement id, and neither is "FREQ1".
REQ_ANY = re.compile(r"(?<![A-Za-z0-9])REQ[-_]?(\d+)")
TEST_FILE = re.compile(r"(^test_.*|.*_test\.\w+$|.*\.(test|spec)\.\w+$|.*Tests?\.\w+$)")
CODE_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".java",
            ".kt", ".cs", ".rb", ".php", ".swift", ".c", ".cc", ".cpp", ".h", ".dart", ".ex", ".exs"}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", "target"}
DEFAULT_DIRS = ["tests", "test", "src", "app", "lib"]


def norm(num):
    return f"REQ-{int(num):03d}"


def read_requirements(path):
    try:
        text = open(path, encoding="utf-8").read()
    except FileNotFoundError:
        print(f"error: {path} not found", file=sys.stderr)
        sys.exit(2)
    reqs = {}
    for m in REQ_HEADING.finditer(text):
        reqs[norm(m.group(1))] = "withdrawn" in m.group(2).lower()
    return reqs


def find_tests(dirs):
    found = {}
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for root, subdirs, files in os.walk(d):
            subdirs[:] = [s for s in subdirs if s not in SKIP_DIRS]
            in_test_dir = any(p in ("tests", "test", "__tests__", "spec") for p in root.split(os.sep))
            for name in files:
                if os.path.splitext(name)[1] not in CODE_EXT:
                    continue
                if not (in_test_dir or TEST_FILE.match(name)):
                    continue
                path = os.path.join(root, name)
                try:
                    text = open(path, encoding="utf-8", errors="ignore").read()
                except OSError:
                    continue
                for m in REQ_ANY.finditer(text):
                    found.setdefault(norm(m.group(1)), set()).add(path)
    return found


def read_backlog(path):
    if not os.path.exists(path):
        print(f"warning: {path} not found; skipping backlog checks", file=sys.stderr)
        return None
    try:
        data = json.load(open(path, encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"error: {path} is not valid JSON: {e}", file=sys.stderr)
        sys.exit(2)
    covered = {}
    for item in data.get("items", []):
        for r in item.get("requirements", []) or []:
            m = REQ_ANY.search(str(r))
            key = norm(m.group(1)) if m else str(r)
            covered.setdefault(key, []).append((item.get("id"), item.get("status")))
    return covered


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("dirs", nargs="*", help="folders to search for tests")
    p.add_argument("--requirements", default="docs/requirements.md")
    p.add_argument("--backlog", default="tasks/backlog.json")
    args = p.parse_args()

    reqs = read_requirements(args.requirements)
    if not reqs:
        print(f"no requirement headings (## REQ-nnn: ...) found in {args.requirements}", file=sys.stderr)
        sys.exit(2)
    active = sorted(r for r, withdrawn in reqs.items() if not withdrawn)
    tests = find_tests(args.dirs or DEFAULT_DIRS)
    backlog = read_backlog(args.backlog)

    no_tests = [r for r in active if r not in tests]
    unknown_in_tests = sorted(r for r in tests if r not in reqs)
    problems = len(no_tests) + len(unknown_in_tests)

    print(f"{len(active)} active requirements, {len(active) - len(no_tests)} with tests")
    if no_tests:
        print("\nRequirements with no tests:")
        for r in no_tests:
            items = backlog.get(r, []) if backlog else []
            planned = ", ".join(f"{i} ({s})" for i, s in items) or "no backlog item"
            print(f"  {r}  - {planned}")
    if unknown_in_tests:
        print("\nTests mention requirements that don't exist:")
        for r in unknown_in_tests:
            print(f"  {r}  in {', '.join(sorted(tests[r]))}")

    if backlog is not None:
        no_items = [r for r in active if r not in backlog]
        unknown_in_backlog = sorted(r for r in backlog if r not in reqs)
        problems += len(no_items) + len(unknown_in_backlog)
        if no_items:
            print("\nRequirements with no backlog item:")
            for r in no_items:
                print(f"  {r}")
        if unknown_in_backlog:
            print("\nBacklog items point to requirements that don't exist:")
            for r in unknown_in_backlog:
                print(f"  {r}  used by {', '.join(str(i) for i, _ in backlog[r])}")

    print("\nOK: no gaps found." if not problems else f"\n{problems} gap(s) found.")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
