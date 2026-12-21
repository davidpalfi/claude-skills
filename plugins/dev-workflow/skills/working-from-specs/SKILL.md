---
name: working-from-specs
description: The shared rules of a spec-driven project that every role follows - the chain from user needs to requirements to tests, the file formats, backlog statuses and who may set them, the Definition of Ready and Definition of Done, the gate and the reviews, and the tools in tools/workflow/. Use when reading or changing docs/requirements.md, tasks/backlog.json or when picking up, implementing or reviewing a backlog item (T-nnn).
---

# Working from specs

The user decides WHAT to build and how it will be checked. Agents build it, mostly unattended. No session remembers earlier ones, so everything lives in files, and the main risk, building the wrong thing, is kept in check by a written chain from user needs down to tests.

## Roles

| Role | Who | Does | May change |
|---|---|---|---|
| Planner | The user with their main Claude session (planning-coding-projects skill) | Needs, requirements, backlog content, refinement | Everything; the brief and requirements only with the user's approval |
| Implementer | `implementer` agent | Builds one ready item | Code, tests, `docs/spec.md`, `README.md`, `CLAUDE.md`; in the backlog only its item's status and notes, plus new `draft` items |
| Reviewer | `reviewer` agent | Checks one item and gives a verdict | Nothing |
| Dispatcher | `tools/workflow/dispatch.py`, run from a terminal or by a session with the dispatching-the-backlog skill | Picks items, runs the agents and the gate, decides whether an item needs a review, merges | Statuses, `tasks/reviews/` |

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
| `CLAUDE.md` | Commands, Definition of Done, conventions, corrections from the user |
| `docs/brief.md` | Problem, users and their needs `UN-1…`, scope, non-goals, milestones |
| `docs/requirements.md` | `REQ-001…`, each with the need it serves and acceptance criteria |
| `docs/spec.md` | Architecture, data model, interfaces, testing approach, decisions with reasons; describes the code as it is |
| `tasks/backlog.json` | Work items and the project's `checks` and `setup` commands |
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
  "setup": ["npm ci"],
  "checks": ["npm test", "npm run lint", "npm run typecheck"],
  "items": [
    {
      "id": "T-007",
      "title": "Accounts: sign up, log in, log out, lockout",
      "requirements": ["REQ-011", "REQ-012", "REQ-013"],
      "scope": "Password reset (REQ-014) is T-008.",
      "review": "always",
      "priority": 1,
      "depends_on": ["T-003"],
      "status": "ready",
      "verify": ["npm run test:e2e -- accounts", "check: log in on a 375px-wide viewport in the browser"],
      "notes": ""
    }
  ]
}
```

- `checks`: commands that must pass for every item: the machine-checkable part of the Definition of Done. Only the user changes them.
- `setup` (optional): commands that make a fresh git worktree usable for `--parallel`, such as installing dependencies. `$DEV_WORKFLOW_ROOT` is the main checkout, for example for `cp "$DEV_WORKFLOW_ROOT/.env" .env`. What they create must be in `.gitignore`.
- `requirements`: the REQ ids the item delivers. Maintenance items (dependency updates, refactors) may have none.
- `scope` (optional): which part of the requirements the item covers, when it isn't all of them.
- `priority`: 1 is the most urgent. Ties are broken by id.
- `review` (optional): `always` (the default) or `auto`. An `auto` item is merged on the gate alone if its change turns out small and clean; see Reviews. Only the user sets it.
- `verify`: the steps that prove this item works. A plain step is a shell command the gate runs from the project root; it must end by itself. A `check:` step is something the agents check with their tools, such as a browser. No step may need the user; the user's own checks happen at milestones.
- `notes`: questions, answers and hand-over remarks, one per line. Add to them; don't erase other people's lines.
- Each item is one outcome a user would notice, built end to end: often a whole feature with several requirements. Don't split by layer or by step; the implementer plans its own steps.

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
| `in_review` | The implementer finished and the gate passed | Implementer |
| `done` | Approved and merged | Dispatcher, or the planner after a manual review |
| `needs_input` | Needs a decision or answer from the user; the question is in `notes` | Implementer or dispatcher |
| `blocked` | Can't continue for a reason outside the project (access, a secret, an external service, a broken tool); explained in `notes` | Implementer or dispatcher |

Change a status with `python3 tools/workflow/set_status.py T-007 in_review --note "..."`, not by editing the file, so no other field changes by accident.

## Definition of Ready

An item may be set to `ready` only when:
1. Every requirement it lists exists, isn't withdrawn, and has acceptance criteria a test can pass or fail on.
2. It has at least one `verify` step, and an agent can do every step without the user.
3. `depends_on` lists every item it needs.
4. Its `notes` hold no open question.
5. It is one outcome that can be checked on its own. Split it only where the parts are useful separately, or where a decision of the user's sits in between.
6. If it covers only part of a requirement, `scope` says which part.
7. `review` is `auto` only if a mistake would be cheap: never for login, permissions, payments, personal data, deleting or migrating data, or public interfaces.

## Definition of Done

The project's `CLAUDE.md` holds the full list (template in the planning-coding-projects skill). In short, an item is done when the gate passes, each acceptance criterion it covers has a test named with its REQ id that would fail if the behaviour were wrong, `docs/spec.md` and `README.md` match the code, and it was approved.

## The gate

`python3 tools/workflow/gate.py T-007` runs the guard, the item's verify commands and the `checks`. The implementer runs it to know when it is finished. The dispatcher runs the same gate before the review, and again before the merge if main has moved. The commands are read from main, so nothing on the branch can change them.

## Reviews

An item marked `"review": "auto"` skips the reviewer if the gate passed and the script finds nothing notable: every verify step is a command, no existing test was altered, skipped or removed, a delivered requirement came with a test change, and at most 200 lines changed outside tests. Otherwise it is reviewed like any other. Agents have no say in this.

A review covers the item's change, not the whole codebase, and every round can only get narrower:
- The reviewer answers under four headings: **Must fix** (problems in lines this item changed, or with a criterion it covers), **Pre-existing** (problems in code it didn't touch), **Disputes** and **Suggestions**, then `VERDICT: APPROVE` or `VERDICT: CHANGES`.
- Only "Must fix" findings send an item back. "Pre-existing" problems become `draft` items for refinement; suggestions are optional.
- A follow-up round checks only that the earlier findings were fixed and what the fix commits changed.
- In a fix round the implementer changes only what the findings require, or disputes a finding in its notes. If the reviewer upholds a disputed finding, the user decides.
- An item goes back to the implementer at most once by default; after that, it goes to the user.
- If main moved in a way that conflicts with an approved item or fails its gate, the implementer adapts it and it is reviewed again. This doesn't count as a send-back.

## Tools

The planner copies these into the project's `tools/workflow/` at setup, so agents, the dispatcher and the user run the same version. Run them from the project root.

| Command | What it does |
|---|---|
| `python3 tools/workflow/next_task.py` | Validates the backlog and prints the next ready item whose dependencies are done. `--list` shows all ready items; `--check` only validates (also finds dependency loops). |
| `python3 tools/workflow/set_status.py T-007 in_review [--note "..."]` | Changes one item's status and adds a note. |
| `python3 tools/workflow/trace.py` | Requirements with no tests or no backlog item, and ids that point nowhere. "Has tests" means the id appears in a test file, not that the tests pass. |
| `python3 tools/workflow/backlog_guard.py --base main` | Errors for changes agents may not make (protected files, backlog content, statuses); warnings about deleted, skipped or changed tests for the reviewer. |
| `python3 tools/workflow/gate.py T-007` | Whether the item's branch passes: guard, verify commands, checks. |
| `python3 tools/workflow/dispatch.py` | Runs ready items through the agents; `--parallel 3` runs three at a time. |
| `python3 tools/workflow/agenda.py` | The agenda for a refinement session. |

## Avoid

- Hand-kept test case lists or test requirement files that duplicate acceptance criteria.
- Editing `tasks/backlog.json` by hand when `set_status.py` can make the change.
- Guessing at a decision that belongs to the user: ask through `needs_input`.
- A progress diary: the backlog, its notes, the reviews and the git log already say where things stand.
