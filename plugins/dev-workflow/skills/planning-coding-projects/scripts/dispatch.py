#!/usr/bin/env python3
"""Run backlog items through the implementer and reviewer agents, one at a time.

For each item (the next ready one, or the one named with --item):
  1. Create the branch item/<id> from the base branch, or reuse it if it exists.
  2. Run the implementer agent. It works on the branch and ends by setting the
     item to in_review, needs_input or blocked.
  3. Run backlog_guard.py and the backlog's "checks" commands.
  4. Run the reviewer agent. Its answer must end with VERDICT: APPROVE or
     VERDICT: CHANGES. The review is saved in tasks/reviews/<id>.md.
  5. APPROVE: set the item to done and merge the branch into the base branch.
     CHANGES: send the item back to the implementer (step 2), at most
     --max-rounds times; after that the item goes to needs_input.
An item that ends in needs_input or blocked gets that status and its notes on
the base branch, and the next item starts. Its work stays on its branch, which
is reused when the item is ready again.

Run it from the project root, in a clone nobody edits while it runs. Agent
output is logged in .git/dev-workflow/logs/.

Usage:
  python3 tools/workflow/dispatch.py                  # one item
  python3 tools/workflow/dispatch.py --max-items 5
  python3 tools/workflow/dispatch.py --item T-007
  python3 tools/workflow/dispatch.py --dry-run        # show what would run
Options:
  --base main
  --implementer dev-workflow:implementer   --reviewer dev-workflow:reviewer
  --max-rounds 2      times an item can be sent back before it goes to needs_input
  --timeout 60        minutes per agent run, and per check command
  --push              pull the base branch before each item; push it after each
                      change, and push the branch of an item left for you
  --remote origin
  --claude PATH       the Claude Code command (default: claude)
  --claude-args "..." arguments for every agent run, replacing the default
                      "--permission-mode acceptEdits" (file edits allowed; commands
                      need allow rules in the project's .claude/settings.json)

Exit codes: 0 done or nothing ready, 1 stopped on a problem, 2 could not start.
"""
import argparse
import datetime
import json
import os
import re
import shlex
import subprocess
import sys

sys.dont_write_bytecode = True  # no __pycache__ in the project's tools folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backlog_guard  # noqa: E402
from next_task import (DEFAULT_FILE, BacklogError, find_item, read_backlog,  # noqa: E402
                       ready_items, validate, write_backlog)
from set_status import set_status  # noqa: E402

PROGRESS_FILE = "tasks/progress.md"
REVIEWS_DIR = "tasks/reviews"

IMPLEMENT_PROMPT = """Implement backlog item {iid}: {title}.
You are running unattended on branch {branch}, which the dispatcher made from {base}. \
Nobody will answer questions: if you need a decision, record it and set the item to needs_input \
as your instructions say. Do not switch branches, merge or push."""

FIX_PROMPT = """The reviewer asked for changes to backlog item {iid}: {title}.
Read "Round {round}" in {reviews}/{iid}.md and fix every numbered finding. Then finish the item \
as your instructions say: verify steps, checks, set in_review, commit.
You are running unattended on branch {branch}. Nobody will answer questions. \
Do not switch branches, merge or push."""

REVIEW_PROMPT = """Review backlog item {iid}: {title}, on branch {branch}. \
The changes to review are `git diff {base}...HEAD`.
This is review round {round}; earlier rounds, if any, are in {reviews}/{iid}.md.
The automatic checks passed (backlog_guard.py and the backlog's "checks" commands).
backlog_guard.py warnings for you to judge:
{warnings}
Do not change, create or delete any file, and do not commit. \
End your answer with a line that says exactly VERDICT: APPROVE or VERDICT: CHANGES."""

VERDICT = re.compile(r"VERDICT:\s*\**\s*(APPROVE|CHANGES)\b")
_MISSING = object()


class DispatchError(Exception):
    """A problem a person has to look at: the dispatcher stops."""


