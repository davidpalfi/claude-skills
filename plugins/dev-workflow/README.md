# dev-workflow

A spec-driven way to run coding projects: you work out the needs, requirements and backlog with Claude, and agents build the backlog items unattended.

The split: you decide what must be true and how it is checked, scripts enforce it, and the agents choose how to get there. The agent prompts hold a goal, a finish line and limits, not a procedure.

## What's in it

| Part | Name | Role |
|---|---|---|
| Skill | `planning-coding-projects` | You and your main session: repo setup, brief, requirements, backlog, refinement, running the agents. Installs the tools below into each project. |
| Skill | `working-from-specs` | The reference for the project files: the needs → requirements → tests chain, file formats, statuses, Definition of Ready, Definition of Done. |
| Agent | `implementer` | Builds one ready item, a whole feature if need be, until the gate passes. Plans its own steps and may use subagents. Never waits for answers; asks through `needs_input`. |
| Agent | `reviewer` | Read-only, with fresh eyes. Tries the behaviour against the acceptance criteria, looks for what the gate can't see (weak tests, bugs, scope creep), and answers `VERDICT: APPROVE` or `CHANGES`. |
| Skill | `dispatching-the-backlog` | Makes a session the dispatcher: it runs the implementer and reviewer as subagents, each with a fresh context, while `dispatch.py session` decides every outcome. For cloud sessions, or any session you want to watch. |
| Command | `/dev-workflow:refine` | Starts a backlog refinement session from the agenda. |
| Command | `/dev-workflow:dispatch` | Starts the dispatching-the-backlog skill in this session. |
| Command | `/dev-workflow:help` | A quick reference: commands, scripts and the usual flow. Add a question: `/dev-workflow:help how do I run it overnight?` |

Tools copied into each project's `tools/workflow/`:

| Script | What it does |
|---|---|
| `dispatch.py` | Runs ready items, one at a time or several in parallel worktrees (`--parallel`): branch → implementer → gate → reviewer (unless the item is low-risk) → gate again if main moved → merge, or back to the implementer (once by default), or to you. Keeps reviews to the item's scope: only "Must fix" findings send an item back, later rounds see only the fix commits, problems in untouched code become draft items, and disputes go to you. `dispatch.py session …` runs the same steps one at a time for a dispatcher session. |
| `gate.py` | The finish line, for agents and dispatcher alike: the guard, the item's verify commands and the project's checks. Also decides whether a low-risk item can skip the reviewer. |
| `backlog_guard.py` | Fails on changes agents may not make (requirements, backlog content, statuses, protected folders); warns the reviewer about deleted, skipped or changed tests. |
| `next_task.py` | Validates the backlog (including dependency loops) and picks the next ready item. |
| `set_status.py` | Changes one item's status and notes without touching anything else. |
| `trace.py` | Finds requirements without tests or backlog items, and ids that point nowhere. |
| `agenda.py` | Collects the refinement agenda: questions waiting on you, the ready queue, drafts, stale items, unmerged branches, lessons, trace gaps. |

## Install

In Claude Code:

```
/plugin marketplace add davidpalfi/claude-skills
/plugin install dev-workflow@davidpalfi-skills
```

Then ask Claude to plan a new project, or adopt an existing repo: the `planning-coding-projects` skill sets up the project files, copies the tools into `tools/workflow/` and writes the backlog with you. `/dev-workflow:help` shows the commands any time.

## Example project

