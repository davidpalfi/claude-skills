#!/usr/bin/env python3
"""Run backlog items through the implementer and reviewer agents, one at a time.

For each item (the next ready one, or the one named with --item):
  1. Create the branch item/<id> from the base branch, or reuse it if it exists.
  2. Run the implementer agent. It works on the branch and ends by setting the
     item to in_review, needs_input or blocked.
  3. Run backlog_guard.py and the backlog's "checks" commands.
  4. Run the reviewer agent. Its answer has the sections "Must fix",
     "Pre-existing", "Disputes" and "Suggestions", and ends with VERDICT:
     APPROVE or VERDICT: CHANGES. It is saved in tasks/reviews/<id>.md.
  5. APPROVE: set the item to done and merge the branch into the base branch.
     CHANGES: send the item back to the implementer (step 2), at most
     --max-rounds times; after that the item goes to needs_input.
Keeping reviews to the item's scope:
  - Only "Must fix" findings send an item back; CHANGES with none counts as APPROVE.
  - "Pre-existing" problems (in code the item didn't change) become draft items
    on the base branch, for refinement.
  - Later rounds review only the fix commits (git diff <reviewed commit>..HEAD)
    and whether the earlier findings were fixed. Files the fixes changed that no
    finding mentions are flagged to the reviewer.
  - The implementer may dispute a finding; if the reviewer upholds it, the item
    goes straight to needs_input for the user to decide.
An item that ends in needs_input or blocked gets that status and its notes on
the base branch, and the next item starts. Its work stays on its branch, which
is reused when the item is ready again.

Run it from the project root, in a clone nobody edits while it runs, that Claude Code
trusts (open `claude` there once and accept the trust prompt). Agent
output is logged in .git/dev-workflow/logs/. Commands an agent was denied
(no allow rule in .claude/settings.json) are printed after its run and added
to the notes of an item it could not finish.

Usage:
  python3 tools/workflow/dispatch.py                  # one item
  python3 tools/workflow/dispatch.py --max-items 5
  python3 tools/workflow/dispatch.py --item T-007
  python3 tools/workflow/dispatch.py --dry-run        # show what would run
Options:
  --base main
  --implementer dev-workflow:implementer   --reviewer dev-workflow:reviewer
  --max-rounds 1      times an item can be sent back before it goes to needs_input
  --implementer-turns 150, --reviewer-turns 60
                      turn limit for each agent run (0: none); an implementer that
                      runs out leaves its item blocked, as probably too big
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
import shutil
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

IMPLEMENT_PROMPT = """Start by loading the dev-workflow:working-from-specs skill with the Skill tool, unless its text is already in your context.
Implement backlog item {iid}: {title}.
You are running unattended on branch {branch}, which the dispatcher made from {base}. \
Nobody will answer questions: if you need a decision, record it and set the item to needs_input \
as your instructions say. Do not switch branches, merge or push."""

FIX_PROMPT = """Start by loading the dev-workflow:working-from-specs skill with the Skill tool, unless its text is already in your context.
The reviewer asked for changes to backlog item {iid}: {title}.
Read "Round {round}" in {reviews}/{iid}.md. For each finding under "Must fix", either fix it or, \
if you are sure it is wrong, dispute it: give the finding number and your reason in the note you add \
when you set the item to in_review. Change only what the findings require: no refactoring and no \
other improvements. "Pre-existing" and "Suggestions" are not yours to act on. Then finish the item \
as your instructions say: verify steps, checks, set in_review, commit.
You are running unattended on branch {branch}. Nobody will answer questions. \
Do not switch branches, merge or push."""

REVIEW_PROMPT = """Start by loading the dev-workflow:working-from-specs skill with the Skill tool, unless its text is already in your context.
Review backlog item {iid}: {title}, on branch {branch}. \
The changes to review are `git diff {base}...HEAD`.
This is review round {round}; earlier rounds, if any, are in {reviews}/{iid}.md.
The automatic checks passed (backlog_guard.py and the backlog's "checks" commands).
Warnings for you to judge:
{warnings}
Do not change, create or delete any file, and do not commit. Answer in the format your \
instructions give, and end with a line that says exactly VERDICT: APPROVE or VERDICT: CHANGES."""

FOLLOWUP_PROMPT = """Start by loading the dev-workflow:working-from-specs skill with the Skill tool, unless its text is already in your context.
Follow-up review of backlog item {iid}: {title}, on branch {branch}. \
This is review round {round}.
In round {prev} you reviewed commit {sha}; that review is under "Round {prev}" in {reviews}/{iid}.md. \
Check only:
1. Each "Must fix" finding of round {prev} is fixed. If the implementer disputed one (see the item's \
notes), rule on it under "## Disputes": upheld or withdrawn, with your reason.
2. Problems introduced by the fix commits: `git diff {sha}..HEAD`.
Do not raise findings about code that was already there in round {prev}: it has been reviewed.
The automatic checks passed. Warnings for you to judge:
{warnings}
Do not change, create or delete any file, and do not commit. Answer in the format your \
instructions give, and end with a line that says exactly VERDICT: APPROVE or VERDICT: CHANGES."""

VERDICT = re.compile(r"VERDICT:\s*\**\s*(APPROVE|CHANGES)\b")
SECTION = re.compile(r"^#{1,6}\s*(must fix|pre-existing|disputes|suggestions)\b.*$", re.IGNORECASE | re.MULTILINE)
ENTRY = re.compile(r"^\s*(?:\d+[.)]|[-*])\s+(.*)$")
ROUND_HEADING = re.compile(r"^## Round (\d+)", re.MULTILINE)
TURN_LIMIT = re.compile(r"max[-_ ]turns|maximum number of turns", re.IGNORECASE)
_MISSING = object()


SEPARATORS = {";", "&&", "||", "|", "|&", "&", "\n", "(", ")", ";;"}
REDIRECTS = {">", ">>", "<", "<<", "<<<", ">&", "<&", "&>", "&>>", ">|"}
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1")


def command_parts(command):
    """Split a shell command line into its simple commands, without redirections or heredoc bodies.

    Returns None when the line can't be parsed (for example unbalanced quotes)."""
    lines, kept, end = command.split("\n"), [], None
    for line in lines:
        if end is not None:
            if line.strip() == end:
                end = None
            continue
        kept.append(line)
        m = HEREDOC.search(line)
        if m:
            end = m.group(2)
    lexer = shlex.shlex("\n".join(kept), posix=True, punctuation_chars=";&|()<>\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    parts, words, skip = [], [], False
    for t in tokens:
        if skip:
            skip = False
            continue
        if t in SEPARATORS or ("<" not in t and ">" not in t and set(t) <= set(";&|\n()")):
            if words:
                parts.append(" ".join(words))
            words = []
        elif t in REDIRECTS or set(t) <= set("<>&|"):
            if words and words[-1].isdigit():  # 2>&1, 2>/dev/null
                words.pop()
            skip = True
        else:
            words.append(t)
    if words:
        parts.append(" ".join(words))
    return parts


def bash_allow_rules(root="."):
    """The Bash patterns the project's .claude/settings.json and settings.local.json allow."""
    rules = []
    for name in ("settings.json", "settings.local.json"):
        try:
            with open(os.path.join(root, ".claude", name), encoding="utf-8") as f:
                allow = json.load(f).get("permissions", {}).get("allow", [])
        except (OSError, ValueError, AttributeError):
            continue
        for rule in allow if isinstance(allow, list) else []:
            if rule in ("Bash", "Bash(*)"):
                rules.append("*")
            elif isinstance(rule, str) and rule.startswith("Bash(") and rule.endswith(")"):
                rules.append(rule[5:-1])
    return rules


def is_allowed(part, rules):
    """Roughly how Claude Code matches one simple command against Bash(...) allow rules:
    `*` matches anything, `prefix:*` and `prefix *` match the prefix with or without arguments."""
    for rule in rules:
        if rule.endswith(":*"):
            pattern = re.escape(rule[:-2]) + ".*"
        elif rule.endswith(" *"):
            pattern = "(?:" + re.escape(rule[:-2]).replace(r"\*", ".*") + ")(?: .*)?"
        else:
            pattern = re.escape(rule).replace(r"\*", ".*")
        if re.fullmatch(pattern, part, re.DOTALL):
            return True
    return False


def folder_trusted(root):
    """Whether Claude Code has trusted this folder (or a folder above it).

    Returns True, False, or None when Claude Code's config can't be read. In a folder that isn't
    trusted, the project's .claude/settings.json is not applied, so its allow rules don't count."""
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    path = os.path.join(config_dir, ".claude.json") if config_dir else os.path.expanduser("~/.claude.json")
    try:
        with open(path, encoding="utf-8") as f:
            projects = json.load(f).get("projects")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(projects, dict):
        return None
    trusted = set()
    for folder, entry in projects.items():
        if isinstance(entry, dict) and entry.get("hasTrustDialogAccepted"):
            trusted.update({os.path.abspath(folder), os.path.realpath(folder)})
    for start in {os.path.abspath(root), os.path.realpath(root)}:
        folder = start
        while True:
            if folder in trusted:
                return True
            parent = os.path.dirname(folder)
            if parent == folder:
                break
            folder = parent
    return False


class AgentRun:
    """What one agent run returned. text is its final answer."""

    def __init__(self, code, stdout, stderr, log):
        self.code, self.stderr, self.log = code, stderr, log
        self.text, self.denied, self.out_of_turns = stdout, [], False
        try:
            data = json.loads(stdout)
        except (json.JSONDecodeError, TypeError):
            data = None
        if isinstance(data, dict) and data.get("type") == "result":  # --output-format json
            self.text = data.get("result") or ""
            self.out_of_turns = data.get("subtype") == "error_max_turns"
            for d in data.get("permission_denials") or []:
                if not isinstance(d, dict):
                    continue
                tool, given = d.get("tool_name", "?"), d.get("tool_input") or {}
                what = f"{tool}: {given['command']}" if isinstance(given, dict) and "command" in given else tool
                if what not in self.denied:
                    self.denied.append(what)
        else:  # plain text, or a run cut off before its result
            self.out_of_turns = bool(TURN_LIMIT.search(f"{stdout}\n{stderr}"))

    def denied_note(self, agent, rules=None):
        """Which commands were denied. For Bash, only the parts no allow rule covers are shown;
        commands denied although a rule covers them are listed apart, since rules didn't apply."""
        if not self.denied:
            return ""
        rules = bash_allow_rules() if rules is None else rules
        missing, covered = [], []

        def add(where, x):
            x = x if len(x) <= 120 else x[:117] + "..."
            if x not in where:
                where.append(x)
        for d in self.denied:
            command = d[len("Bash: "):] if d.startswith("Bash: ") else None
            parts = command_parts(command) if command is not None else None
            if not parts:
                add(missing, d)
                continue
            uncovered = [x for x in parts if not is_allowed(x, rules)]
            for x in uncovered:
                add(missing, x)
            if not uncovered:
                add(covered, command)

        def listing(items):
            more = f" and {len(items) - 15} more" if len(items) > 15 else ""
            return ", ".join(f"`{x}`" for x in items[:15]) + more
        text = f"The {agent} was denied {len(self.denied)} command(s)."
        if missing:
            text += f" Not covered by an allow rule in .claude/settings.json: {listing(missing)}."
        if covered:
            text += (f" Denied although an allow rule covers them: {listing(covered)}. The allow rules "
                     "were not applied: is this folder trusted in Claude Code (open `claude` here once and "
                     "accept), or does a deny or ask rule in your user or local settings override them?")
        return text + " The full commands are in the log."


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


def parse_sections(text):
    """Split a review into its sections: {"must fix": [entries], "pre-existing": [...], ...}.

    Only sections that appear are returned. Each entry is a numbered or bulleted
    item with its continuation lines; "None." gives an empty list."""
    sections = {}
    matches = list(SECTION.finditer(text or ""))
    for n, m in enumerate(matches):
        end = matches[n + 1].start() if n + 1 < len(matches) else len(text)
        entries = []
        for line in text[m.end():end].splitlines():
            if VERDICT.search(line):
                break
            hit = ENTRY.match(line)
            if hit:
                entries.append(hit.group(1).strip())
            elif line.strip() and entries:
                entries[-1] += "\n" + line.strip()
        sections[m.group(1).lower()] = entries
    return sections


def upheld_disputes(sections):
    return [e for e in sections.get("disputes", []) if re.search(r"\bupheld\b", e, re.IGNORECASE)]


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
        self.found = []  # pre-existing problems reported while reviewing the current item
        self.logdir = os.path.join(out("rev-parse", "--absolute-git-dir"), "dev-workflow", "logs")

    def say(self, message):
        print(f"[dispatch] {message}", flush=True)

    # agents and checks

    def run_agent(self, agent, prompt, label, max_turns=0):
        """Run one agent. Returns an AgentRun."""
        cmd = [self.a.claude, "-p", prompt, "--agent", agent, "--output-format", "json"]
        if max_turns:
            cmd += ["--max-turns", str(max_turns)]
        cmd += shlex.split(self.a.claude_args)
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
        run = AgentRun(code, stdout, stderr, log)
        if run.text != stdout:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"\n--- answer\n{run.text}\n")
        if run.denied:
            self.say(f"{label}: {run.denied_note('agent')} Add allow rules for what it needs.")
        return run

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

    def file_findings(self, iid):
        """On the base branch, add each pre-existing problem the reviewer reported as a draft item."""
        if not self.found:
            return
        found, self.found = self.found, []
        data = read_backlog()
        items = data["items"]
        known = "\n".join(i.get("notes", "") for i in items if isinstance(i, dict))
        numbers = [int(m.group(1)) for i in items if isinstance(i, dict)
                   for m in [re.search(r"(\d+)$", str(i.get("id", "")))] if m]
        prefix = next((m.group(1) for i in items for m in [re.match(r"(\D*)\d+$", str(i.get("id", "")))] if m), "T-")
        priority = max([i.get("priority", 1) for i in items if isinstance(i.get("priority"), int)] or [1])
        added = 0
        for text in found:
            if text in known:
                continue
            numbers.append(max(numbers or [0]) + 1)
            title = re.sub(r"\s+", " ", text.splitlines()[0]).strip("`* ")
            items.append({
                "id": f"{prefix}{numbers[-1]:03d}",
                "title": title if len(title) <= 80 else title[:77] + "...",
                "requirements": [],
                "priority": priority,
                "depends_on": [],
                "status": "draft",
                "verify": ["check: decide in refinement"],
                "notes": f"Pre-existing problem the reviewer found while reviewing {iid}:\n{text}",
            })
            known += "\n" + text
            added += 1
        if added:
            write_backlog(data)
            commit_all(f"{iid}: {added} pre-existing problem(s) from the review, as draft items")
            self.push(self.a.base)
            self.say(f"{iid}: added {added} draft item(s) for pre-existing problems")

    def review_rounds_so_far(self, iid):
        path = os.path.join(REVIEWS_DIR, f"{iid}.md")
        if not os.path.exists(path):
            return 0
        with open(path, encoding="utf-8") as f:
            return max([int(n) for n in ROUND_HEADING.findall(f.read())] or [0])

    def save_review(self, iid, round_no, verdict, text, sha=None):
        os.makedirs(REVIEWS_DIR, exist_ok=True)
        heading = "approved" if verdict == "APPROVE" else "changes requested"
        reviewed = f"Reviewed commit: {sha}\n\n" if sha else ""
        with open(os.path.join(REVIEWS_DIR, f"{iid}.md"), "a", encoding="utf-8") as f:
            f.write(f"\n## Round {round_no}: {heading} ({datetime.date.today()})\n\n{reviewed}{text.strip()}\n")

    def unmentioned_files(self, since, previous_review):
        """Files the fix commits changed that no finding of the previous review mentions."""
        changed = out("diff", "--name-only", f"{since}..HEAD").splitlines()
        return [path for path in changed
                if not path.startswith("tasks/")
                and path not in previous_review and os.path.basename(path) not in previous_review]

    # one item

    def gate(self):
        """The guard and the checks. Returns ("passed", warnings), ("failed", review text with the
        findings) or ("error", why the guard could not run)."""
        try:
            errors, warnings = backlog_guard.check(self.a.base, DEFAULT_FILE)
        except backlog_guard.GuardError as e:
            return "error", f"backlog_guard.py could not run: {e}"
        findings = []
        if errors:
            findings.append("backlog_guard.py found changes agents may not make:\n"
                            + "\n".join(f"- {e}" for e in errors))
        findings += self.run_checks()
        git("clean", "-fdq")
        if findings:
            return "failed", ("The automatic checks failed, so the reviewer was not run.\n\n## Must fix\n"
                              + "\n\n".join(f"{n}. {f}" for n, f in enumerate(findings, 1)))
        return "passed", warnings

    def review_prompt(self, item, round_no, last, warnings):
        iid = item["id"]
        common = dict(iid=iid, title=item["title"], branch=f"item/{iid}", base=self.a.base, round=round_no,
                      reviews=REVIEWS_DIR)
        if last:
            prev_round, prev_sha, prev_text = last
            warnings = warnings + [f"changed in the fix commits, but no finding of round {prev_round} mentions it: {p}"
                                   for p in self.unmentioned_files(prev_sha, prev_text)]
            return FOLLOWUP_PROMPT.format(prev=prev_round, sha=prev_sha,
                                          warnings="\n".join(f"- {w}" for w in warnings) or "- none", **common)
        return REVIEW_PROMPT.format(warnings="\n".join(f"- {w}" for w in warnings) or "- none", **common)

    def judge(self, answer, head, no_verdict, denied=""):
        """Check that the reviewer changed nothing since head, then read its answer.

        Returns (verdict, text, sha) as review() does. no_verdict explains a missing verdict."""
        changed = out("rev-parse", "HEAD") != head or bool(out("status", "--porcelain", "--untracked-files=no"))
        if changed:
            git("reset", "-q", "--hard", head)
        git("clean", "-fdq")
        if changed:
            return None, ("The reviewer changed files, which it must not do. Its changes were discarded "
                          f"and its review was not used. {no_verdict}").strip(), None
        verdict = parse_verdict(answer)
        if verdict is None:
            return None, " ".join(filter(None, ["The reviewer gave no verdict.", no_verdict, denied])), None
        sections = parse_sections(answer)
        self.found += [e for e in sections.get("pre-existing", []) if e not in self.found]
        text = answer
        if denied:
            text += f"\n\n(Dispatcher: {denied})"
        if upheld_disputes(sections):
            verdict = "DISPUTE"
        elif verdict == "CHANGES" and "must fix" in sections and not sections["must fix"]:
            verdict = "APPROVE"
            text += "\n\n(The dispatcher approved: a send-back needs at least one \"Must fix\" finding.)"
        return verdict, text, head

    def review(self, item, round_no, last=None):
        """Review the branch. last is (round, commit, text) of the previous review in this run, if any.

        Returns (verdict, text, sha). verdict is APPROVE, CHANGES, DISPUTE (the reviewer upheld a
        finding the implementer disputed) or None (no usable review)."""
        iid = item["id"]
        result, payload = self.gate()
        if result == "error":
            return None, payload, None
        if result == "failed":
            return "CHANGES", payload, None
        head = out("rev-parse", "HEAD")
        prompt = self.review_prompt(item, round_no, last, payload)
        run = self.run_agent(self.a.reviewer, prompt, f"{iid}-reviewer-{round_no}", self.a.reviewer_turns)
        why = f"(exit {run.code}){' It ran out of turns.' if run.out_of_turns else ''} Log: {run.log}"
        return self.judge(run.text, head, why, run.denied_note("reviewer"))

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

    def prepare(self, item):
        """Create or reuse the item's branch and mark the item in progress. Returns the first review
        round's number, or a final status if the branch could not be brought up to date."""
        iid, base, branch = item["id"], self.a.base, f"item/{item['id']}"
        self.found = []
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
        return self.review_rounds_so_far(iid) + 1  # review rounds from earlier runs keep their numbers

    def implement_prompt(self, item, round_no, sent_back):
        iid, branch = item["id"], f"item/{item['id']}"
        if sent_back:
            return FIX_PROMPT.format(iid=iid, title=item["title"], branch=branch, round=round_no - 1,
                                     reviews=REVIEWS_DIR)
        return IMPLEMENT_PROMPT.format(iid=iid, title=item["title"], branch=branch, base=self.a.base)

    def after_implementer(self, iid, code=0, out_of_turns=False, turns=0, denied="", log_note=""):
        """Commit what the implementer left and read the status it set. Returns a final status
        ("stop" for a failed run), or None when the item is in_review and goes on to the gate."""
        commit_all(f"{iid}: changes the implementer left uncommitted")
        status = self.item_here(iid).get("status")
        if status in ("needs_input", "blocked"):
            return self.leave(iid, status, denied or None)
        if status == "in_review":
            return None
        if turns and out_of_turns:
            return self.leave(iid, "blocked", " ".join(filter(None, [
                f"The implementer ran out of turns ({turns}); the item is probably too big: split it.",
                denied, log_note])))
        self.leave(iid, "blocked", " ".join(filter(None, [
            f"The implementer stopped without setting in_review (exit {code}).", denied, log_note])))
        if code != 0:
            return "stop"  # likely a problem with Claude Code itself: don't run every item into it
        return "blocked"

    def settle(self, item, round_no, verdict, text, sha, sent_back):
        """Record one review round. Returns (result, sent_back): result is a final status, or "fix"
        when the item goes back to the implementer."""
        iid, branch = item["id"], f"item/{item['id']}"
        if verdict is None:
            return self.leave(iid, "blocked", text), sent_back
        self.save_review(iid, round_no, "APPROVE" if verdict == "APPROVE" else "CHANGES", text, sha)
        if verdict == "APPROVE":
            return self.finish(item), sent_back
        if verdict == "DISPUTE":
            set_status(iid, "needs_input", f"The implementer disputed a finding and the reviewer upheld it "
                                           f"in round {round_no}: you decide. See {REVIEWS_DIR}/{iid}.md "
                                           f"on branch {branch}.")
            commit_all(f"{iid}: review round {round_no}: disputed finding, sent to the user")
            return self.leave(iid, "needs_input"), sent_back
        sent_back += 1
        if sent_back > self.a.max_rounds:
            set_status(iid, "needs_input", f"The reviewer asked for changes {sent_back} times; "
                                           f"see {REVIEWS_DIR}/{iid}.md on branch {branch}.")
            commit_all(f"{iid}: review round {round_no}: changes requested, sent to the user")
            return self.leave(iid, "needs_input"), sent_back
        set_status(iid, "in_progress")
        commit_all(f"{iid}: review round {round_no}: changes requested")
        return "fix", sent_back

    def process(self, item):
        iid = item["id"]
        first = self.prepare(item)
        if isinstance(first, str):
            return first
        sent_back, last = 0, None  # last: (round, commit, text) of the latest reviewer verdict in this run
        while True:
            round_no = first + sent_back
            run = self.run_agent(self.a.implementer, self.implement_prompt(item, round_no, sent_back),
                                 f"{iid}-implementer-{round_no}", self.a.implementer_turns)
            result = self.after_implementer(iid, run.code, run.out_of_turns, self.a.implementer_turns,
                                            run.denied_note("implementer"), f"Log: {run.log}")
            if result:
                return result
            verdict, text, sha = self.review(item, round_no, last)
            result, sent_back = self.settle(item, round_no, verdict, text, sha, sent_back)
            if result != "fix":
                return result
            if sha:  # a reviewer's verdict: later rounds only look at what changes after it
                last = (round_no, sha, text)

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
                self.file_findings(item["id"])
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


# ---------------------------------------------------------------- session mode

SESSION_HELP = """The dispatcher's steps for a Claude Code session that runs the agents itself, as subagents
(the dev-workflow:dispatching-the-backlog skill). The session runs the agents; this script does
everything else and decides every outcome, exactly as a full run does: it picks the item, makes the
branch, runs the guard and the checks, reads the reviewer's verdict, caps the send-backs, merges or
leaves the item for the user, and pushes.

  dispatch.py session start [--max-items N] [--push] [--item T-007] [--max-rounds 1] [--timeout 60]
  dispatch.py session implemented      after the implementer agent finished
  dispatch.py session reviewed FILE    after the reviewer agent finished; FILE holds its answer,
                                       unchanged (or - to read it from stdin)
  dispatch.py session next             after an item ended, to start the next one
  dispatch.py session status           where the run is

Every step prints what to do next, ending with an ACTION line: run-agent, next or done.
The run's state is in .git/dev-workflow/session.json. --timeout is minutes per agent run: an item
whose agent took longer is left for the user instead of going on (nothing stops the agent itself)."""


class SessionDispatcher(Dispatcher):
    """Runs the dispatcher one step at a time, between agent runs that a Claude Code session does."""

    def __init__(self, state):
        super().__init__(argparse.Namespace(**state["options"]))
        self.state = state
        self.found = state.get("found", [])
        self.path = os.path.join(os.path.dirname(self.logdir), "session.json")

    def save(self):
        self.state["found"] = self.found
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=2)

    @staticmethod
    def load():
        path = os.path.join(out("rev-parse", "--absolute-git-dir"), "dev-workflow", "session.json")
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            raise DispatchError("no dispatcher session here: start one with `dispatch.py session start`")

    # what the session does next

    def instruct(self, agent, prompt, then):
        self.save()
        print(f"ACTION: run-agent\nAGENT: {agent}\nTHEN: {then}\nPROMPT:\n{prompt}")

    def instruct_next(self):
        self.save()
        print("ACTION: next\nTHEN: python3 tools/workflow/dispatch.py session next")

    def instruct_done(self, why):
        self.state["item"] = None
        self.save()
        self.say(why)
        handled = self.state.get("results", [])
        if handled:
            self.say("this run: " + ", ".join(f"{iid} {result}" for iid, result in handled))
        print("ACTION: done")

    def item(self):
        iid = self.state.get("item")
        if not iid:
            raise DispatchError("no item in progress: run `dispatch.py session next`")
        found = self.item_here(iid)
        return {"id": iid, "title": found.get("title", self.state.get("title", ""))}

    def expect(self, phase):
        if self.state.get("phase") != phase:
            raise DispatchError(f"out of order: the run expects `session {self.state.get('phase') or 'next'}`, "
                                f"not this step. `dispatch.py session status` shows where it is.")

    def over_time(self):
        started = self.state.get("phase_started")
        if not started or not self.a.timeout:
            return None
        minutes = (datetime.datetime.now() - datetime.datetime.fromisoformat(started)).total_seconds() / 60
        if minutes > self.a.timeout:
            return f"The agent run took {minutes:.0f} minutes, over the {self.a.timeout}-minute limit."
        return None

    def end_item(self, result):
        iid = self.state["item"]
        self.file_findings(iid)
        self.state["results"] = self.state.get("results", []) + [[iid, result]]
        self.state.update(item=None, phase=None, last=None, head=None)
        if result == "stop":
            return self.instruct_done("stopping: the implementer's run failed; check it before going on")
        return self.instruct_next()

    def ask_implementer(self, item):
        self.state.update(phase="implemented", phase_started=datetime.datetime.now().isoformat())
        round_no = self.state["first"] + self.state["sent_back"]
        self.say(f"{item['id']}: {'fix round' if self.state['sent_back'] else 'implement'} (round {round_no})")
        self.instruct(self.a.implementer, self.implement_prompt(item, round_no, self.state["sent_back"]),
                      "python3 tools/workflow/dispatch.py session implemented")

    # the steps

    def next(self):
        self.expect(None)
        if len(self.state.get("results", [])) >= self.a.max_items:
            return self.instruct_done(f"done: handled {self.a.max_items} item(s), the --max-items limit")
        if self.a.item and self.state.get("results"):
            return self.instruct_done(f"done: {self.a.item} was the item asked for")
        if self.a.push:
            self.pull()
        if is_dirty():
            raise DispatchError("the working tree has uncommitted or untracked files; the dispatcher's "
                                "session must not change files itself")
        item = self.next_item()
        if item is None:
            return self.instruct_done("nothing ready: items are waiting on dependencies, on you, or on refinement")
        self.state.update(item=item["id"], title=item["title"], sent_back=0, last=None)
        self.found = []
        first = self.prepare(item)
        if isinstance(first, str):
            return self.end_item(first)
        self.state["first"] = first
        self.ask_implementer(item)

    def implemented(self):
        self.expect("implemented")
        item = self.item()
        late = self.over_time()
        if late:
            commit_all(f"{item['id']}: changes the implementer left uncommitted")
            return self.end_item(self.leave(item["id"], "blocked", late))
        result = self.after_implementer(item["id"])
        if result:
            return self.end_item(result)
        round_no = self.state["first"] + self.state["sent_back"]
        try:
            self.checks = read_backlog().get("checks", [])
        except BacklogError as e:
            return self.end_item(self.leave(item["id"], "blocked", f"Could not read the backlog: {e}"))
        outcome, payload = self.gate()
        if outcome == "error":
            return self.end_item(self.leave(item["id"], "blocked", payload))
        if outcome == "failed":
            self.say(f"{item['id']}: the guard or the checks failed; back to the implementer")
            return self.settled(item, round_no, "CHANGES", payload, None)
        self.state.update(phase="reviewed", head=out("rev-parse", "HEAD"),
                          phase_started=datetime.datetime.now().isoformat())
        self.say(f"{item['id']}: the guard and the checks passed; review round {round_no}")
        last = tuple(self.state["last"]) if self.state.get("last") else None
        answer = os.path.join(os.path.dirname(self.path), "review.md")
        self.instruct(self.a.reviewer, self.review_prompt(item, round_no, last, payload),
                      f"write the reviewer's final answer, unchanged, to {answer}, then run "
                      f"`python3 tools/workflow/dispatch.py session reviewed {answer}`")

    def reviewed(self, path):
        self.expect("reviewed")
        item = self.item()
        try:
            if path == "-":
                answer = sys.stdin.read()
            else:
                with open(path, encoding="utf-8") as f:
                    answer = f.read()
        except OSError as e:
            raise DispatchError(f"could not read the review: {e}")
        if not answer.strip():
            raise DispatchError("the review is empty: pass the reviewer's final answer, unchanged")
        round_no = self.state["first"] + self.state["sent_back"]
        os.makedirs(self.logdir, exist_ok=True)
        with open(os.path.join(self.logdir, f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{item['id']}-reviewer-"
                               f"{round_no}.log"), "w", encoding="utf-8") as f:
            f.write(answer)
        late = self.over_time()
        verdict, text, sha = self.judge(answer, self.state["head"], late or "")
        if late and verdict is not None:
            verdict, text, sha = None, late, None
        self.settled(item, round_no, verdict, text, sha)

    def settled(self, item, round_no, verdict, text, sha):
        result, self.state["sent_back"] = self.settle(item, round_no, verdict, text, sha, self.state["sent_back"])
        if result != "fix":
            return self.end_item(result)
        if sha:
            self.state["last"] = [round_no, sha, text]
        self.ask_implementer(item)

    def status(self):
        st = self.state
        self.say(f"item: {st.get('item') or 'none'}; waiting for: `session {st.get('phase') or 'next'}`; "
                 f"done this run: {', '.join(f'{i} {r}' for i, r in st.get('results', [])) or 'nothing yet'}")


def session_main(argv):
    p = argparse.ArgumentParser(prog="dispatch.py session", description=SESSION_HELP,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="step", required=True)
    start = sub.add_parser("start")
    start.add_argument("--base", default="main")
    start.add_argument("--item")
    start.add_argument("--max-items", type=int, default=1)
    start.add_argument("--max-rounds", type=int, default=1)
    start.add_argument("--timeout", type=int, default=60, help="minutes per agent run")
    start.add_argument("--implementer", default="dev-workflow:implementer")
    start.add_argument("--reviewer", default="dev-workflow:reviewer")
    start.add_argument("--push", action="store_true")
    start.add_argument("--remote", default="origin")
    start.add_argument("--restart", action="store_true", help="drop an unfinished run's state")
    sub.add_parser("implemented")
    reviewed = sub.add_parser("reviewed")
    reviewed.add_argument("file")
    sub.add_parser("next")
    sub.add_parser("status")
    args = p.parse_args(argv)
    try:
        os.chdir(out("rev-parse", "--show-toplevel"))
        if args.step == "start":
            try:
                old = SessionDispatcher.load()
            except DispatchError:
                old = None
            if old and old.get("item") and not args.restart:
                raise DispatchError(f"a run is in progress on {old['item']}, waiting for "
                                    f"`session {old.get('phase')}`. Continue it, or start again with --restart.")
            if is_dirty():
                print("error: the working tree has uncommitted or untracked files. Commit or remove them "
                      "before starting.", file=sys.stderr)
                return 2
            if out("rev-parse", "--abbrev-ref", "HEAD") != args.base:
                git("checkout", "-q", args.base)
            options = {k: v for k, v in vars(args).items() if k not in ("step", "restart")}
            options.update(dry_run=False, implementer_turns=0, reviewer_turns=0, claude="claude",
                           claude_args="")
            d = SessionDispatcher({"options": options, "item": None, "phase": None, "results": []})
            d.next()
        else:
            d = SessionDispatcher(SessionDispatcher.load())
            if args.step == "next":
                d.next()
            elif args.step == "implemented":
                d.implemented()
            elif args.step == "reviewed":
                d.reviewed(args.file)
            else:
                d.status()
    except DispatchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "session":
        return session_main(sys.argv[2:])
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", default="main")
    p.add_argument("--item", help="work on this item instead of the next ready one")
    p.add_argument("--max-items", type=int, default=1)
    p.add_argument("--max-rounds", type=int, default=1)
    p.add_argument("--implementer-turns", type=int, default=150)
    p.add_argument("--reviewer-turns", type=int, default=60)
    p.add_argument("--timeout", type=int, default=60, help="minutes")
    p.add_argument("--implementer", default="dev-workflow:implementer")
    p.add_argument("--reviewer", default="dev-workflow:reviewer")
    p.add_argument("--push", action="store_true")
    p.add_argument("--remote", default="origin")
    p.add_argument("--claude", default="claude")
    p.add_argument("--claude-args", default="--permission-mode acceptEdits")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    if not shutil.which(args.claude):
        print(f"error: Claude Code not found as '{args.claude}'. Check that `{args.claude} --version` "
              "works in this shell (is its folder on PATH?), or pass --claude with its path.", file=sys.stderr)
        return 2
    try:
        os.chdir(out("rev-parse", "--show-toplevel"))
        if is_dirty():
            print("error: the working tree has uncommitted or untracked files. Run the dispatcher "
                  "in a clean clone that nobody edits while it runs.", file=sys.stderr)
            return 2
        trusted = folder_trusted(os.getcwd())
        if trusted is False:
            print(f"error: Claude Code has not trusted {os.getcwd()}, so the agents would run without the "
                  "allow rules in .claude/settings.json and most commands would be denied. Open `claude` in "
                  "this folder once and accept the trust prompt, then start the dispatcher again.", file=sys.stderr)
            return 2
        if trusted is None:
            print("warning: could not read Claude Code's config (~/.claude.json) to check that this folder is "
                  "trusted. If agents are denied commands that .claude/settings.json allows, open `claude` here "
                  "once and accept the trust prompt.", file=sys.stderr)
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