def git(*args, check=True):
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise DispatchError(f"git {' '.join(args)} failed: {(r.stderr or r.stdout).strip()}")
    return r


def out(*args):
    return git(*args).stdout.strip()


def is_dirty():
    return bool(out("status", "--porcelain"))


def commit_all(message):
    if not is_dirty():
        return False
    git("add", "-A")
    git("commit", "-q", "-m", message)
    return True


def branch_exists(name):
    return git("rev-parse", "--verify", "--quiet", f"refs/heads/{name}", check=False).returncode == 0


def parse_verdict(text):
    found = VERDICT.findall(text or "")
    return found[-1] if found else None


# ---------------------------------------------------------------- merging the backlog

def _pick(base, preferred, other, prefer_other=False):
    if preferred == other or other == base:
        return preferred
    if preferred == base:
        return other
    return other if prefer_other else preferred


def _merge_notes(base, preferred, other):
    if preferred == other or other == base:
        return preferred
    if preferred == base:
        return other
    lines = [] if preferred is _MISSING else str(preferred).splitlines()
    extra = [] if other is _MISSING else [l for l in str(other).splitlines() if l not in lines]
    return "\n".join(lines + extra)


def merge_backlogs(base, preferred, other, item_id=None):
    """Three-way merge of two versions of the backlog, field by field.

    Where both sides changed the same field, the preferred side wins, except
    the status of item_id, which comes from the other side. Notes changed on
    both sides are combined, so no note is lost."""
    base = base or {"items": []}

    def index(data):
        return {i["id"]: i for i in data.get("items", []) if isinstance(i, dict) and "id" in i}

    b, p, o = index(base), index(preferred), index(other)
    items = []
    for item_id_ in list(p) + [i for i in o if i not in p]:
        bi, pi, oi = b.get(item_id_), p.get(item_id_), o.get(item_id_)
        if pi is None:
            if bi is None:  # added on the other side; otherwise it was removed on the preferred side
                items.append(oi)
            continue
        if oi is None:
            items.append(pi)
            continue
        bi = bi or {}
        merged = {}
        for key in list(pi) + [k for k in oi if k not in pi]:
            args = (bi.get(key, _MISSING), pi.get(key, _MISSING), oi.get(key, _MISSING))
            if key == "notes":
                value = _merge_notes(*args)
            else:
                value = _pick(*args, prefer_other=(item_id_ == item_id and key == "status"))
            if value is not _MISSING:
                merged[key] = value
        items.append(merged)

    result = {}
    for key in list(preferred) + [k for k in other if k not in preferred]:
        if key == "items":
            result["items"] = items
            continue
        value = _pick(base.get(key, _MISSING), preferred.get(key, _MISSING), other.get(key, _MISSING))
        if value is not _MISSING:
            result[key] = value
    result.setdefault("items", items)
    return result


def _stage_json(n, path):
    r = git("show", f":{n}:{path}", check=False)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return None


def merge_ref(ref, message, item_id=None, preferred="theirs"):
    """Merge ref into the current branch.

    A conflict in the backlog is merged item by item (merge_backlogs, with the
    preferred side winning); in progress.md the preferred side is kept. Any
    other conflict aborts the merge. Returns None on success, otherwise the
    list of files that could not be merged."""
    r = git("merge", "--no-ff", "-m", message, ref, check=False)
    if r.returncode == 0:
        return None
    conflicted = out("diff", "--name-only", "--diff-filter=U").splitlines()
    if not conflicted:
        git("merge", "--abort", check=False)
        raise DispatchError(f"git merge {ref} failed: {(r.stderr or r.stdout).strip()}")
    stage = {"ours": 2, "theirs": 3}
    other = "ours" if preferred == "theirs" else "theirs"
    unresolved = []
    for path in conflicted:
        if path == DEFAULT_FILE:
            base, pref, oth = _stage_json(1, path), _stage_json(stage[preferred], path), _stage_json(stage[other], path)
            if pref is None or oth is None:
                unresolved.append(path)
                continue
            write_backlog(merge_backlogs(base, pref, oth, item_id), path)
        elif path == PROGRESS_FILE:
            if git("checkout", f"--{preferred}", "--", path, check=False).returncode != 0:
                unresolved.append(path)
                continue
        else:
            unresolved.append(path)
            continue
        git("add", path)
    if unresolved:
        git("merge", "--abort")
        return unresolved
    git("commit", "-q", "--no-edit")
    return None


