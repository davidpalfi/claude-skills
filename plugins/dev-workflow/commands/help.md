---
description: How to use the dev-workflow plugin - commands, scripts and the usual flow
---

Show the user this guide, formatted as it is. If they asked something specific after the command ("$ARGUMENTS"), answer that first, briefly, from this guide and the project's `CLAUDE.md`, then show only the part of the guide that's relevant.

## dev-workflow: quick reference

**Commands (in a Claude Code session)**
- `/dev-workflow:help [question]`: this guide.
- `/dev-workflow:dispatch [options]`: make this session the dispatcher. It runs ready items through the implementer and reviewer agents, each with a fresh context. Options: `--max-items N` (default 1), `--push`, `--item T-007`, `--max-rounds 1`, `--timeout 180`. Example: `/dev-workflow:dispatch --max-items 5 --push`.
- `/dev-workflow:refine`: a refinement session: questions waiting on you, drafts, gaps, priorities.
- To plan a new project, or change requirements: just ask ("plan a new project", "add a requirement"); the planning-coding-projects skill takes over.

**Scripts (in a terminal, from the project root)**
- `python3 tools/workflow/dispatch.py --dry-run`: what would run next; checks that `claude` is found and the folder is trusted.
- `python3 tools/workflow/dispatch.py --max-items 5 --push`: run items unattended; add `--parallel 3` to work on three at once. Use a separate clone that Claude Code trusts.
- `python3 tools/workflow/dispatch.py session status`: where a session-mode run stopped.
- `python3 tools/workflow/gate.py T-007`: whether an item's branch passes the gate (run it on that branch).
- `python3 tools/workflow/next_task.py`: the next ready item (`--list` for all, `--check` to validate).
- `python3 tools/workflow/agenda.py`: what's waiting on you.
- `python3 tools/workflow/trace.py`: requirements without tests or backlog items.
- `python3 tools/workflow/set_status.py T-007 ready --note "..."`: change an item's status.

**The usual flow**
1. Plan: needs, requirements, backlog items set to `ready`.
2. Run: `/dev-workflow:dispatch` in a session (cloud or local), or `dispatch.py` in a terminal.
3. Refine: `/dev-workflow:refine`, answer what's waiting, set more items to `ready`.

More: the plugin's manual, https://github.com/davidpalfi/claude-skills/blob/main/plugins/dev-workflow/README.md ("Running it overnight", "Running it in a session", "Safety").