[davidpalfi/python-greeter](https://github.com/davidpalfi/python-greeter) was planned with this plugin and built entirely by its agents. The code is a deliberately tiny greeter; look at the process instead: the brief and requirements in `docs/`, the backlog in `tasks/backlog.json`, the reviews in `tasks/reviews/`, the tests named with their requirement ids, and the git log, where each item goes from `T-nnn: tests for REQ-nnn` to `T-nnn: approved by the reviewer`.

## Running it overnight

Start the dispatcher before bed and find the backlog built in the morning. The dispatcher only builds; it never plans or decides. How much is done by morning depends on the planning you do before you start it.

### 1. Before you start: plan the work
- **Get every item you want built to `ready`.** The dispatcher skips `draft` items and items whose `depends_on` aren't `done`.
- **Make items whole features, not steps.** Every item costs a fresh implementer and usually a review, so many tiny ones waste time and context. What matters is that its criteria are clear and its verify steps prove it works.
- **Mark small, low-stakes items `"review": "auto"`.** They merge on the gate alone if the change turns out small and leaves existing tests alone.
- **Prefer a wide backlog to long dependency chains.** An item left at `needs_input` or `blocked` doesn't stop the run, but everything that depends on it waits until morning.
- **Answer open questions now.** Anything an agent would have to ask you becomes `needs_input` and sits idle all night.

### 2. Make sure commands won't be denied
Agents can only run commands that `.claude/settings.json` allows. A command without an allow rule is denied, not asked about, and its item ends up `blocked`. Allow the whole toolchain (install, test, lint, build), then run one item while you're awake: the dispatcher prints any denied commands after each run.

### 3. Start it
In a separate clone that nobody edits while it runs:

```bash
git clone <repo-url> ~/src/<project>-night
```

Open Claude Code there once and accept the trust prompt, then quit it. In a folder Claude Code hasn't trusted, the project's `.claude/settings.json` isn't applied, so the agents' commands are denied; the dispatcher refuses to start in one:

```bash
cd ~/src/<project>-night && claude
```

Install the project's dependencies there, then check what it would run first. This also checks that `claude` is found and that the folder is trusted. If `claude` isn't found, open a new terminal (a fresh install adds itself to PATH only in new shells) or pass `--claude` with its path:

```bash
python3 tools/workflow/dispatch.py --dry-run
```

Start the run in the background, with the Mac kept awake:

```bash
caffeinate -i nohup python3 tools/workflow/dispatch.py --max-items 30 --parallel 3 --push > ~/src/<project>-night.log 2>&1 &
```

- **Write the log outside the clone.** A log file inside it is an untracked file, and the dispatcher refuses to start (exit code 2).
- `caffeinate -i` keeps macOS from sleeping. Keep the machine plugged in. On Linux, use `systemd-inhibit` or turn off suspend.
- `--push` pushes after each item, so you can follow progress on GitHub from your phone.
- `--parallel 3` works on up to three independent items at once, each in its own git worktree in `.worktrees/`. Leave it out for one at a time. Fresh worktrees have no installed dependencies or `.env`: list the commands that provide them under `"setup"` in `tasks/backlog.json`. Items that use the same port or database can get in each other's way.
- `--max-items` caps how many items the run takes on, and with it how much usage it spends: each item is a full implementer session, and usually a reviewer session. Parallel runs reach your plan's limits sooner.
- Make sure Claude Code is signed in and your plan has usage left: if it runs out mid-run, the run stops.

### 4. Follow the progress
Watch the live summary, one `[dispatch] …` line per step (`running …`, `T-003: done and merged into main`, `T-004: left as needs_input`):

```bash
tail -f ~/src/<project>-night.log
```

Each agent run has its own full log; the summary prints its path when the run starts. To list them, newest first:

```bash
ls -t ~/src/<project>-night/.git/dev-workflow/logs/
```

Check whether it is still running:

```bash
pgrep -fl dispatch.py
```

### 5. See whether it finished
- The shell reports the background job ending: exit 0 means done or nothing left to run; 1 means it stopped on a problem; 2 means it couldn't start.
- The last lines of the log say why it stopped:
  - `nothing ready: …` means there was no ready item left to take, either because everything is done or because the rest is waiting on you.
  - `stopping: …` means a problem stopped the run.

### 6. In the morning
Run the agenda and go through it in a refinement session (`/dev-workflow:refine`):

```bash
python3 tools/workflow/agenda.py
```

It lists:
- items waiting on you, with their questions in the notes;
- drafts made from the reviewer's findings in code the items didn't touch;
- items that ran out of review rounds or turns.

Then try the result yourself: automated verify steps leave out the hands-on check.

## Running it in a session (cloud or local)

Instead of the script in a terminal, a Claude Code session can be the dispatcher: open a session on the repo, for example a cloud session you follow from the Claude app on your phone, and type:

```
/dev-workflow:dispatch --max-items 5 --push
```

The session runs each item's implementer and reviewer as subagents, so every agent starts with a fresh context. Between them it calls `dispatch.py session` steps, and those decide everything, exactly as a terminal run does: the branch, the gate, whether to review, the verdict, the send-back cap, the merge and the push. The session can't merge an item the guard rejected or skip the round cap; it only runs the agents and passes on their answers.

Differences from a terminal run:
- It works on one item at a time; `--parallel` is for the terminal.
- The agents run inside the session, with its permissions, so there's no trust check: if the session can run a command, so can they.
- The implementer and reviewer stop after 400 and 100 turns (`maxTurns` in their definitions). `--timeout` (minutes per agent run) can't stop a running agent; an item whose agent took longer is left for you instead of going on.
- If the session ends mid-run, nothing is lost: each item ends with a commit. `dispatch.py session status` shows where a run stopped; a new session continues it, or starts again with `session start --restart`.

For a cloud session:
- The session needs the dev-workflow plugin: the project's `.claude/settings.json` enables it, so the cloud session must be able to fetch this marketplace's repository. If the plugin isn't loaded, the project's `CLAUDE.md` (from the 2.3.0 template) tells the session to stop and say so, instead of building items by hand without the guard and the review.
- Give the cloud environment a setup script that installs the project's dependencies (for example `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`), and network access to the package registry.

## Safety

The dispatcher runs Claude Code agents unattended: they edit files, run the commands your project allows, and commit.
- Run it in a separate clone that you don't edit while it runs, and that Claude Code trusts. It refuses to start on a working tree with uncommitted changes, or in a folder Claude Code hasn't trusted.
- By default agents may edit files (`--permission-mode acceptEdits`); commands need allow rules in the project's `.claude/settings.json`. Keep those rules to the commands the project needs.
- Use wider permissions (`--claude-args "--permission-mode bypassPermissions"`) only in an isolated container or VM.
- Each agent run uses your Claude plan's usage. Start with `--dry-run`, then one item, and read the results before running more.
- Items marked `"review": "auto"` can be merged without any review. Don't use it where a mistake would be costly.
- Review what gets merged. The gate and the reviewer agent reduce mistakes; they don't replace your judgment.

## Is it worth it?

Compare before you trust the process: build one real feature with the dispatcher, and the same one in a single plain session given only the spec and the checks, each on its own branch. Compare the result, the time and the usage. If the plain session is as good for your kind of project, use fewer reviews or none. Do it again when a new model comes out: parts of this plugin exist to cover for things models couldn't do yet.

## Changes

See [CHANGELOG.md](../../CHANGELOG.md).
