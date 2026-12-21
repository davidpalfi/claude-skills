---
name: planning-coding-projects
description: Plans a spec-driven coding project with the user - sets up the GitHub repo and project files, turns user needs into requirements with acceptance criteria, writes the backlog that implementer and reviewer agents work from, runs backlog refinement, and starts the agents. Use when starting a new coding project, app or tool, adopting an existing repo, changing requirements, refining or re-planning the backlog, or running the dispatcher.
---

# Planning coding projects

You work with the user, who decides what to build and how it will be checked. The implementer and reviewer agents then build it unattended, from what you write here. A vague item is where an agent guesses and builds the wrong thing, so this planning is where the user's time pays off most. Say what must be true and how it is checked; leave how to build it to the implementer.

**First load the working-from-specs skill**: it defines the file formats, statuses, Definition of Ready and Definition of Done used below.

Pick the part that fits:
- **New project** → Part 1, then Part 3
- **Existing repo without these files** → Part 1, deriving the brief from the code and the user's answers
- **Project on version 1 of this skill** (statuses `todo`) → Upgrading from version 1
- **Refinement, or the direction changed** → Part 2
- **Running the agents** → Part 3

## Part 1: Setting up

1. **Clarify needs.** Ask a few focused questions: who the users are, what they need, what's in and out of scope for a first version, what "done" looks like, any milestones, and stack or hosting preferences. If the approach is unclear, suggest a quick throwaway prototype first.
2. **Create the GitHub repo.**
   - Check `gh auth status`. If not signed in, ask the user to run `gh auth login` themselves. Never handle their credentials.
   - Propose a short, lowercase, hyphenated name. **Confirm the name, owner and visibility with the user before creating it.** The default is private.
   - `git init -b main`, then `gh repo create <name> --private --source=. --remote=origin`.
   - Add a `.gitignore` for the stack. Secrets go in `.env` (ignored), with a `.env.example` listing variable names only. Add a license only if asked.
3. **Write `docs/brief.md`** from [templates/brief.md](templates/brief.md), with the needs as `UN-1`, `UN-2`, …. For an existing project, don't invent intent.
4. **Write `docs/requirements.md`** from the needs. Then **get the user to review the brief and requirements before anything else.** This is where their judgment matters most.
5. **Write `docs/spec.md`** from [templates/spec.md](templates/spec.md): architecture, data model, interfaces, constraints, testing approach.
6. **Install the workflow tools:** `mkdir -p tools/workflow && cp "${CLAUDE_SKILL_DIR}"/scripts/*.py tools/workflow/`. To update them later, copy again.
7. **Write `tasks/backlog.json`.** Add the `checks` commands, and create a minimal skeleton (for example one smoke test) so every check passes before any work starts: an implementer stops as `blocked` if the tests fail before it changes anything, and some test runners fail when they find no tests. Write the items as `draft`, covering every requirement. Make them feature-sized, not steps: one item, one outcome. Add `depends_on` where an item builds on another's code, and leave it out where it doesn't, so items can run in parallel. Suggest `"review": "auto"` for small items where a mistake is cheap. Add `setup` if the project needs installed dependencies. Then go through them with the user against the Definition of Ready and set the ones that pass to `ready`. Run `python3 tools/workflow/next_task.py --check` and `python3 tools/workflow/trace.py`.
8. **Create the remaining files:** `README.md`, `CLAUDE.md` from [templates/CLAUDE.md](templates/CLAUDE.md), and `.claude/settings.json` (below).
9. **Commit and push:** `git add -A`, `git commit -m "Project setup: needs, requirements, backlog, agent rules"`, and after the user confirms, `git push -u origin main`. Tell the user the repo URL and the first ready items.

### .claude/settings.json

It makes the plugin available in every clone of the project and lets agents run their commands without a person approving each one. List the project's install, test, lint and build commands (with `*` where agents add flags, such as `-q` or `-k REQ001`), the git commands agents use, read-only commands, and the workflow tools. Keep anything risky out, including `python3 -c` and other interpreters run on inline code: they let an agent run anything.

```json
{
  "extraKnownMarketplaces": {
    "davidpalfi-skills": { "source": { "source": "github", "repo": "davidpalfi/claude-skills" } }
  },
  "enabledPlugins": { "dev-workflow@davidpalfi-skills": true },
  "permissions": {
    "allow": [
      "Bash(npm ci)", "Bash(npm test *)", "Bash(npm run lint *)",
      "Bash(git status *)", "Bash(git diff *)", "Bash(git log *)", "Bash(git show *)", "Bash(git add *)", "Bash(git commit *)",
      "Bash(ls *)", "Bash(cat *)", "Bash(head *)", "Bash(tail *)", "Bash(wc *)", "Bash(grep *)", "Bash(pwd)", "Bash(printf *)",
      "Bash(python3 tools/workflow/*)"
    ]
  }
}
```

## Part 2: Refinement

Refinement is where the backlog and documents grow with the project. Agents only propose (in notes and `draft` items); here the user decides.

**When:** as soon as one of these happens, and otherwise weekly or every ~10 finished items:
- fewer than ~3–5 items are `ready`;
- an item went to `needs_input` or `blocked`;
- an item ran out of review rounds or turns, or was sent back because its criteria were unclear;
- the reviewer reported pre-existing problems (they arrive as `draft` items);
- a milestone finished;
- the user's needs changed.

