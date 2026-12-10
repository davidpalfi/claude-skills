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

## Safety

The dispatcher runs Claude Code agents unattended: they edit files, run the commands your project allows, and commit.
- Run it in a separate clone that you don't edit while it runs. It refuses to start on a working tree with uncommitted changes.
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
