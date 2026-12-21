---
name: dispatching-the-backlog
description: Makes this session the dispatcher of a spec-driven project - runs ready backlog items through the implementer and reviewer agents as subagents, each with a fresh context, while tools/workflow/dispatch.py decides every outcome (gate, whether a review is needed, verdict, send-backs, merge, push). Use when asked to run, dispatch or work through the backlog in this session, for example in a cloud session, instead of running dispatch.py from a terminal.
---

# Dispatching the backlog

You are the dispatcher. You run backlog items through the `implementer` and `reviewer` agents, one item at a time, and nothing else. `tools/workflow/dispatch.py session` decides everything: which item is next, the branch, the gate, whether the item needs a review, what the reviewer's verdict means, how often an item goes back, and whether it is merged or left for the user. Your job is to run the agent it names with the prompt it gives, report back, and follow its next instruction exactly.

This replaces the `dispatch.py` run in a terminal: same steps, same rules, same results. The difference is that each agent runs as your subagent, with a fresh context, instead of as a separate `claude -p` process.

## Before you start
1. Check you are in the project root of a spec-driven project: `tools/workflow/dispatch.py` and `tasks/backlog.json` exist. If `dispatch.py` has no `session` step (`python3 tools/workflow/dispatch.py session --help` fails), tell the user to copy the planning skill's tools again, and stop.
2. Install the project's dependencies if `CLAUDE.md` says how and they are missing, so the checks can run.
3. Check that the implementer and reviewer agents are available to you as subagent types (normally `dev-workflow:implementer` and `dev-workflow:reviewer`). If they are not, stop and tell the user: the dev-workflow plugin isn't loaded here.

## The loop
Start the run with the options the user gave (`--max-items`, `--push`, `--item`, `--max-rounds`, `--timeout`). For an unattended run, use `--push` unless the user said otherwise, so they can follow it on GitHub:

```bash
python3 tools/workflow/dispatch.py session start --max-items 5 --push
```

`implemented` and `reviewed` can take as long as the project's tests, which run inside them: give those Bash calls the longest timeout, or run them in the background and wait for them to end.

Every step prints an instruction with an `ACTION` line. Do exactly what it says:

- **`ACTION: run-agent`**: start a subagent of the type on the `AGENT` line, with the text after `PROMPT:` as its prompt, unchanged. Run it in the foreground and wait for it. When it ends, do what the `THEN` line says:
  - after the implementer: `python3 tools/workflow/dispatch.py session implemented`
  - after the reviewer: write the reviewer's final answer, unchanged and complete, to the file the `THEN` line names, and run `python3 tools/workflow/dispatch.py session reviewed <that file>`. If you can't write that file, pass the answer on stdin instead: `session reviewed -`.
- **`ACTION: next`**: run `python3 tools/workflow/dispatch.py session next`.
- **`ACTION: done`**: the run is over. Report to the user (see below) and stop.

If a step prints `error:`, don't work around it. Run `python3 tools/workflow/dispatch.py session status`, tell the user what happened, and stop.

## Rules
- **Never change the project yourself.** No edits, no commits, no `git checkout`, merge, reset or push, no `set_status.py`. The agents and the script do all of that. If you change files, the next step refuses to run.
- **Never judge the work.** Don't summarise, shorten or "fix" an agent's answer, and don't decide a verdict yourself. Pass the reviewer's answer on exactly as it was, even if you disagree with it.
- **Never skip a step or reorder them.** The script checks the order and refuses a step that doesn't fit.
- **Don't answer the agents' questions.** Nobody answers them during a run: an agent that needs a decision sets its item to `needs_input`, and the script moves on.
- **Keep your own context small.** Don't read the code, the diffs or the agents' logs. You only need each step's output.
- If the session must end before the run does, say so. The run can be continued later with `session status` and the step it waits for, or started again with `session start --restart`.

## The report
At the end, tell the user in a few lines:
- which items were done and merged, and which were left for them, with the status (`needs_input`, `blocked`) and the one-line reason from the item's notes;
- any commands the agents were denied (the steps print them);
- what to do next: `python3 tools/workflow/agenda.py` and a refinement session (`/dev-workflow:refine`).
