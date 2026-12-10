# <Project name>

<One sentence: what it is and who it's for.>

## Commands
- Install: <command>
- Run: <command>
- Test: <command>
- Lint/format: <command>

## Workflow commands
This project uses the dev-workflow plugin (marketplace `davidpalfi-skills`, from `davidpalfi/claude-skills`).
- Help: `/dev-workflow:help`
- Run backlog items in this session: `/dev-workflow:dispatch --max-items 5 --push`
- Run them from a terminal: `python3 tools/workflow/dispatch.py --max-items 5 --push`
- Refinement: `/dev-workflow:refine`, or `python3 tools/workflow/agenda.py` for the agenda
- Next ready item: `python3 tools/workflow/next_task.py`

**If the plugin isn't loaded, stop.** When you're asked to run, dispatch, implement or review backlog items and the dev-workflow skills, agents or `/dev-workflow:` commands aren't available in this session, don't do the work another way: no building items yourself, no running the steps by hand, no pushing. Tell the user the plugin is missing and how to add it (`/plugin marketplace add davidpalfi/claude-skills`, then `/plugin install dev-workflow@davidpalfi-skills`, then restart), and wait. Items are built only by the implementer agent and merged only by the dispatcher, so the guard, the checks and the review always run.

## How work happens here
This project is spec-driven: see the working-from-specs skill (dev-workflow plugin).
- docs/brief.md: user needs (UN-n), scope, milestones. Only the user changes it.
- docs/requirements.md: requirements (REQ-nnn) with acceptance criteria. Only the user changes it.
- docs/spec.md: architecture and decisions; keep it in step with the code.
- tasks/backlog.json: work items and the "checks" commands. Agents change only their item's status and notes, with tools/workflow/set_status.py.
- tasks/progress.md: handoff note; read it at the start, update it at the end, keep it under ~80 lines.
- tasks/lessons.md: past corrections; read before starting work.

## Session routine
1. Read tasks/progress.md and tasks/lessons.md. Run `git log --oneline -20` and the tests.
2. Take the item you were given, or the one `python3 tools/workflow/next_task.py` prints.
3. Write tests named with the REQ id first, then the code.
4. Meet the Definition of Done before setting the item to in_review.

## Definition of Done (every item)
- Every verify step of the item passed in this session.
- Every command in "checks" in tasks/backlog.json passes.
- Each acceptance criterion the item covers has a test named with its REQ id that fails if the behaviour is wrong.
- No test was deleted, skipped or weakened, unless the reason is in the item's notes for the reviewer.
- docs/spec.md and README.md match the code; corrections from the user are in tasks/lessons.md.
- The reviewer approved. Implementers stop at in_review.

## Rules
- Never commit secrets.
- Never build, merge or push a backlog item's work outside the dispatcher (see Workflow commands).
- Never change the brief, the requirements, tools/workflow/, .claude/, or the content of backlog items. Propose changes in notes or as new draft items.
- If a decision is the user's to make, don't guess: write the question in the item's notes and set it to needs_input.
<Project-specific conventions.>
