---
name: working-from-specs
description: The shared rules of a spec-driven project that every role follows - the chain from user needs to requirements to tests, the file formats, backlog statuses and who may set them, the Definition of Ready and Definition of Done, and the tools in tools/workflow/. Use when reading or changing docs/requirements.md, tasks/backlog.json or tasks/progress.md, or when picking up, implementing or reviewing a backlog item (T-nnn).
---

# Working from specs

The user decides WHAT to build and how it will be checked. Agents build it, mostly unattended. No session remembers earlier ones, so everything lives in files, and the main risk, building the wrong thing, is kept in check by a written chain from user needs down to tests.

## Roles

| Role | Who | Does | May change |
|---|---|---|---|
| Planner | The user with their main Claude session (planning-coding-projects skill) | Needs, requirements, backlog content, refinement | Everything; the brief and requirements only with the user's approval |
| Implementer | `implementer` agent | Builds one ready item | Code, tests, `docs/spec.md`, `README.md`, `CLAUDE.md`, `tasks/progress.md`, `tasks/lessons.md`; in the backlog only its item's status and notes, plus new `draft` items |
| Reviewer | `reviewer` agent | Checks one item and gives a verdict | Nothing |
| Dispatcher | `tools/workflow/dispatch.py`, run from a terminal or by a session with the dispatching-the-backlog skill | Picks items, runs the agents, the guard and the checks, merges | Statuses, `tasks/reviews/` |

## The traceability chain

```
UN-n  user need                                    docs/brief.md
  └─ REQ-nnn requirement + acceptance criteria     docs/requirements.md
       ├─ tests named with the REQ id              in the code
       └─ T-nnn backlog item                       tasks/backlog.json
```

- Acceptance criteria ARE the test requirements. There is no separate test-requirements file.
- Test cases ARE the real tests. There is no hand-kept test case list. Put the requirement id in each test's name, e.g. `test_REQ012_rejects_expired_token`, so `trace.py` can find them.
- Changes flow down the chain, never up: code never redefines a requirement.

## Project files

| File | Purpose |
|---|---|
| `README.md` | What it is, how to install, run and test |
| `CLAUDE.md` | Commands, session routine, Definition of Done, project rules |
| `docs/brief.md` | Problem, users and their needs `UN-1…`, scope, non-goals, milestones |
| `docs/requirements.md` | `REQ-001…`, each with the need it serves and acceptance criteria |
| `docs/spec.md` | Architecture, data model, interfaces, testing approach, decisions with reasons; describes the code as it is |
| `tasks/backlog.json` | Work items and the project's `checks` commands |
| `tasks/progress.md` | Short handoff note between sessions |
| `tasks/progress-archive.md` | Older progress entries; read only when needed |
| `tasks/lessons.md` | Corrections from the user, as rules for next time |
| `tasks/reviews/T-nnn.md` | Review rounds for one item, written by the dispatcher (see Reviews) |
| `tools/workflow/` | The workflow scripts (see Tools) |
| `.claude/settings.json` | Enables the dev-workflow plugin; allows the commands agents run |

### docs/requirements.md format

```markdown
## REQ-012: Users can log in with email and password
Serves: UN-1
Acceptance criteria:
- A valid email and password opens the dashboard.
- A wrong password shows an error and does not reveal whether the email exists.
- 5 failed attempts within 10 minutes lock the account for 15 minutes.
```

Each criterion must be checkable: a test can pass or fail on it. Never renumber requirement ids. Mark a dropped requirement `(withdrawn)` in its heading instead of deleting it.

### tasks/backlog.json format

```json
{
  "checks": ["npm test", "npm run lint", "npm run typecheck"],
  "items": [
    {
      "id": "T-007",
      "title": "Login with email and password",
      "requirements": ["REQ-012"],
      "scope": "Criteria 1 and 2 of REQ-012; the lockout is T-008.",
      "priority": 1,
      "depends_on": ["T-003"],
      "status": "ready",
      "verify": ["npm test -- REQ012", "check: log in on a 375px-wide viewport in the browser"],
      "notes": ""
    }
  ]
}
```

- `checks`: commands that must pass for every item: the machine-checkable part of the Definition of Done. Only the user changes them.
- `requirements`: the REQ ids the item delivers. Maintenance items (dependency updates, refactors) may have none.
- `scope` (optional): which part of the requirements the item covers, when it isn't all of them.
- `priority`: 1 is the most urgent. Ties are broken by id.
- `verify`: the steps that prove this item works. A plain step is a shell command run from the project root. A `check:` step is something the agent checks itself with its tools, such as a browser. No step may need the user; the user's own checks happen at milestones.
- `notes`: questions, answers and hand-over remarks, one per line. Add to them; don't erase other people's lines.
- Each item is a thin vertical slice that one fresh session can finish and verify.

