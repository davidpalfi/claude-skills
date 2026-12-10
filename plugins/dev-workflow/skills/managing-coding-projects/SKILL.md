---
name: managing-coding-projects
description: Runs a coding project through its whole lifetime - GitHub repo setup, user needs, requirements with acceptance criteria, a prioritized JSON backlog agents pick work from, requirement-linked tests, and a short progress handoff file. Use when starting a new coding project, app, tool or repo, or when planning, implementing, reviewing or re-planning work in an existing one.
---

# Managing coding projects

The user decides WHAT to build and HOW it will be checked. Agents handle the HOW of building it. Each session starts with no memory of earlier ones, so everything a session needs lives in files, and the main risk, building the wrong thing, is kept in check by a written chain from user needs down to tests.

Pick the part that fits the situation:
- **New project** → Part 1, then Part 2 for every session
- **Existing project without these files** → Part 1 steps 3–6 (adopt), then Part 2
- **Ongoing work** → Part 2
- **Direction changed, or the backlog is running out** → Part 3

## The traceability chain

```
UN-n  user need        docs/brief.md
  └─ REQ-nnn requirement + acceptance criteria   docs/requirements.md
       ├─ tests named with the REQ id            in the code
       └─ T-nnn backlog item                     tasks/backlog.json
```

- Acceptance criteria ARE the test requirements. There is no separate test-requirements file.
- Test cases ARE the real tests. There is no hand-kept test case list. Put the requirement id in each test's name, e.g. `test_REQ012_rejects_expired_token`, so `scripts/trace.py` can find them.

## Project files

| File | Purpose | Who changes it |
|---|---|---|
| `README.md` | What it is, how to install, run and test | agents, when setup or usage changes |
| `CLAUDE.md` | Commands and the session routine (template at the end) | agents, when commands or conventions change |
| `docs/brief.md` | Users and their needs `UN-1…`, scope, non-goals, definition of done | the user, or with their approval |
| `docs/requirements.md` | `REQ-001…`, each with the need it serves and acceptance criteria | with the user's approval |
| `docs/spec.md` | Architecture, data model, interfaces, constraints, decisions with reasons | agents, kept in step with the code |
| `tasks/backlog.json` | Prioritized work items derived from requirements | see backlog rules |
| `tasks/progress.md` | Short handoff note between sessions | every session |
| `tasks/progress-archive.md` | Older progress entries; read only when needed | every session (moves entries here) |
| `tasks/lessons.md` | Corrections from the user, as rules for next time | agents, after a correction |

### docs/requirements.md format

```markdown
## REQ-012: Users can log in with email and password
Serves: UN-1
Acceptance criteria:
- A valid email and password opens the dashboard.
- A wrong password shows an error and does not reveal whether the email exists.
- 5 failed attempts within 10 minutes lock the account for 15 minutes.
```

Each criterion must be checkable: a test can pass or fail on it. Never renumber requirement ids. Mark a dropped requirement `(withdrawn)` instead of deleting it.

### tasks/backlog.json format

```json
{
  "items": [
    {
      "id": "T-007",
      "title": "Login with email and password",
      "requirements": ["REQ-012", "REQ-013"],
      "priority": 1,
      "depends_on": ["T-003"],
      "status": "todo",
      "verify": ["npm test -- REQ012", "manual: log in on a mobile viewport"],
      "notes": ""
    }
  ]
}
```

- `priority`: 1 is the most urgent. Ties are broken by id.
- `status`: `todo`, `in_progress`, `done` or `blocked`.
- `verify`: the commands or manual checks that prove the item works.
- Each item is a thin vertical slice that one fresh session can finish and verify.

**Backlog rules for agents:**
- During normal work, change only `status` and `notes`. Never rewrite, delete or re-prioritize items without the user's approval (Part 3).
- Mark an item `done` only after every `verify` step has passed in this session.
- Set `in_progress` when you start an item, so parallel agents don't take the same one.
- If you're stuck, set `blocked` and explain why in `notes`.

### tasks/progress.md format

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

Keep only the **last ~5 sessions** under "Recent sessions". Move older ones to `tasks/progress-archive.md`. Full history lives in git: write clear commit messages that name the item id (`T-007: add login endpoint`).

## Helper scripts

The skill folder ships two scripts. Run them with Python 3 from the project root, using the path of this skill's folder:

- `python3 <skill-dir>/scripts/next_task.py`: checks `tasks/backlog.json` and prints the highest-priority `todo` item whose dependencies are all `done`. `--list` shows every ready item. `--check` only validates the file.
- `python3 <skill-dir>/scripts/trace.py`: reports requirements with no tests, requirements with no backlog item, and backlog items pointing to unknown requirements. Default test locations are `tests/`, `test/`, `src/`, `app/` and `lib/`; pass others as arguments.

If the scripts can't be reached, do the same checks by reading the files directly.

## Part 1: Setting up