# ---------------------------------------------------------------- the dispatcher

class Dispatcher:
    def __init__(self, args):
        self.a = args
        self.checks = []
        self.logdir = os.path.join(out("rev-parse", "--absolute-git-dir"), "dev-workflow", "logs")

    def say(self, message):
        print(f"[dispatch] {message}", flush=True)

    # agents and checks

    def run_agent(self, agent, prompt, label):
        cmd = [self.a.claude, "-p", prompt, "--agent", agent, *shlex.split(self.a.claude_args)]
        os.makedirs(self.logdir, exist_ok=True)
        log = os.path.join(self.logdir, f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{label}.log")
        self.say(f"running {agent} ({label}); log: {log}")
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=self.a.timeout * 60)
            code, stdout, stderr = r.returncode, r.stdout, r.stderr
        except subprocess.TimeoutExpired as e:
            def text(v):
                return v.decode(errors="replace") if isinstance(v, bytes) else (v or "")
            code, stdout, stderr = f"timeout after {self.a.timeout} min", text(e.stdout), text(e.stderr)
        except FileNotFoundError:
            raise DispatchError(f"'{self.a.claude}' not found; pass --claude with the path to Claude Code")
        with open(log, "w", encoding="utf-8") as f:
            f.write(f"$ {shlex.join(cmd)}\nexit: {code}\n\n--- stdout\n{stdout}\n--- stderr\n{stderr}\n")
        return code, stdout, log

    def run_checks(self):
        failures = []
        for cmd in self.checks:
            try:
                r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=self.a.timeout * 60)
                ok, output = r.returncode == 0, (r.stdout + r.stderr)
            except subprocess.TimeoutExpired:
                ok, output = False, f"timed out after {self.a.timeout} min"
            if not ok:
                tail = "\n".join(output.strip().splitlines()[-40:])
                failures.append(f"The check `{cmd}` failed:\n```\n{tail}\n```")
        return failures

    # backlog on the current branch

    def item_here(self, iid):
        try:
            return find_item(read_backlog()["items"], iid) or {}
        except BacklogError:
            return {}

    def record_on_base(self, iid, status, notes):
        git("checkout", "-q", self.a.base)
        data = read_backlog()
        item = find_item(data["items"], iid)
        item["status"] = status
        if notes is not None:
            item["notes"] = notes
        write_backlog(data)
        commit_all(f"{iid}: {status}")
        self.push(self.a.base)

    def leave(self, iid, status, note=None):
        """Leave the item for the user: its status and notes go to the base branch."""
        notes = self.item_here(iid).get("notes", "")
        if note:
            notes = f"{notes.rstrip()}\n{note}".strip()
        commit_all(f"{iid}: work in progress")
        branch = f"item/{iid}"
        self.record_on_base(iid, status, notes)
        self.push(branch)
        self.say(f"{iid}: left as {status}; its work is on branch {branch}")
        return status

    def save_review(self, iid, round_no, verdict, text):
        os.makedirs(REVIEWS_DIR, exist_ok=True)
        heading = "approved" if verdict == "APPROVE" else "changes requested"
        with open(os.path.join(REVIEWS_DIR, f"{iid}.md"), "a", encoding="utf-8") as f:
            f.write(f"\n## Round {round_no}: {heading} ({datetime.date.today()})\n\n{text.strip()}\n")

    # one item

    def review(self, item, round_no):
        """Return (verdict, text); verdict is None when no usable review came back."""
        iid = item["id"]
        try:
            errors, warnings = backlog_guard.check(self.a.base, DEFAULT_FILE)
        except backlog_guard.GuardError as e:
            return None, f"backlog_guard.py could not run: {e}"
        findings = []
        if errors:
            findings.append("backlog_guard.py found changes agents may not make:\n"
                            + "\n".join(f"- {e}" for e in errors))
        findings += self.run_checks()
        git("clean", "-fdq")
        if findings:
            return "CHANGES", ("The automatic checks failed, so the reviewer was not run.\n\n"
                               + "\n\n".join(f"{n}. {f}" for n, f in enumerate(findings, 1)))

        head = out("rev-parse", "HEAD")
        prompt = REVIEW_PROMPT.format(
            iid=iid, title=item["title"], branch=f"item/{iid}", base=self.a.base, round=round_no,
            reviews=REVIEWS_DIR, warnings="\n".join(f"- {w}" for w in warnings) or "- none")
        code, stdout, log = self.run_agent(self.a.reviewer, prompt, f"{iid}-reviewer-{round_no}")
        changed = out("rev-parse", "HEAD") != head or bool(out("status", "--porcelain", "--untracked-files=no"))
        if changed:
            git("reset", "-q", "--hard", head)
        git("clean", "-fdq")
        if changed:
            return None, (f"The reviewer changed files, which it must not do. Its changes were discarded "
                          f"and its review was not used; log: {log}")
        verdict = parse_verdict(stdout)
        if verdict is None:
            return None, f"The reviewer gave no verdict (exit {code}); log: {log}"
        return verdict, stdout

    def finish(self, item):
        iid, branch = item["id"], f"item/{item['id']}"
        set_status(iid, "done", "Approved by the reviewer.")
        commit_all(f"{iid}: approved by the reviewer")
        git("checkout", "-q", self.a.base)
        bad = merge_ref(branch, f"{iid}: {item['title']} (merge {branch})", item_id=iid, preferred="ours")
        if bad:
            self.record_on_base(iid, "blocked", (self.item_here(iid).get("notes", "") + "\n"
                                f"Approved, but merging {branch} failed: conflicts in {', '.join(bad)}.").strip())
            return "blocked"
        git("branch", "-q", "-d", branch)
        self.push(self.a.base)
        self.say(f"{iid}: done and merged into {self.a.base}")
        return "done"

    def process(self, item):
        iid, base, branch = item["id"], self.a.base, f"item/{item['id']}"
        if branch_exists(branch):
            self.say(f"{iid}: reusing branch {branch}")
            git("checkout", "-q", branch)
            bad = merge_ref(base, f"Merge {base} into {branch}", preferred="theirs")
            if bad:
                return self.leave(iid, "blocked", f"Could not merge {base} into {branch}: conflicts in {', '.join(bad)}.")
        else:
            git("checkout", "-q", "-b", branch, base)
        set_status(iid, "in_progress")
        commit_all(f"{iid}: start")

        sent_back = 0
        while True:
            round_no = sent_back + 1
            template = IMPLEMENT_PROMPT if sent_back == 0 else FIX_PROMPT
            prompt = template.format(iid=iid, title=item["title"], branch=branch, base=base,
                                     round=round_no - 1, reviews=REVIEWS_DIR)
            code, _, log = self.run_agent(self.a.implementer, prompt, f"{iid}-implementer-{round_no}")
            commit_all(f"{iid}: changes the implementer left uncommitted")
            status = self.item_here(iid).get("status")
            if status in ("needs_input", "blocked"):
                return self.leave(iid, status)
            if status != "in_review":
                self.leave(iid, "blocked", f"The implementer stopped without setting in_review "
                                           f"(exit {code}); log: {log}")
                if code != 0:
                    return "stop"  # likely a problem with Claude Code itself: don't run every item into it
                return "blocked"

            verdict, text = self.review(item, round_no)
            if verdict is None:
                return self.leave(iid, "blocked", text)
            self.save_review(iid, round_no, verdict, text)
            if verdict == "APPROVE":
                return self.finish(item)
            sent_back += 1
            if sent_back > self.a.max_rounds:
                set_status(iid, "needs_input", f"The reviewer asked for changes {sent_back} times; "
                                               f"see {REVIEWS_DIR}/{iid}.md on branch {branch}.")
                commit_all(f"{iid}: review round {round_no}: changes requested, sent to the user")
                return self.leave(iid, "needs_input")
            set_status(iid, "in_progress")
            commit_all(f"{iid}: review round {round_no}: changes requested")

    # the loop

    def push(self, ref):
        if self.a.push:
            git("push", "-q", self.a.remote, ref)

    def pull(self):
        git("fetch", "-q", self.a.remote, self.a.base)
        ref = f"{self.a.remote}/{self.a.base}"
        bad = merge_ref(ref, f"Merge {ref}", preferred="theirs")
        if bad:
            raise DispatchError(f"could not merge {ref}: conflicts in {', '.join(bad)}")

    def next_item(self):
        try:
            data = read_backlog()
        except BacklogError as e:
            raise DispatchError(str(e))
        errors = validate(data)
        if errors:
            raise DispatchError(f"{DEFAULT_FILE} has problems; run next_task.py --check:\n  "
                                + "\n  ".join(errors))
        self.checks = data.get("checks", [])
        if self.a.item:
            item = find_item(data["items"], self.a.item)
            if item is None:
                raise DispatchError(f"no item {self.a.item} in {DEFAULT_FILE}")
            if item["status"] != "ready":
                raise DispatchError(f"{self.a.item} is {item['status']}, not ready")
            return item
        ready = ready_items(data["items"])
        return ready[0] if ready else None

    def run(self):
        handled = 0
        while handled < self.a.max_items:
            if self.a.push and not self.a.dry_run:
                self.pull()
            item = self.next_item()
            if item is None:
                self.say("nothing ready: items are waiting on dependencies, on you, or on refinement")
                break
            if self.a.dry_run:
                self.say(f"next item: {item['id']}: {item['title']}")
                self.say(f"would run: {self.a.claude} -p <prompt> --agent {self.a.implementer} {self.a.claude_args}".rstrip())
                self.say(f"then the guard, the checks {self.checks or '(none)'} and {self.a.reviewer}")
                break
            try:
                result = self.process(item)
            except DispatchError:
                if not is_dirty():
                    git("checkout", "-q", self.a.base, check=False)
                raise
            handled += 1
            if result == "stop":
                self.say("stopping: the implementer exited with an error; check the log above")
                return 1
            if self.a.item:
                break
        return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", default="main")
    p.add_argument("--item", help="work on this item instead of the next ready one")
    p.add_argument("--max-items", type=int, default=1)
    p.add_argument("--max-rounds", type=int, default=2)
    p.add_argument("--timeout", type=int, default=60, help="minutes")
    p.add_argument("--implementer", default="dev-workflow:implementer")
    p.add_argument("--reviewer", default="dev-workflow:reviewer")
    p.add_argument("--push", action="store_true")
    p.add_argument("--remote", default="origin")
    p.add_argument("--claude", default="claude")
    p.add_argument("--claude-args", default="--permission-mode acceptEdits")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    try:
        os.chdir(out("rev-parse", "--show-toplevel"))
        if is_dirty():
            print("error: the working tree has uncommitted or untracked files. Run the dispatcher "
                  "in a clean clone that nobody edits while it runs.", file=sys.stderr)
            return 2
        if out("rev-parse", "--abbrev-ref", "HEAD") != args.base:
            git("checkout", "-q", args.base)
    except DispatchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    try:
        return Dispatcher(args).run()
    except DispatchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
