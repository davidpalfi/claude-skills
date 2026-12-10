# claude-skills

My personal Claude Code skills, packaged as a plugin marketplace.

## Install

In Claude Code:

```
/plugin marketplace add davidpalfi/claude-skills
/plugin install dev-workflow@davidpalfi-skills
```

Pull the latest changes later with:

```
/plugin marketplace update davidpalfi-skills
```

## Plugins

### dev-workflow

A spec-driven way to run coding projects: you work out the needs, requirements and backlog with Claude, and agents build the backlog items unattended.

| Part | Name | Role |
|---|---|---|
| Skill | `planning-coding-projects` | You and your main session: repo setup, brief, requirements, backlog, refinement, running the agents. Installs the tools below into each project. |
| Skill | `working-from-specs` | Shared rules every role loads: the needs → requirements → tests chain, file formats, statuses, Definition of Ready, Definition of Done. |
| Agent | `implementer` | Builds one ready item: tests from the acceptance criteria first, then code, verify steps, hand-off to review. Never waits for answers; asks through `needs_input`. |
| Agent | `reviewer` | Read-only. Reruns the checks, matches tests to acceptance criteria, looks for weakened tests and scope creep, and answers `VERDICT: APPROVE` or `CHANGES`. |
| Command | `/dev-workflow:refine` | Starts a backlog refinement session from the agenda. |

Tools copied into each project's `tools/workflow/`:

| Script | What it does |
|---|---|
| `dispatch.py` | Runs ready items one at a time: branch → implementer → guard and checks → reviewer → merge, or back to the implementer (once by default), or to you. Keeps reviews to the item's scope: only "Must fix" findings send an item back, later rounds see only the fix commits, problems in untouched code become draft items, and disputes go to you. |
| `backlog_guard.py` | Fails on changes agents may not make (requirements, backlog content, statuses, protected folders); warns the reviewer about deleted, skipped or changed tests. |
| `next_task.py` | Validates the backlog (including dependency loops) and picks the next ready item. |
| `set_status.py` | Changes one item's status and notes without touching anything else. |
| `trace.py` | Finds requirements without tests or backlog items, and ids that point nowhere. |
| `agenda.py` | Collects the refinement agenda: questions waiting on you, the ready queue, drafts, stale items, unmerged branches, lessons, trace gaps. |

## Running it overnight

Start the dispatcher before bed and find the backlog built in the morning. The dispatcher only builds; it never plans or decides. How much is done by morning depends on the planning you do before you start it.

### 1. Before you start: plan the work
- **Get every item you want built to `ready`.** The dispatcher skips `draft` items and items whose `depends_on` aren't `done`.
- **Keep items small.** One fresh session must finish each one; an item that runs out of turns ends up `blocked`.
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
caffeinate -i nohup python3 tools/workflow/dispatch.py --max-items 30 --push > ~/src/<project>-night.log 2>&1 &
```

- **Write the log outside the clone.** A log file inside it is an untracked file, and the dispatcher refuses to start (exit code 2).
- `caffeinate -i` keeps macOS from sleeping. Keep the machine plugged in. On Linux, use `systemd-inhibit` or turn off suspend.
- `--push` pushes after each item, so you can follow progress on GitHub from your phone.
- `--max-items` caps how many items the run takes on, and with it how much usage it spends: each item is a full implementer session plus a reviewer session.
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

## Safety

The dispatcher runs Claude Code agents unattended: they edit files, run the commands your project allows, and commit.
- Run it in a separate clone that you don't edit while it runs, and that Claude Code trusts. It refuses to start on a working tree with uncommitted changes, or in a folder Claude Code hasn't trusted.
- By default agents may edit files (`--permission-mode acceptEdits`); commands need allow rules in the project's `.claude/settings.json`. Keep those rules to the commands the project needs.
- Use wider permissions (`--claude-args "--permission-mode bypassPermissions"`) only in an isolated container or VM.
- Each agent run uses your Claude plan's usage. Start with `--dry-run`, then one item, and read the results before running more.
- Review what gets merged. The guard and the reviewer agent reduce mistakes; they don't replace your judgment.

## Layout

```
.claude-plugin/marketplace.json                 # the catalog
plugins/<plugin>/.claude-plugin/plugin.json
plugins/<plugin>/skills/<skill>/SKILL.md
plugins/<plugin>/skills/<skill>/scripts/        # optional helper scripts
plugins/<plugin>/agents/<agent>.md              # subagent definitions
plugins/<plugin>/commands/<command>.md          # slash commands
tests/                                          # tests for the scripts
```

## Changing a plugin

1. Skill folder name = `name` in its frontmatter: lowercase, hyphens, gerund form preferred (`planning-coding-projects`). Agents are named for their role (`reviewer`).
2. Run the tests: `python3 -m unittest discover tests`.
3. Bump `version` in the plugin's `plugin.json` and add a CHANGELOG entry.
4. Run `claude plugin validate .`, then commit and push.

For a new plugin, also add its entry to `.claude-plugin/marketplace.json`.

## License

MIT. See [LICENSE](LICENSE).
