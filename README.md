# claude-skills

My personal Claude Code skills, packaged as a plugin marketplace.

## Install

In Claude Code:

```
/plugin marketplace add <your-github-username>/claude-skills
/plugin install dev-workflow@david-skills
```

Pull the latest changes later with:

```
/plugin marketplace update david-skills
```

## Plugins

| Plugin | Skills | What it does |
|---|---|---|
| `dev-workflow` | `managing-coding-projects` | Runs a coding project through its whole lifetime: GitHub repo setup, user needs → requirements with acceptance criteria → requirement-named tests, a prioritized `tasks/backlog.json` agents pick work from, and a short `tasks/progress.md` handoff file. Includes `next_task.py` (picks the next ready item) and `trace.py` (finds requirements without tests or backlog items). |

## Layout

```
.claude-plugin/marketplace.json      # the catalog
plugins/<plugin>/.claude-plugin/plugin.json
plugins/<plugin>/skills/<skill>/SKILL.md
plugins/<plugin>/skills/<skill>/scripts/   # optional helper scripts
```

## Adding a skill

1. Add `plugins/<plugin>/skills/<skill-name>/SKILL.md` (folder name = `name` in the frontmatter; lowercase, hyphens, gerund form preferred).
2. Bump `version` in that plugin's `plugin.json`.
3. Run `claude plugin validate .`, then commit and push.

For a new plugin, also add its entry to `.claude-plugin/marketplace.json`.