**How:**
1. Run `python3 tools/workflow/agenda.py` and go through it with the user, one topic at a time.
2. **Waiting items:** add the user's answer to the notes, then set the item back to `ready`, or rewrite or split it. Its work so far stays on branch `item/T-nnn`, and its reviews are in `tasks/reviews/T-nnn.md` on that branch.
3. **Items that got stuck:** look at why first. Unclear criteria need rewriting, not splitting. Split only if the item really held several outcomes; set the old one to `draft` with a note pointing to the new ones.
4. **Drafts:** check each against the Definition of Ready with the user; set the ones that pass to `ready`. Drafts the dispatcher made from the reviewer's "Pre-existing" findings have no requirements or verify steps yet: decide whether each is worth doing, and fill them in or drop them.
5. **New or changed needs:** update the brief, then the requirements (with the user's approval), then derive items. Mark dropped requirements `(withdrawn)`.
6. **Gaps from trace.py:** a requirement with no item gets one; tests pointing at unknown requirements get fixed.
7. **Priorities:** re-order so the ready queue holds what matters most next.
8. **Lessons:** put corrections that keep coming up into `CLAUDE.md`, or better, into a check that enforces them; drop ones that no longer apply. If a lesson would apply to every project, suggest a change to the dev-workflow plugin itself.
9. **Milestone finished:** the user checks the result themselves (the human acceptance check that verify steps leave out). Record what they find as new items or requirement changes.
10. **Commit** on main: `Refinement: <what changed>`.

Avoid editing items that are `in_progress` or `in_review` while the dispatcher runs; wait until it stops.

## Part 3: Running the agents

**With the dispatcher** (unattended):
1. Use a separate clone that nobody edits while it runs. Open `claude` in it once and accept the trust prompt: in a folder Claude Code hasn't trusted, `.claude/settings.json` isn't applied, so the agents' commands are denied, and the dispatcher refuses to start. The Claude Code it calls needs the dev-workflow plugin; `.claude/settings.json` enables it once the folder is trusted.
2. Start with `python3 tools/workflow/dispatch.py --dry-run` to see the next item, then `python3 tools/workflow/dispatch.py` for one item, or `--max-items 5`. `--parallel 3` works on three independent items at once, each in its own git worktree under `.worktrees/`; it uses your plan's limits up faster. Items that share a port, database or other outside resource can't run in parallel unless the project keeps them apart. `--push` pulls main before each item and pushes after each change, so the user sees results on GitHub.
3. Agent runs accept file edits; commands need the allow rules in `.claude/settings.json`. A command without one is denied, not asked about: the dispatcher prints the denied commands after each run and adds them to the notes of an item the implementer could not finish. Add allow rules for the ones the work needs and set the item back to `ready`. Wider permissions (`--claude-args "--permission-mode bypassPermissions"`) belong only in an isolated container or VM.
4. If Claude Code can't find the agents, check their names under `/agents` and pass them with `--implementer` and `--reviewer`.
5. Limits keep runs from going on: an item is sent back to the implementer at most once (`--max-rounds`), and each run has a turn limit (`--implementer-turns 400`, `--reviewer-turns 100`) and a time limit (`--timeout 180` minutes). An item that hits one goes to you instead of looping.
6. Logs are in `.git/dev-workflow/logs/`. Each run costs a full agent session, so start with a few items and look at the results before running more.

**In a session** (cloud, or local with the user watching): use the dispatching-the-backlog skill (`/dev-workflow:dispatch --max-items 5 --push`). The session runs the agents as subagents and `dispatch.py session` decides every outcome, with the same rules as the script. Don't run the agents and merge by hand: that skips the gate and the round cap. A session works on one item at a time.

After a run, the agenda (Part 2) shows what's waiting on the user.

## Updating a project to a newer plugin version
1. Copy the tools again (Part 1 step 6).
2. Compare the project's `CLAUDE.md` with [templates/CLAUDE.md](templates/CLAUDE.md) and bring over what changed. Keep the project's own commands and conventions.
3. From 2.x to 3.0: `CLAUDE.md` is shorter, so replace its workflow sections instead of adding to them. Move what still matters in `tasks/lessons.md` to its Conventions, then delete `tasks/lessons.md` and `tasks/progress.md`. Merge drafts and ready items that are steps of one feature. Add `setup` to the backlog for `--parallel`. Check that every plain verify step is a command that ends by itself: the gate now runs them.
4. Commit: `Update to dev-workflow <version>`.

## Upgrading from version 1

1. Copy the tools (Part 1 step 6); `next_task.py` is replaced, the others are new.
2. In `tasks/backlog.json`: `todo` becomes `ready` if the item meets the Definition of Ready, otherwise `draft`. Turn `manual:` verify steps into `check:` steps an agent can do, or move them to a milestone check. Add `checks`.
3. Replace the session routine in `CLAUDE.md` with the one in the template, including the Definition of Done. Add `.claude/settings.json`.
4. Run `next_task.py --check` and `trace.py`, then commit: `Upgrade to dev-workflow 2`.

## Avoid

- Implementing before the user has reviewed the needs and requirements.
- Setting an item to `ready` that fails the Definition of Ready to keep agents busy.
- Changing requirements or scope without the user.
- Creating a repo or pushing for the first time without the user's confirmation.