### Statuses

```
draft ──► ready ──► in_progress ──► in_review ──► done
            ▲            │               │
            │            ▼               ▼
            └──── needs_input / blocked ◄┘   (back to ready in refinement)
```

| Status | Meaning | Set by |
|---|---|---|
| `draft` | Written but not refined; never picked up | Planner, or an agent proposing an item |
| `ready` | Meets the Definition of Ready; agents may take it | Planner only, in refinement |
| `in_progress` | An implementer is working on it | Implementer or dispatcher |
| `in_review` | The implementer finished and every verify step passed | Implementer |
| `done` | The reviewer approved and the work is merged | Dispatcher, or the planner after a manual review |
| `needs_input` | Needs a decision or answer from the user; the question is in `notes` | Implementer or dispatcher |
| `blocked` | Can't continue for a reason outside the project (access, a secret, an external service, a broken tool); explained in `notes` | Implementer or dispatcher |

Change a status with `python3 tools/workflow/set_status.py T-007 in_review --note "..."`, not by editing the file, so no other field changes by accident.

## Definition of Ready

An item may be set to `ready` only when:
1. Every requirement it lists exists, isn't withdrawn, and has acceptance criteria a test can pass or fail on.
2. It has at least one `verify` step, and an agent can do every step without the user.
3. `depends_on` lists every item it needs.
4. Its `notes` hold no open question.
5. One fresh session can finish it. If it needs more, split it.
6. If it covers only part of a requirement, `scope` says which part.

## Definition of Done

The project's `CLAUDE.md` holds the full list (template in the planning-coding-projects skill). In short, an item is done when:
- every `verify` step passed in the session that finished it;
- every command in `checks` passes;
- each acceptance criterion the item covers has a test named with its REQ id that would fail if the behaviour were wrong;
- no test was deleted, skipped or weakened without a reason the reviewer accepted;
- `docs/spec.md` and `README.md` match the code;
- the reviewer approved.

## Reviews

A review covers the item's change, not the whole codebase, and every round can only get narrower:
- The reviewer answers under four headings: **Must fix** (problems in lines this item changed, or with a criterion it covers), **Pre-existing** (problems in code it didn't touch), **Disputes** and **Suggestions**, then `VERDICT: APPROVE` or `VERDICT: CHANGES`.
- Only "Must fix" findings send an item back. "Pre-existing" problems become `draft` items for refinement; suggestions are optional.
- A follow-up round checks only that the earlier findings were fixed and what the fix commits changed.
- In a fix round the implementer changes only what the findings require, or disputes a finding in its notes. If the reviewer upholds a disputed finding, the user decides.
- An item goes back to the implementer at most once by default; after that, it goes to the user.

## tasks/progress.md format

A handoff note, not a diary. Keep it **under ~80 lines**.

```markdown
# Progress

## Current state
<Rewritten by every session: what works, what's broken, what's half-done, what's next.>

## Recent sessions
### 2026-12-10, T-007
- Did: login form and API endpoint; REQ012 tests passing.
- Open: rate limiting not started; see T-008.
```

Keep only the **last ~5 sessions** under "Recent sessions" and move older ones to `tasks/progress-archive.md`. Full history lives in git: every commit message starts with the item id (`T-007: add login endpoint`).

## Tools

The planner copies these into the project's `tools/workflow/` at setup, so agents, the dispatcher and the user run the same version. Run them from the project root.

| Command | What it does |
|---|---|
| `python3 tools/workflow/next_task.py` | Validates the backlog and prints the next ready item whose dependencies are done. `--list` shows all ready items; `--check` only validates (also finds dependency loops). |
| `python3 tools/workflow/set_status.py T-007 in_review [--note "..."]` | Changes one item's status and adds a note. |
| `python3 tools/workflow/trace.py` | Requirements with no tests or no backlog item, and ids that point nowhere. "Has tests" means the id appears in a test file, not that the tests pass. |
| `python3 tools/workflow/backlog_guard.py --base main` | Errors for changes agents may not make (protected files, backlog content, statuses); warnings about deleted, skipped or changed tests for the reviewer. |
| `python3 tools/workflow/dispatch.py` | Runs ready items through the implementer and reviewer agents. |
| `python3 tools/workflow/agenda.py` | The agenda for a refinement session. |

## Avoid

- Hand-kept test case lists or test requirement files that duplicate acceptance criteria.
- Editing `tasks/backlog.json` by hand when `set_status.py` can make the change.
- Guessing at a decision that belongs to the user: ask through `needs_input`.
- A progress file that grows without limit, or reading the archive every session.
