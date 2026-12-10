# Changelog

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
