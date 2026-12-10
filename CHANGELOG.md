# Changelog

## dev-workflow 1.1.0 (2026-12-10)
- Traceability chain: user needs (UN-n) → requirements (REQ-nnn) with acceptance criteria → tests named with the REQ id.
- `tasks/backlog.json`: prioritized items with dependencies and verify steps; agents change only status and notes.
- `tasks/progress.md`: short handoff note (~80 lines, last ~5 sessions), older entries moved to an archive.
- Session routine: read progress, check git log, run tests, pick the next ready item.
- New scripts: `next_task.py`, `trace.py`.

## dev-workflow 1.0.0 (2026-12-10)
- First version of the managing-coding-projects skill.
