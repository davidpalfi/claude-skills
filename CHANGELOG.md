# Changelog

## dev-workflow 3.0.0 (2026-12-21)
Less procedure, more verification: current models plan their own steps, so the prompts say what must be true and the scripts check it.
- **The gate** (`gate.py`): one command runs the guard, the item's verify commands and the checks. The implementer uses it as its finish line; the dispatcher runs the same thing. Verify commands used to be run only by the agents.
- **Parallel items:** `dispatch.py --parallel N` works on independent items in separate git worktrees and merges them one by one. `"setup"` in the backlog lists commands that prepare a new worktree.
- **Merging into a base that moved:** the base is merged into the item's branch and the gate runs again before the merge. Conflicts and failures go back to the implementer, then to a new review, instead of blocking the item. This also applies when a reused branch conflicts with main.
- **Review by risk:** an item marked `"review": "auto"` can be merged without the reviewer. The script, not an agent, decides from the change itself.
- **Shorter agents:** the implementer's fixed steps are gone; it gets a goal, a finish line and limits, and may use subagents. The reviewer tries the behaviour instead of rerunning checks. Neither loads the working-from-specs skill any more.
- **Bigger items:** the guidance is one outcome per item, often a whole feature. Limits went up to match: 400 implementer turns, 100 reviewer turns, 180 minutes.
- `tasks/progress.md` and `tasks/lessons.md` are gone: the backlog's notes, the reviews and git hold the state, and corrections go in `CLAUDE.md`. The CLAUDE.md template is about half as long.
- `--push` no longer stops the run when someone else pushed to the base branch meanwhile.
- The report on denied commands points out that writing outside the project is always denied. The settings example allows `printf`, so the reviewer can make input files.
- To update a project, see "Updating a project to a newer plugin version" in the planning skill.

## Repository (2026-12-10, later)
- The repository is public. The root README is a short catalog of the plugins; dev-workflow's manual moved to `plugins/dev-workflow/README.md`.

## dev-workflow 2.3.0 (2026-12-10)
Found by a first cloud session, where the plugin wasn't loaded and the session began building an item by hand, without the guard, the checks gate or the reviewer.
- The CLAUDE.md template has a "Workflow commands" section: the plugin's commands and scripts, and a rule that a session must stop and say so when it's asked to run backlog items but the plugin isn't loaded. It lives in the project, so it holds even when the plugin is missing. A new rule: never build, merge or push an item's work outside the dispatcher.
- New command `/dev-workflow:help [question]`: a quick reference of the commands, scripts and the usual flow.
- The planning skill says how to update a project to a newer plugin version, including bringing over new CLAUDE.md sections.

## dev-workflow 2.2.0 (2026-12-10)
A Claude Code session can now be the dispatcher, for example a cloud session you follow from your phone.
- New skill `dispatching-the-backlog` and command `/dev-workflow:dispatch`. The session runs the implementer and reviewer as subagents, each with a fresh context, and calls `dispatch.py session` steps between them.
- New `dispatch.py session start | implemented | reviewed | next | status`. The script keeps the run's state in `.git/dev-workflow/session.json`, checks that steps come in order, and decides every outcome as a terminal run does: branch, guard and checks, verdict, send-back cap, merge or leave for the user, pre-existing findings as drafts, push. `--timeout` leaves an item for the user when its agent ran longer than the limit.
- The implementer and reviewer have `maxTurns` (150 and 60) in their definitions, so the caps hold however they are started. In a terminal run, `--implementer-turns` and `--reviewer-turns` still apply, but can't go above these.
- The terminal dispatcher is rebuilt on the same steps; its behaviour is unchanged.

## dev-workflow 2.1.4 (2026-12-10)
Fixes found when the dispatcher ran in a fresh clone.
- In a folder Claude Code hasn't trusted, the project's `.claude/settings.json` isn't applied, so the agents' commands were denied even though allow rules covered them, and the item ended up blocked. The dispatcher now checks Claude Code's config (`~/.claude.json`, or `$CLAUDE_CONFIG_DIR/.claude.json`) at startup and refuses to start in an untrusted folder (exit 2). If the config can't be read, it only warns.
- The denial report lists commands that were denied although an allow rule covers them apart from those with no rule, with a hint to check the folder's trust and deny or ask rules.
- The README guide and the planning skill say to open `claude` in the dispatcher's clone once and accept the trust prompt.

