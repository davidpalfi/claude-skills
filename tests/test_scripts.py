"""Tests for the dev-workflow helper scripts.

Run from the repository root:  python3 -m unittest discover tests
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "plugins", "dev-workflow", "skills", "planning-coding-projects", "scripts")
sys.path.insert(0, SCRIPTS)

from dispatch import AgentRun, command_parts, folder_trusted, is_allowed, merge_backlogs  # noqa: E402


def item(iid, status="ready", priority=1, depends_on=None, requirements=None, **extra):
    data = {"id": iid, "title": f"Item {iid}", "requirements": requirements or ["REQ-001"],
            "priority": priority, "depends_on": depends_on or [], "status": status,
            "verify": ["python3 -m unittest"], "notes": ""}
    data.update(extra)
    return data


class Project:
    """A throwaway git project with the scripts copied to tools/workflow/."""

    def __init__(self, items, checks=None):
        self.dir = tempfile.mkdtemp(prefix="dw-test-")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        shutil.copytree(SCRIPTS, self.path("tools/workflow"), ignore=shutil.ignore_patterns("__pycache__"))
        self.write("docs/brief.md", "# Brief\n- UN-1: people can log in\n")
        self.write("docs/requirements.md", "## REQ-001: Login\nServes: UN-1\n- works\n\n## REQ-002: Logout\n- works\n")
        self.write("README.md", "# Test project\n")
        self.write("src/__init__.py", "")
        self.write("tests/test_existing.py", "def test_REQ001_existing():\n    assert True\n")
        backlog = {"items": items}
        if checks is not None:
            backlog["checks"] = checks
        self.write_backlog(backlog)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "setup")

    def path(self, rel):
        return os.path.join(self.dir, rel)

    def write(self, rel, text):
        os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
        with open(self.path(rel), "w") as f:
            f.write(text)

    def read(self, rel):
        with open(self.path(rel)) as f:
            return f.read()

    def write_backlog(self, data):
        self.write("tasks/backlog.json", json.dumps(data, indent=2) + "\n")

    def backlog(self, ref=None):
        if ref:
            return json.loads(self.git("show", f"{ref}:tasks/backlog.json").stdout)
        return json.loads(self.read("tasks/backlog.json"))

    def status(self, iid, ref=None):
        return next(i for i in self.backlog(ref)["items"] if i["id"] == iid)

    def git(self, *args, check=True):
        return subprocess.run(["git", *args], cwd=self.dir, capture_output=True, text=True, check=check)

    def run(self, script, *args, env=None):
        return subprocess.run([sys.executable, os.path.join("tools/workflow", script), *args], cwd=self.dir,
                              capture_output=True, text=True, env=env)

    def commit(self, message="change"):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def cleanup(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class ProjectTest(unittest.TestCase):
    def project(self, items, checks=None):
        p = Project(items, checks)
        self.addCleanup(p.cleanup)
        return p


class NextTaskTest(ProjectTest):
    def test_picks_highest_priority_ready_item_with_done_dependencies(self):
        p = self.project([
            item("T-001", "draft", priority=1),
            item("T-002", "ready", priority=1, depends_on=["T-004"]),
            item("T-003", "ready", priority=2),
            item("T-004", "in_review", priority=1),
        ])
        r = p.run("next_task.py")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["id"], "T-003")

    def test_reports_dependency_cycle(self):
        p = self.project([item("T-001", depends_on=["T-002"]), item("T-002", depends_on=["T-001"])])
        r = p.run("next_task.py", "--check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("dependency cycle: T-001 -> T-002 -> T-001", r.stderr)

    def test_rejects_old_todo_status(self):
        p = self.project([item("T-001", "todo")])
        r = p.run("next_task.py", "--check")
        self.assertEqual(r.returncode, 1)
        self.assertIn("status 'todo'", r.stderr)

    def test_nothing_ready(self):
        p = self.project([item("T-001", "needs_input")])
        self.assertEqual(p.run("next_task.py").returncode, 3)


class TraceTest(ProjectTest):
    def test_request_variables_are_not_requirement_ids(self):
        p = self.project([item("T-001", requirements=["REQ-001"]), item("T-002", requirements=["REQ-002"])])
        p.write("tests/test_api.py", textwrap.dedent("""\
            def test_REQ001_login():
                req2 = make_request()
                req_15 = None
                FREQ3 = 1
        """))
        r = p.run("trace.py")
        self.assertEqual(r.returncode, 1)
        self.assertIn("1 with tests", r.stdout)
        self.assertIn("REQ-002", r.stdout.split("Requirements with no tests:")[1])
        self.assertNotIn("REQ-015", r.stdout)
        self.assertNotIn("REQ-003", r.stdout)


class SetStatusTest(ProjectTest):
    def test_changes_status_and_appends_note_only(self):
        p = self.project([item("T-001", notes="first")])
        r = p.run("set_status.py", "T-001", "needs_input", "--note", "Which colour?")
        self.assertEqual(r.returncode, 0, r.stderr)
        got = p.status("T-001")
        self.assertEqual(got["status"], "needs_input")
        self.assertEqual(got["notes"], "first\nWhich colour?")
        self.assertEqual(got["verify"], ["python3 -m unittest"])

    def test_unknown_item_or_status(self):
        p = self.project([item("T-001")])
        self.assertEqual(p.run("set_status.py", "T-009", "done").returncode, 1)
        self.assertEqual(p.run("set_status.py", "T-001", "finished").returncode, 2)


class GuardTest(ProjectTest):
    def setUp(self):
        self.p = self.project([item("T-001"), item("T-002")], checks=["python3 -m unittest"])
        self.p.git("checkout", "-q", "-b", "item/T-001")

    def guard(self, *args):
        return self.p.run("backlog_guard.py", "--base", "main", *args)

    def set_field(self, iid, key, value):
        data = self.p.backlog()
        next(i for i in data["items"] if i["id"] == iid)[key] = value
        self.p.write_backlog(data)

    def test_normal_work_passes(self):
        self.set_field("T-001", "status", "in_review")
        self.set_field("T-001", "notes", "done, see tests")
        self.p.write("src/login.py", "x = 1\n")
        self.p.write("tests/test_login.py", "def test_REQ001():\n    assert True\n")
        r = self.guard()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("OK", r.stdout)

    def test_protected_files(self):
        self.p.write("docs/requirements.md", "## REQ-001: changed\n")
        self.p.write(".claude/settings.json", "{}")
        r = self.guard()
        self.assertEqual(r.returncode, 1)
        self.assertIn("docs/requirements.md: protected", r.stdout)
        self.assertIn(".claude/settings.json: protected", r.stdout)

    def test_backlog_content_and_status_rules(self):
        self.set_field("T-001", "title", "Something easier")
        self.set_field("T-002", "status", "done")
        data = self.p.backlog()
        data["checks"] = []
        data["items"].append(item("T-003", "ready"))
        data["items"].append(item("T-004", "draft"))
        self.p.write_backlog(data)
        r = self.guard()
        self.assertEqual(r.returncode, 1)
        self.assertIn("T-001: title changed", r.stdout)
        self.assertIn("T-002: status set to done", r.stdout)
        self.assertIn('"checks" changed', r.stdout)
        self.assertIn("T-003: new item with status ready", r.stdout)
        self.assertNotIn("T-004", r.stdout)

    def test_allow_done(self):
        self.set_field("T-001", "status", "done")
        self.assertEqual(self.guard("--allow-done").returncode, 0)

    def test_removed_item(self):
        data = self.p.backlog()
        data["items"] = data["items"][:1]
        self.p.write_backlog(data)
        r = self.guard()
        self.assertEqual(r.returncode, 1)
        self.assertIn("T-002: removed", r.stdout)

    def test_test_changes_are_warnings(self):
        self.p.write("tests/test_existing.py", "import pytest\n\n@pytest.mark.skip\ndef test_REQ001_existing():\n    assert True\n")
        self.p.write("tests/test_new.py", "import unittest\n\n@unittest.skip('later')\ndef test_x():\n    pass\n")
        self.p.commit()
        r = self.guard()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("existing test file changed: tests/test_existing.py", r.stdout)
        self.assertIn("test skipped or disabled in tests/test_existing.py: @pytest.mark.skip", r.stdout)
        self.assertIn("test skipped or disabled in tests/test_new.py", r.stdout)

        os.remove(self.p.path("tests/test_existing.py"))
        r = self.guard()
        self.assertIn("test file deleted: tests/test_existing.py", r.stdout)


class MergeBacklogsTest(unittest.TestCase):
    def test_merges_item_by_item(self):
        base = {"items": [item("T-001"), item("T-002")], "checks": ["a"]}
        main = json.loads(json.dumps(base))
        branch = json.loads(json.dumps(base))
        main["items"][1]["title"] = "Renamed on main"
        main["items"][0]["notes"] = "user answer"
        main["checks"] = ["a", "b"]
        branch["items"][0]["status"] = "done"
        branch["items"][0]["notes"] = "agent note"
        branch["items"][1]["title"] = "Renamed on branch"
        branch["items"].append(item("T-003", "draft"))

        merged = merge_backlogs(base, main, branch, item_id="T-001")
        by_id = {i["id"]: i for i in merged["items"]}
        self.assertEqual(by_id["T-001"]["status"], "done")
        self.assertEqual(by_id["T-001"]["notes"], "user answer\nagent note")
        self.assertEqual(by_id["T-002"]["title"], "Renamed on main")
        self.assertEqual(by_id["T-003"]["status"], "draft")
        self.assertEqual(merged["checks"], ["a", "b"])
        self.assertEqual(list(merged), ["items", "checks"])

    def test_status_conflict_goes_to_preferred_side_for_other_items(self):
        base = {"items": [item("T-001")]}
        main = {"items": [item("T-001", "needs_input")]}
        branch = {"items": [item("T-001", "in_progress")]}
        self.assertEqual(merge_backlogs(base, main, branch)["items"][0]["status"], "needs_input")

    def test_item_removed_on_preferred_side_stays_removed(self):
        base = {"items": [item("T-001"), item("T-002")]}
        main = {"items": [item("T-001")]}
        branch = {"items": [item("T-001"), item("T-002")]}
        self.assertEqual([i["id"] for i in merge_backlogs(base, main, branch)["items"]], ["T-001"])


class MergeRefTest(ProjectTest):
    """merge_ref resolves real git conflicts in the backlog and progress file."""

    def merge(self, p, ref, **kwargs):
        from dispatch import merge_ref
        cwd = os.getcwd()
        os.chdir(p.dir)
        try:
            return merge_ref(ref, "merge", **kwargs)
        finally:
            os.chdir(cwd)

    def test_backlog_and_progress_conflicts_are_resolved(self):
        p = self.project([item("T-001"), item("T-002")])
        p.write("tasks/progress.md", "# Progress\nstart\n")
        p.commit("progress")
        p.git("checkout", "-q", "-b", "item/T-001")
        data = p.backlog()
        data["items"][0].update(status="in_review", notes="agent: done")
        p.write_backlog(data)
        p.write("tasks/progress.md", "# Progress\nbranch\n")
        p.commit("branch work")
        p.git("checkout", "-q", "main")
        data = p.backlog()
        data["items"][0].update(status="ready", notes="user: use blue")
        data["items"][1]["title"] = "Refined title"
        p.write_backlog(data)
        p.write("tasks/progress.md", "# Progress\nmain\n")
        p.commit("refinement")

        self.assertNotEqual(p.git("merge-tree", "--write-tree", "main", "item/T-001", check=False).returncode, 0,
                            "the fixture should produce a real conflict")
        self.assertIsNone(self.merge(p, "item/T-001", item_id="T-001", preferred="ours"))
        merged = p.backlog()
        self.assertEqual(merged["items"][0]["status"], "in_review")
        self.assertEqual(merged["items"][0]["notes"], "user: use blue\nagent: done")
        self.assertEqual(merged["items"][1]["title"], "Refined title")
        self.assertEqual(p.read("tasks/progress.md"), "# Progress\nmain\n")
        self.assertEqual(p.git("status", "--porcelain").stdout, "")

    def test_other_conflicts_abort_the_merge(self):
        p = self.project([item("T-001")])
        p.git("checkout", "-q", "-b", "item/T-001")
        p.write("src/app.py", "a = 1\n")
        p.commit()
        p.git("checkout", "-q", "main")
        p.write("src/app.py", "a = 2\n")
        p.commit()
        self.assertEqual(self.merge(p, "item/T-001"), ["src/app.py"])
        self.assertEqual(p.git("status", "--porcelain").stdout, "")
        self.assertEqual(p.read("src/app.py"), "a = 2\n")


STUB = textwrap.dedent('''\
    #!/usr/bin/env python3
    """Stands in for Claude Code: plays the implementer ("impl") or the reviewer ("rev")."""
    import json, os, pathlib, re, subprocess, sys
    args = sys.argv[1:]
    prompt, agent = args[args.index("-p") + 1], args[args.index("--agent") + 1]
    scenario = os.environ["STUB_SCENARIO"]
    state = pathlib.Path(os.environ["STUB_STATE"])
    calls = json.loads(state.read_text()) if state.exists() else []
    calls.append({"agent": agent, "prompt": prompt, "args": args})
    state.write_text(json.dumps(calls))
    iid = re.search(r"item (T-[0-9]+)", prompt).group(1)
    n = sum(1 for c in calls if c["agent"] == agent)

    def reply(text, subtype="success", denied=()):
        if "--output-format" not in args:
            print(text)
            return
        print(json.dumps({"type": "result", "subtype": subtype, "result": text,
                          "permission_denials": [{"tool_name": "Bash", "tool_input": {"command": c}} for c in denied]}))

    def sh(*cmd):
        subprocess.run(cmd, check=True, capture_output=True)

    def status(value, note=None):
        sh(sys.executable, "tools/workflow/set_status.py", iid, value, *(["--note", note] if note else []))

    if agent == "impl":
        if scenario == "needs_input":
            status("needs_input", "Question: which colour?")
            sh("git", "commit", "-qam", iid + ": question")
            sys.exit(0)
        if scenario == "crash":
            print("could not start", file=sys.stderr)
            sys.exit(1)
        if scenario == "denied":
            reply("I could not run the tests.", denied=["npm install", "npm install", "npx vitest"])
            sys.exit(0)
        if scenario == "turn_limit_json":
            reply(None, subtype="error_max_turns")
            sys.exit(1)
        if scenario == "turn_limit":
            print("Error: the run reached its --max-turns limit", file=sys.stderr)
            sys.exit(1)
        if scenario == "guard":
            pathlib.Path("docs/requirements.md").write_text("## REQ-001: easier\\n")
        if scenario == "scope_creep" and n == 2:
            pathlib.Path("README.md").write_text("# Test project\\nTidied up while I was here.\\n")
        note = "Dispute round 1 finding 1: the check is already there." if scenario == "dispute" and n == 2 else None
        tag = iid.replace("-", "")
        pathlib.Path(f"src/{tag}_{n}.py").write_text("x = 1\\n")
        pathlib.Path(f"tests/test_{tag}_{n}.py").write_text("def test_REQ001():\\n    assert True\\n")
        status("in_review", note)
        if scenario != "leave_uncommitted":
            sh("git", "add", "-A")
            sh("git", "commit", "-qm", f"{iid}: work {n}")
        reply("Implemented.")
    else:
        if scenario == "changes_then_approve" and n == 1:
            reply("1. REQ-001 criterion 2 has no test.\\nVERDICT: CHANGES")
        elif scenario == "always_changes":
            reply("1. Still wrong.\\nVERDICT: CHANGES")
        elif scenario == "reviewer_edits":
            pathlib.Path("README.md").write_text("fixed it myself\\n")
            reply("VERDICT: APPROVE")
        elif scenario == "reviewer_denied":
            reply("## Must fix\\nNone.\\n\\nVERDICT: APPROVE", denied=["pytest -k REQ001"])
        elif scenario == "no_verdict":
            reply("Looks fine, I think.")
        elif scenario == "pre_existing":
            reply("## Must fix\\nNone.\\n\\n## Pre-existing\\n- src/__init__.py:1 - the package has no docstring\\n"
                  "  and no version.\\n\\n## Disputes\\nNone.\\n\\n## Suggestions\\nNone.\\n\\nVERDICT: APPROVE")
        elif scenario == "empty_must_fix":
            reply("## Must fix\\nNone.\\n\\n## Suggestions\\n- Rename x to count.\\n\\nVERDICT: CHANGES")
        elif scenario in ("dispute", "scope_creep") and n == 1:
            reply("## Must fix\\n1. src/T001_1.py:1 - x should be 2. Breaks: REQ-001.\\n\\nVERDICT: CHANGES")
        elif scenario == "dispute":
            reply("## Must fix\\nNone.\\n\\n## Disputes\\n- Round 1, finding 1: upheld - x must be 2.\\n\\nVERDICT: CHANGES")
        else:
            reply("Every criterion has a test.\\n\\n**VERDICT: APPROVE**")
''')


class DispatchTest(ProjectTest):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dw-stub-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.stub = os.path.join(self.tmp, "claude")
        with open(self.stub, "w") as f:
            f.write(STUB)
        os.chmod(self.stub, 0o755)
        self.state = os.path.join(self.tmp, "calls.json")

    def trust(self, *folders):
        """Write a Claude Code config that trusts these folders; dispatch() points at it."""
        with open(os.path.join(self.tmp, ".claude.json"), "w") as f:
            json.dump({"projects": {d: {"hasTrustDialogAccepted": True} for d in folders}}, f)

    def dispatch(self, p, scenario, *args, trusted=True):
        if trusted and not os.path.exists(os.path.join(self.tmp, ".claude.json")):
            self.trust(p.dir)
        env = dict(os.environ, STUB_SCENARIO=scenario, STUB_STATE=self.state, CLAUDE_CONFIG_DIR=self.tmp)
        return p.run("dispatch.py", "--claude", self.stub, "--implementer", "impl", "--reviewer", "rev",
                     *args, env=env)

    def calls(self, agent=None):
        if not os.path.exists(self.state):
            return []
        with open(self.state) as f:
            calls = json.load(f)
        return [c for c in calls if agent is None or c["agent"] == agent]

    def branches(self, p):
        return p.git("branch", "--format=%(refname:short)").stdout.split()

    def test_approved_item_is_merged(self):
        p = self.project([item("T-001"), item("T-002", priority=2)], checks=["python3 -m compileall -q src tests"])
        r = self.dispatch(p, "approve")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(p.git("branch", "--show-current").stdout.strip(), "main")
        self.assertEqual(p.status("T-001")["status"], "done")
        self.assertEqual(p.status("T-002")["status"], "ready")
        self.assertTrue(os.path.exists(p.path("src/T001_1.py")))
        self.assertIn("## Round 1: approved", p.read("tasks/reviews/T-001.md"))
        self.assertEqual(self.branches(p), ["main"])
        self.assertEqual(p.git("log", "-1", "--format=%s").stdout.strip(), "T-001: Item T-001 (merge item/T-001)")

    def test_changes_requested_then_approved(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "changes_then_approve")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(p.status("T-001")["status"], "done")
        reviews = p.read("tasks/reviews/T-001.md")
        self.assertIn("## Round 1: changes requested", reviews)
        self.assertIn("## Round 2: approved", reviews)
        impl = self.calls("impl")
        self.assertEqual(len(impl), 2)
        self.assertIn('Read "Round 1" in tasks/reviews/T-001.md', impl[1]["prompt"])

    def test_question_goes_to_user_and_branch_is_reused(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "needs_input")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        got = p.status("T-001")
        self.assertEqual(got["status"], "needs_input")
        self.assertIn("which colour?", got["notes"])
        self.assertIn("item/T-001", self.branches(p))
        self.assertEqual(self.calls("rev"), [])

        # The user answers during refinement and makes the item ready again.
        data = p.backlog()
        data["items"][0].update(status="ready", notes=got["notes"] + "\nAnswer: blue.")
        p.write_backlog(data)
        p.commit("refinement: answer T-001")

        r = self.dispatch(p, "approve")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("reusing branch item/T-001", r.stdout)
        got = p.status("T-001")
        self.assertEqual(got["status"], "done")
        self.assertIn("Answer: blue.", got["notes"])

    def test_guard_failures_skip_the_reviewer_and_end_with_the_user(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "guard", "--max-rounds", "1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.calls("rev"), [])
        self.assertEqual(len(self.calls("impl")), 2)
        self.assertEqual(p.status("T-001")["status"], "needs_input")
        reviews = p.git("show", "item/T-001:tasks/reviews/T-001.md").stdout
        self.assertIn("docs/requirements.md: protected", reviews)
        self.assertNotIn("easier", p.read("docs/requirements.md"))

    def test_failing_check_counts_as_changes(self):
        p = self.project([item("T-001")], checks=["python3 -c 'import sys; print(\"lint failed\"); sys.exit(1)'"])
        r = self.dispatch(p, "approve", "--max-rounds", "0")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.calls("rev"), [])
        self.assertEqual(p.status("T-001")["status"], "needs_input")
        self.assertIn("lint failed", p.git("show", "item/T-001:tasks/reviews/T-001.md").stdout)

    def test_review_rounds_are_capped(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "always_changes", "--max-rounds", "2")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.calls("rev")), 3)
        got = p.status("T-001")
        self.assertEqual(got["status"], "needs_input")
        self.assertIn("asked for changes 3 times", got["notes"])

    def test_implementer_crash_stops_the_loop(self):
        p = self.project([item("T-001"), item("T-002")])
        r = self.dispatch(p, "crash", "--max-items", "5")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(p.status("T-001")["status"], "blocked")
        self.assertIn("stopped without setting in_review", p.status("T-001")["notes"])
        self.assertEqual(p.status("T-002")["status"], "ready")

    def test_reviewer_must_not_change_files(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "reviewer_edits")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(p.status("T-001")["status"], "blocked")
        self.assertIn("reviewer changed files", p.status("T-001")["notes"])
        self.assertEqual(p.git("show", "item/T-001:README.md").stdout, "# Test project\n")

    def test_missing_verdict_blocks(self):
        p = self.project([item("T-001")])
        self.dispatch(p, "no_verdict")
        self.assertEqual(p.status("T-001")["status"], "blocked")
        self.assertIn("no verdict", p.status("T-001")["notes"])

    def test_uncommitted_work_is_committed(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "leave_uncommitted")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(p.status("T-001")["status"], "done")
        self.assertTrue(os.path.exists(p.path("src/T001_1.py")))

    def test_several_items_in_dependency_order(self):
        p = self.project([item("T-001", priority=2), item("T-002", priority=1, depends_on=["T-001"])])
        r = self.dispatch(p, "approve", "--max-items", "5")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([re.search(r"Implement backlog item T-\d+", c["prompt"]).group(0) for c in self.calls("impl")],
                         ["Implement backlog item T-001", "Implement backlog item T-002"])
        self.assertEqual({i["status"] for i in p.backlog()["items"]}, {"done"})
        self.assertIn("nothing ready", r.stdout)

    def test_pre_existing_problems_become_drafts_and_dont_block(self):
        p = self.project([item("T-001"), item("T-002", priority=3)])
        r = self.dispatch(p, "pre_existing")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(p.status("T-001")["status"], "done")
        draft = p.status("T-003")
        self.assertEqual(draft["status"], "draft")
        self.assertEqual(draft["priority"], 3)
        self.assertEqual(draft["title"], "src/__init__.py:1 - the package has no docstring")
        self.assertIn("while reviewing T-001", draft["notes"])
        self.assertIn("and no version.", draft["notes"])
        self.assertEqual(p.run("next_task.py", "--check").returncode, 0)

    def test_changes_without_must_fix_findings_counts_as_approval(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "empty_must_fix")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(p.status("T-001")["status"], "done")
        self.assertEqual(len(self.calls("impl")), 1)

    def test_follow_up_review_sees_only_the_fix_commits(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "scope_creep")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(p.status("T-001")["status"], "done")
        reviews = p.read("tasks/reviews/T-001.md")
        reviewed = reviews.split("Reviewed commit: ")[1].split()[0]
        first, second = [c["prompt"] for c in self.calls("rev")]
        self.assertIn("git diff main...HEAD", first)
        self.assertIn("Follow-up review", second)
        self.assertIn(f"git diff {reviewed}..HEAD", second)
        warned = [line for line in second.splitlines() if "no finding of round 1 mentions" in line]
        self.assertTrue(any(line.endswith("README.md") for line in warned), second)
        self.assertFalse(any(line.endswith("src/T001_1.py") for line in warned), second)
        self.assertIn('Read "Round 1"', self.calls("impl")[1]["prompt"])

    def test_upheld_dispute_goes_to_the_user(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "dispute", "--max-rounds", "3")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        got = p.status("T-001")
        self.assertEqual(got["status"], "needs_input")
        self.assertIn("disputed a finding and the reviewer upheld it", got["notes"])
        self.assertIn("Dispute round 1 finding 1", got["notes"])
        self.assertEqual(len(self.calls("rev")), 2)

    def test_turn_limits_are_passed_and_running_out_blocks_the_item_only(self):
        p = self.project([item("T-001"), item("T-002", priority=2)])
        r = self.dispatch(p, "turn_limit", "--max-items", "2", "--implementer-turns", "40")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        args = self.calls("impl")[0]["args"]
        self.assertEqual(args[args.index("--max-turns") + 1], "40")
        self.assertIn("ran out of turns (40)", p.status("T-001")["notes"])
        self.assertEqual(p.status("T-002")["status"], "blocked")

    def test_turn_limit_from_the_json_result(self):
        p = self.project([item("T-001"), item("T-002", priority=2)])
        r = self.dispatch(p, "turn_limit_json", "--max-items", "2")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ran out of turns (150)", p.status("T-001")["notes"])
        self.assertEqual(p.status("T-002")["status"], "blocked")

    def test_denied_commands_are_reported_in_the_notes(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "denied")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("--output-format", self.calls("impl")[0]["args"])
        self.assertIn("Start by loading the dev-workflow:working-from-specs skill", self.calls("impl")[0]["prompt"])
        notes = p.status("T-001")["notes"]
        self.assertEqual(p.status("T-001")["status"], "blocked")
        self.assertIn("denied 2 command(s)", notes)
        self.assertIn("Not covered by an allow rule in .claude/settings.json: `npm install`, `npx vitest`.", notes)
        self.assertIn("denied 2 command(s)", r.stdout)

    def test_commands_denied_to_the_reviewer_are_noted_in_the_review(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "reviewer_denied")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(p.status("T-001")["status"], "done")
        self.assertIn("The reviewer was denied 1 command(s)", p.read("tasks/reviews/T-001.md"))

    def test_review_rounds_continue_numbering_on_a_reused_branch(self):
        p = self.project([item("T-001")])
        self.dispatch(p, "always_changes", "--max-rounds", "0")
        self.assertEqual(p.status("T-001")["status"], "needs_input")
        data = p.backlog()
        data["items"][0]["status"] = "ready"
        p.write_backlog(data)
        p.commit("refinement")
        r = self.dispatch(p, "approve")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        reviews = p.read("tasks/reviews/T-001.md")
        self.assertIn("## Round 1: changes requested", reviews)
        self.assertIn("## Round 2: approved", reviews)

    def test_dry_run_changes_nothing(self):
        p = self.project([item("T-001")])
        before = p.git("rev-parse", "HEAD").stdout
        r = self.dispatch(p, "approve", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("next item: T-001", r.stdout)
        self.assertEqual(p.git("rev-parse", "HEAD").stdout, before)
        self.assertEqual(self.calls(), [])

    def test_missing_claude_is_reported_before_anything_changes(self):
        p = self.project([item("T-001")])
        before = p.git("rev-parse", "HEAD").stdout
        for extra in ((), ("--dry-run",)):
            r = p.run("dispatch.py", "--claude", os.path.join(self.tmp, "no-such-claude"), *extra)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("Claude Code not found", r.stderr)
        self.assertEqual(self.branches(p), ["main"])
        self.assertEqual(p.git("rev-parse", "HEAD").stdout, before)

    def test_refuses_a_folder_claude_code_has_not_trusted(self):
        p = self.project([item("T-001")])
        self.trust("/somewhere/else")
        before = p.git("rev-parse", "HEAD").stdout
        r = self.dispatch(p, "approve")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("has not trusted", r.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.branches(p), ["main"])
        self.assertEqual(p.git("rev-parse", "HEAD").stdout, before)

    def test_unreadable_claude_config_only_warns(self):
        p = self.project([item("T-001")])
        r = self.dispatch(p, "approve", trusted=False)  # no .claude.json in CLAUDE_CONFIG_DIR
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("warning: could not read Claude Code's config", r.stderr)
        self.assertEqual(p.status("T-001")["status"], "done")

    def test_refuses_dirty_tree(self):
        p = self.project([item("T-001")])
        p.write("scratch.txt", "x")
        self.assertEqual(self.dispatch(p, "approve").returncode, 2)


class DeniedCommandsTest(unittest.TestCase):
    def test_splits_command_lines_into_simple_commands(self):
        self.assertEqual(
            command_parts("ls .venv >/dev/null 2>&1 || (python3 -m venv .venv && pip install -r r.txt); "
                          "pytest -q 2>&1 | tail -2; echo \"a; b\""),
            ["ls .venv", "python3 -m venv .venv", "pip install -r r.txt", "pytest -q", "tail -2", "echo a; b"])

    def test_skips_heredoc_bodies(self):
        self.assertEqual(command_parts("python3 - <<'EOF'\nimport os; os.remove('x')\nEOF\ngit diff --stat"),
                         ["python3 -", "git diff --stat"])

    def test_unparseable_line_gives_none(self):
        self.assertIsNone(command_parts("echo 'unbalanced"))

    def test_allow_rule_matching(self):
        rules = ["git diff *", "python3 tools/workflow/*", "npm ci", "make:*"]
        for part in ("git diff", "git diff main...HEAD", "python3 tools/workflow/trace.py", "npm ci", "make test"):
            self.assertTrue(is_allowed(part, rules), part)
        for part in ("git diffx", "npm ci --force", "python3 -c 1", "cat x"):
            self.assertFalse(is_allowed(part, rules), part)
        self.assertTrue(is_allowed("anything at all", ["*"]))

    def test_note_names_only_the_parts_without_a_rule(self):
        denials = [{"tool_name": "Bash", "tool_input": {"command": "git status; cat a.txt | tail -2; git status"}},
                   {"tool_name": "Bash", "tool_input": {"command": "echo 'open"}},
                   {"tool_name": "WebFetch", "tool_input": {"url": "https://example.com"}}]
        run = AgentRun(0, json.dumps({"type": "result", "result": "", "permission_denials": denials}), "", "log")
        note = run.denied_note("implementer", ["git status *"])
        self.assertIn("denied 3 command(s)", note)
        self.assertIn("`cat a.txt`, `tail -2`, `Bash: echo 'open`, `WebFetch`.", note)
        self.assertNotIn("git status", note)
        self.assertNotIn("Denied although", note)

    def test_commands_a_rule_covers_are_listed_apart(self):
        denials = [{"tool_name": "Bash", "tool_input": {"command": ".venv/bin/python -m pytest -q"}},
                   {"tool_name": "Bash", "tool_input": {"command": "cd /x; git add a"}}]
        run = AgentRun(0, json.dumps({"type": "result", "result": "", "permission_denials": denials}), "", "log")
        note = run.denied_note("implementer", [".venv/bin/python -m pytest *", "git add *"])
        self.assertIn("Not covered by an allow rule in .claude/settings.json: `cd /x`.", note)
        self.assertIn("Denied although an allow rule covers them: `.venv/bin/python -m pytest -q`.", note)
        self.assertIn("trusted", note)


class FolderTrustedTest(unittest.TestCase):
    def test_trust_applies_to_subfolders(self):
        tmp = tempfile.mkdtemp(prefix="dw-trust-")
        self.addCleanup(shutil.rmtree, tmp, True)
        with open(os.path.join(tmp, ".claude.json"), "w") as f:
            json.dump({"projects": {"/work/a": {"hasTrustDialogAccepted": True},
                                    "/work/b": {"hasTrustDialogAccepted": False}}}, f)
        old = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = tmp
        self.addCleanup(lambda: os.environ.pop("CLAUDE_CONFIG_DIR") if old is None
                        else os.environ.__setitem__("CLAUDE_CONFIG_DIR", old))
        self.assertTrue(folder_trusted("/work/a"))
        self.assertTrue(folder_trusted("/work/a/sub"))
        self.assertFalse(folder_trusted("/work/b"))
        self.assertFalse(folder_trusted("/work/c"))
        os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(tmp, "missing")
        self.assertIsNone(folder_trusted("/work/a"))


class SessionTest(ProjectTest):
    """dispatch.py session: the steps a dispatcher session calls between its subagents."""

    def step(self, p, *args, stdin=None):
        return subprocess.run([sys.executable, "tools/workflow/dispatch.py", "session", *args], cwd=p.dir,
                              capture_output=True, text=True, input=stdin)

    def action(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return re.search(r"^ACTION: (\S+)", r.stdout, re.MULTILINE).group(1)

    def implement(self, p, iid, status="in_review", n=1):
        """What an implementer subagent leaves behind."""
        tag = iid.replace("-", "")
        p.write(f"src/{tag}_{n}.py", "x = 1\n")
        p.write(f"tests/test_{tag}_{n}.py", "def test_REQ001():\n    assert True\n")
        p.run("set_status.py", iid, status)
        p.commit(f"{iid}: work {n}")

    def review(self, p, text):
        path = os.path.join(p.dir, ".git", "dev-workflow", "review.md")
        with open(path, "w") as f:
            f.write(text)
        return self.step(p, "reviewed", path)

    def test_full_item_approved_and_merged(self):
        p = self.project([item("T-001"), item("T-002", priority=2)], checks=["python3 -m compileall -q src tests"])
        r = self.step(p, "start", "--max-items", "1")
        self.assertEqual(self.action(r), "run-agent")
        self.assertIn("AGENT: dev-workflow:implementer", r.stdout)
        self.assertIn("Implement backlog item T-001", r.stdout)
        self.assertEqual(p.git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "item/T-001")
        self.implement(p, "T-001")
        r = self.step(p, "implemented")
        self.assertEqual(self.action(r), "run-agent")
        self.assertIn("AGENT: dev-workflow:reviewer", r.stdout)
        self.assertIn("review.md", r.stdout)
        r = self.review(p, "## Must fix\nNone.\n\n## Pre-existing\n- src/old.py:1 - x is unused.\n\nVERDICT: APPROVE")
        self.assertEqual(self.action(r), "next")
        self.assertEqual(p.status("T-001")["status"], "done")
        self.assertEqual(p.git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "main")
        self.assertIn("## Round 1: approved", p.read("tasks/reviews/T-001.md"))
        self.assertTrue(any("x is unused" in i.get("notes", "") for i in p.backlog()["items"]))
        r = self.step(p, "next")
        self.assertEqual(self.action(r), "done")
        self.assertIn("T-001 done", r.stdout)
        self.assertEqual(p.status("T-002")["status"], "ready")

    def test_steps_out_of_order_are_refused(self):
        p = self.project([item("T-001")])
        self.step(p, "start")
        r = self.review(p, "VERDICT: APPROVE")
        self.assertEqual(r.returncode, 1)
        self.assertIn("out of order", r.stderr)
        self.assertEqual(self.step(p, "next").returncode, 1)
        self.assertIn("in progress on T-001", self.step(p, "start").stderr)

    def test_failing_checks_send_the_item_back_and_the_cap_holds(self):
        p = self.project([item("T-001")], checks=["python3 -c 'raise SystemExit(1)'"])
        self.step(p, "start", "--max-rounds", "1")
        self.implement(p, "T-001")
        r = self.step(p, "implemented")
        self.assertEqual(self.action(r), "run-agent")
        self.assertIn("AGENT: dev-workflow:implementer", r.stdout)
        self.assertIn("The reviewer asked for changes", r.stdout)
        self.implement(p, "T-001", n=2)
        r = self.step(p, "implemented")
        self.assertEqual(self.action(r), "next")
        self.assertEqual(p.status("T-001")["status"], "needs_input")

    def test_changes_without_must_fix_counts_as_approval_and_disputes_go_to_the_user(self):
        p = self.project([item("T-001"), item("T-002", priority=2)])
        self.step(p, "start", "--max-items", "2")
        self.implement(p, "T-001")
        self.step(p, "implemented")
        self.assertEqual(self.action(self.review(p, "## Must fix\nNone.\n\nVERDICT: CHANGES")), "next")
        self.assertEqual(p.status("T-001")["status"], "done")
        self.step(p, "next")
        self.implement(p, "T-002")
        self.step(p, "implemented")
        r = self.review(p, "## Must fix\nNone.\n\n## Disputes\n- Round 1, finding 1: upheld - no.\n\nVERDICT: CHANGES")
        self.assertEqual(self.action(r), "next")
        self.assertEqual(p.status("T-002")["status"], "needs_input")

    def test_reviewer_changes_are_discarded_and_block_the_item(self):
        p = self.project([item("T-001")])
        self.step(p, "start")
        self.implement(p, "T-001")
        self.step(p, "implemented")
        p.write("src/sneaky.py", "y = 2\n")
        p.commit("reviewer edit")
        r = self.review(p, "VERDICT: APPROVE")
        self.assertEqual(self.action(r), "next")
        self.assertEqual(p.status("T-001")["status"], "blocked")
        self.assertNotIn("item/T-001", p.git("log", "--oneline", "main").stdout)

    def test_review_on_stdin_and_empty_review(self):
        p = self.project([item("T-001")])
        self.step(p, "start")
        self.implement(p, "T-001")
        self.step(p, "implemented")
        self.assertIn("empty", self.step(p, "reviewed", "-", stdin="  \n").stderr)
        self.assertEqual(self.action(self.step(p, "reviewed", "-", stdin="VERDICT: APPROVE")), "next")
        self.assertEqual(p.status("T-001")["status"], "done")

    def test_needs_input_from_the_implementer(self):
        p = self.project([item("T-001")])
        self.step(p, "start")
        p.run("set_status.py", "T-001", "needs_input", "--note", "Question: which colour?")
        p.commit("question")
        self.assertEqual(self.action(self.step(p, "implemented")), "next")
        self.assertEqual(p.status("T-001")["status"], "needs_input")

    def test_agent_over_the_time_limit_is_left_for_the_user(self):
        p = self.project([item("T-001")])
        self.step(p, "start", "--timeout", "5")
        path = os.path.join(p.dir, ".git", "dev-workflow", "session.json")
        with open(path) as f:
            state = json.load(f)
        state["phase_started"] = "2000-01-01T00:00:00"
        with open(path, "w") as f:
            json.dump(state, f)
        self.implement(p, "T-001")
        self.assertEqual(self.action(self.step(p, "implemented")), "next")
        self.assertEqual(p.status("T-001")["status"], "blocked")
        self.assertIn("over the 5-minute limit", p.status("T-001")["notes"])

    def test_nothing_ready(self):
        p = self.project([item("T-001", status="draft")])
        r = self.step(p, "start")
        self.assertEqual(self.action(r), "done")
        self.assertIn("nothing ready", r.stdout)


class AgendaTest(ProjectTest):
    def test_lists_what_needs_the_user(self):
        p = self.project([item("T-001", "needs_input", notes="Which colour?"), item("T-002", "draft"),
                          item("T-003", "ready")])
        r = p.run("agenda.py")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("T-001 (needs_input)", r.stdout)
        self.assertIn("Which colour?", r.stdout)
        self.assertIn("Running low", r.stdout)
        self.assertIn("Drafts to refine", r.stdout)
        self.assertIn("Traceability", r.stdout)


if __name__ == "__main__":
    unittest.main()