1. **Clarify needs.** Ask a few focused questions: who the users are, what they need, what's in and out of scope for a first version, what "done" looks like, and any stack or hosting preferences. If the approach is unclear, suggest a quick throwaway prototype first.
2. **Create the GitHub repo.**
   - Check `gh auth status`. If not signed in, ask the user to run `gh auth login` themselves. Never handle their credentials.
   - Propose a short, lowercase, hyphenated name. **Confirm the name, owner and visibility with the user before creating it.** The default is private.
   - `git init -b main`, then `gh repo create <name> --private --source=. --remote=origin`.
   - Add a `.gitignore` for the stack. Secrets go in `.env` (ignored), with a `.env.example` listing variable names only. Add a license only if asked.
3. **Write `docs/brief.md`** with the needs as `UN-1`, `UN-2`, …. For an existing project, derive it from the code and the user's answers; don't invent intent.
4. **Write `docs/requirements.md`** from the needs, then **get the user to review the brief and requirements before any implementation.** This is the step where their judgment matters most.
5. **Write `docs/spec.md`**: architecture, data model, interfaces, constraints, testing approach.
6. **Write `tasks/backlog.json`** from the requirements. Every requirement should be covered by at least one item. Create `tasks/progress.md`, `tasks/lessons.md`, `README.md` and `CLAUDE.md` (template below). Run `next_task.py --check`.
7. **Commit and push:** `git add -A`, `git commit -m "Project setup: needs, requirements, backlog, agent rules"`, `git push -u origin main`. Tell the user the repo URL and the first item.

## Part 2: Each working session

1. **Get your bearings:**
   - Read `tasks/progress.md` (not the archive), `tasks/lessons.md` and `CLAUDE.md`.
   - Run `git log --oneline -20` and `git status`.
   - Run the test suite to confirm the project is in a working state. If it isn't, fixing that comes first.
2. **Pick work:** the item the user asked for, or else the output of `next_task.py`. Set it to `in_progress`. Read its requirements and their acceptance criteria, and only the parts of `docs/spec.md` that are relevant.
3. **Size the planning to the item.** Small, clear changes: just do them. Otherwise explore the relevant code, plan, then implement.
4. **Ask when it's vague.** If a requirement is unclear and a wrong guess would be costly, ask instead of guessing.
5. **Test against the acceptance criteria.** Prefer writing the tests first, named with the REQ id, then implement until they pass.
6. **Verify** by running every `verify` step for the item. Never mark it done without that evidence.
7. **Get a second opinion on risky changes.** Have a separate subagent or fresh session review the diff and try to disprove it.
8. **Close the session:**
   - Commit with the item id in the message (on a branch with a PR if the user works that way).
   - Set the item to `done`, or leave it `in_progress` or `blocked` with `notes`.
   - Rewrite "Current state" in `tasks/progress.md`, add this session's entry, and move entries beyond the last ~5 to the archive.
   - Update `docs/spec.md` and `README.md` if design, setup or usage changed. Add any user correction to `tasks/lessons.md`.

## Part 3: Over the project's lifetime

- **Re-plan when the backlog runs low** or new needs appear. With the user: update needs and requirements first, then derive new backlog items. Changes flow down the chain, never up.
- **Run `trace.py` regularly** (e.g. every few items, and before calling a milestone done) and close the gaps it finds.
- **Keep the spec honest.** If code and spec disagree, raise it and fix one or the other. Record important decisions and their reasons.
- **Don't change scope silently.** If a requirement seems wrong, say so and propose an update.
- **Treat maintenance as backlog items:** dependency updates, refactors, flaky tests and tech debt, each with `verify` steps.
- **Prune.** Keep progress.md under the limit, and merge or drop lessons that no longer apply.
- **Keep CLAUDE.md current** when commands, structure or conventions change.

## CLAUDE.md template

CLAUDE.md is read in every session, even when this skill isn't loaded, so the session routine lives there too:

```markdown
# <Project name>

<One sentence: what it is and who it's for.>

## Commands
- Install: <command>
- Run: <command>
- Test: <command>
- Lint/format: <command>

## Key files
- docs/brief.md: user needs (UN-n) and scope
- docs/requirements.md: requirements (REQ-nnn) with acceptance criteria
- docs/spec.md: architecture and decisions
- tasks/backlog.json: prioritized work items; change only status and notes
- tasks/progress.md: handoff note; read at the start, update at the end
- tasks/lessons.md: past corrections; read before starting work

## Session routine
Follow the managing-coding-projects skill. In short:
1. Read progress.md and lessons.md, check git log and run the tests.
2. Take the requested item, or the highest-priority ready item in backlog.json.
3. Name tests after the REQ id they cover; run every verify step before marking done.
4. Commit with the item id; update backlog status, progress.md (keep it under ~80 lines), and the spec if needed.
- Never commit secrets. Never change scope or requirements without the user.
```

## Avoid

- Hand-kept test case lists or test requirement files that duplicate acceptance criteria.
- A progress file that grows without limit, or reading the archive every session.
- Editing backlog items' content or priorities without the user.
- Creating a repo or pushing for the first time without the user's confirmation.
- Implementing before the user has reviewed the needs and requirements.
