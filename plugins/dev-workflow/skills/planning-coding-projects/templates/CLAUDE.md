# <Project name>

<One sentence: what it is and who it's for.>

## Commands
- Install: <command>
- Run: <command>
- Test: <command>
- Lint/format: <command>

## How work happens here
This project is built with the dev-workflow plugin (marketplace `davidpalfi-skills`, from `davidpalfi/claude-skills`). The user decides what to build; agents build backlog items unattended.
- `docs/brief.md`: user needs (UN-n), scope, milestones. Only the user changes it.
- `docs/requirements.md`: requirements (REQ-nnn) with acceptance criteria. Only the user changes it.
- `docs/spec.md`: architecture and decisions; describes the code as it is.
- `tasks/backlog.json`: work items (T-nnn). Change an item's status with `python3 tools/workflow/set_status.py`.
- `/dev-workflow:help` lists the commands. `python3 tools/workflow/next_task.py` shows the next ready item.

Backlog items are built by the implementer agent and merged by the dispatcher (`/dev-workflow:dispatch`, or `python3 tools/workflow/dispatch.py`), so the gate and the review always run. **If you're asked to run backlog items and the plugin isn't loaded, stop:** don't build, merge or push an item another way. Tell the user to add it (`/plugin marketplace add davidpalfi/claude-skills`, `/plugin install dev-workflow@davidpalfi-skills`, restart).

## Definition of Done
- `python3 tools/workflow/gate.py <id>` passes.
- Each acceptance criterion the item covers has a test with its REQ id in the name that fails if the behaviour is wrong.
- `docs/spec.md` and `README.md` match the code.
- The reviewer approved, or the gate did for a small item marked `"review": "auto"`.

## Conventions
<Only what can't be found by reading the code. Corrections from the user go here.>
- Never commit secrets.