## dev-workflow 2.1.3 (2026-12-10)
Fixes found by a first unattended run on a small project.
- The implementer and reviewer chained commands (`;`, `&&`, pipes) and mixed in `cat`, `ls`, `echo` and `python3 -c`, so whole command lines were denied. Both agents now read files with Read, Grep and Glob, run one command per Bash call, and note a denied command instead of working around it.
- The dispatcher's denial report names only the parts of a command line that no allow rule in `.claude/settings.json` covers, instead of the whole line. The full commands stay in the run's log.
- The dispatcher checks that Claude Code can be found before it changes anything, also with `--dry-run`, and exits with 2 ("could not start") if not. Before, it created the item's branch and then stopped with exit 1.
- The `.claude/settings.json` example in the planning skill allows read-only commands (`ls`, `cat`, `head`, `tail`, `wc`, `grep`, `pwd`, `git show`) and warns against allowing `python3 -c`.

## Repository (2026-12-10)
- MIT license; safety notes in the README.

## dev-workflow 2.1.2 (2026-12-10)
- The marketplace is renamed from `david-skills` to `davidpalfi-skills`. Install with `dev-workflow@davidpalfi-skills`. Projects set up earlier: in `.claude/settings.json`, rename the `extraKnownMarketplaces` key to `davidpalfi-skills` and change `enabledPlugins` to `dev-workflow@davidpalfi-skills`.

## dev-workflow 2.1.1 (2026-12-10)
Fixes found by running the agents headless (`claude -p --agent`) before a first pilot.
- The agents' `skills: working-from-specs` line does not preload the skill when the agent runs as the main agent, which is how the dispatcher runs it. The agents and the dispatcher's prompts now load `dev-workflow:working-from-specs` with the Skill tool as their first step.
- The dispatcher runs agents with `--output-format json`. Commands an agent was denied for lack of an allow rule are printed after its run, added to the notes of an item the implementer could not finish, and noted in the review when the reviewer was denied. Running out of turns is read from the result (`error_max_turns`) instead of matched in the output text.

## dev-workflow 2.1.0 (2026-12-10)
Keeps implementer–reviewer rounds short and within the item's scope.
- The reviewer answers under "Must fix", "Pre-existing", "Disputes" and "Suggestions". Only "Must fix" findings, which must be about lines the item changed or criteria it covers, send an item back; CHANGES with none counts as APPROVE.
- "Pre-existing" problems become draft backlog items on main for refinement.
- Follow-up reviews see only the fix commits (`git diff <reviewed commit>..HEAD`) and whether earlier findings were fixed; files the fixes changed that no finding mentions are flagged.
- The implementer changes only what findings require, or disputes a finding; an upheld dispute goes straight to the user.
- Defaults: one send-back (`--max-rounds 1`); turn limits per run (`--implementer-turns 150`, `--reviewer-turns 60`); an implementer that runs out of turns leaves its item blocked as too big. Review round numbers continue when a branch is reused.
- Planning: set up a skeleton whose checks pass before any item is ready (an empty test run fails on some runners and would block the first item).

## dev-workflow 2.0.0 (2026-12-10)
Built for unattended agents with separate roles. Breaking: the skill is split and renamed, and the backlog statuses changed (see "Upgrading from version 1" in the planning skill).
- `managing-coding-projects` split into `planning-coding-projects` (you and your main session) and `working-from-specs` (shared rules every role loads).
- New `implementer` and `reviewer` agents, and a `/dev-workflow:refine` command.
- Statuses: `draft`, `ready`, `in_progress`, `in_review`, `done`, `needs_input`, `blocked`. Agents only pick `ready` items; only the user sets `ready`; agents ask questions through `needs_input` instead of waiting.
- Definition of Ready, and a Definition of Done in the CLAUDE.md template; backlog `checks` commands; optional item `scope`; `check:` verify steps replace `manual:`.
- Refinement: when to hold it, what to cover, and `agenda.py` to collect the agenda.
- Workflow scripts are copied into each project's `tools/workflow/`. New: `dispatch.py`, `backlog_guard.py`, `set_status.py`, `agenda.py`.
- Fixes: `trace.py` no longer counts variables like `req2` as requirement ids; `next_task.py --check` finds dependency loops.
- Templates for the brief, spec and CLAUDE.md; `.claude/settings.json` guidance; tests for the scripts.

## dev-workflow 1.1.0 (2026-12-10)
- Traceability chain: user needs (UN-n) → requirements (REQ-nnn) with acceptance criteria → tests named with the REQ id.
- `tasks/backlog.json`: prioritized items with dependencies and verify steps; agents change only status and notes.
- `tasks/progress.md`: short handoff note (~80 lines, last ~5 sessions), older entries moved to an archive.
- Session routine: read progress, check git log, run tests, pick the next ready item.
- New scripts: `next_task.py`, `trace.py`.

## dev-workflow 1.0.0 (2026-12-10)
- First version of the managing-coding-projects skill.
