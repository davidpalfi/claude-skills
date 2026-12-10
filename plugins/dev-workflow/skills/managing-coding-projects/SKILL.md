---
name: managing-coding-projects
description: Runs a coding project through its whole lifetime - setting it up with a GitHub repo, living spec, task list and CLAUDE.md, then planning, building, verifying and maintaining it task by task. Use when starting a new coding project, app, tool or repo, or when planning, implementing, reviewing or re-planning work in an existing one.
---

# Managing coding projects

The user decides WHAT to build and HOW it will be checked. Agents handle the HOW of building it. The main risk is confidently building the wrong thing, so keep intent written down and up to date for the whole life of the project.

Pick the section that fits the situation:
- **New project** → Part 1, then Part 2 for every task
- **Existing project without these files** → Part 1, steps 3–5 (adopt), then Part 2
- **Ongoing work** → Part 2
- **Direction changed, or the backlog is stale** → Part 3

## Project files

| File | Purpose |
|---|---|
| `README.md` | What it is, how to install, run and test it |
| `CLAUDE.md` | Commands and working rules every session reads (template at the end) |
| `docs/brief.md` | One page: users, needs, scope, non-goals, definition of done |
| `docs/spec.md` | Living source of truth: behavior, architecture, data model, interfaces, constraints, security, testing strategy, decisions with reasons |
| `tasks/todo.md` | Short list of the next few vertical slices, each with acceptance criteria and how it is verified |
| `tasks/lessons.md` | Corrections from the user, written as rules for next time |

## Part 1: Setting up

1. **Clarify the brief.** Ask a few focused questions before anything else: who it's for, the problem it solves, what's in and out of scope for a first version, what "done" looks like and how to check it, and any stack or hosting preferences. If the approach is unclear, suggest a quick throwaway prototype first.
2. **Create the GitHub repo.**
   - Check `gh auth status`. If not signed in, ask the user to run `gh auth login` themselves. Never handle their credentials.
   - Propose a short, lowercase, hyphenated name. **Confirm the name, owner and visibility with the user before creating it.** The default is private.
   - `git init -b main` then `gh repo create <name> --private --source=. --remote=origin`.
   - Add a `.gitignore` for the stack. Secrets go in `.env` (ignored), with a `.env.example` listing variable names only. Add a license only if asked.
3. **Scaffold the project files** in the table above. For an existing project, fill them from the code and the user's answers rather than inventing intent.
4. **Write the spec and get it reviewed.** Draft `docs/spec.md` from the brief, and ask the user to review it before any implementation.
5. **Write the first tasks** in `tasks/todo.md`: thin vertical slices, each finishable and verifiable in one fresh session. Plan only the next few.
6. **Commit and push:** `git add -A`, `git commit -m "Project setup: brief, spec, tasks, agent rules"`, `git push -u origin main`. Tell the user the repo URL and the first task.

## Part 2: Working on a task

1. **Load context:** `CLAUDE.md`, the relevant parts of `docs/spec.md`, `tasks/lessons.md`, and the task's acceptance criteria.
2. **Size the planning to the task.** Small, clearly scoped changes (typo, log line, rename): just do them. Otherwise explore the relevant code, plan, then implement, keeping research and planning separate from coding.
3. **Ask when it's vague.** If a request is unclear and a wrong guess would be costly, ask before coding.
4. **Verify with evidence you ran yourself:** tests, build, lint, a screenshot for UI. Prefer writing tests first, then implementing until they pass. Never call a task done without running its checks.
5. **Get a second opinion on risky changes.** Have a separate subagent or fresh session review the diff and try to disprove it.
6. **Close the loop:**
   - Commit with a clear message (on a branch with a PR if the user works that way).
   - Tick the task off in `tasks/todo.md`.
   - Update `docs/spec.md` if behavior or design changed, and `README.md` if setup or usage changed.
   - Add any user correction to `tasks/lessons.md`.
7. **If the session ends mid-task**, write progress and next steps into `tasks/todo.md`.

## Part 3: Over the project's lifetime

- **Re-plan regularly.** When `tasks/todo.md` runs low, or what was learned changes the picture, review the brief and spec with the user and write the next few slices.
- **Keep the spec honest.** If code and spec disagree, raise it and fix one or the other. Record important decisions and their reasons in the spec.
- **Don't change scope silently.** If the spec seems wrong, say so and propose an update.
- **Make maintenance a task like any other:** dependency updates, refactors, flaky tests and tech debt go into `tasks/todo.md` with their own acceptance criteria.
- **Prune.** Remove done or obsolete tasks, and merge or drop lessons that no longer apply, so the files stay short enough to read every session.
- **Keep CLAUDE.md current** when commands, structure or conventions change.

## CLAUDE.md template

CLAUDE.md is read in every session, even when this skill isn't loaded, so the core rules live there too. Fill in the commands for the stack:

```markdown
# <Project name>

<One sentence: what it is and who it's for.>

## Commands
- Install: <command>
- Run: <command>
- Test: <command>
- Lint/format: <command>

## Key files
- docs/brief.md: goals and scope
- docs/spec.md: living spec, the source of truth
- tasks/todo.md: next tasks with acceptance criteria
- tasks/lessons.md: past corrections; read before starting work

## Working rules
Follow the managing-coding-projects skill. In short:
- One task per session; rely on these files, not chat history.
- Explore, plan, then implement; skip the plan for small, clear changes.
- Ask before coding when a request is vague and a wrong guess would be costly.
- Verify with checks you ran yourself; never claim done without them.
- After each task: commit, tick it off, update the spec and README if needed, log corrections in lessons.md.
- Never commit secrets. Never change scope silently.
```

## Avoid

- Large upfront backlogs, story points, or detailed plans for work far in the future.
- Creating a repo or pushing for the first time without the user's confirmation.
- Implementing before the user has reviewed the spec.
- Letting the spec, README or CLAUDE.md go stale.
