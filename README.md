# claude-skills

My Claude Code plugins, packaged as a plugin marketplace (`davidpalfi-skills`). Each plugin installs on its own.

## Install

In Claude Code, add the marketplace once:

```
/plugin marketplace add davidpalfi/claude-skills
```

Then install the plugins you want, for example:

```
/plugin install dev-workflow@davidpalfi-skills
```

Pull the latest versions later with:

```
/plugin marketplace update davidpalfi-skills
```

## Plugins

| Plugin | What it does | Docs |
|---|---|---|
| `dev-workflow` | A spec-driven way to run coding projects: you work out the needs, requirements and backlog with Claude, and implementer and reviewer agents build the backlog items unattended, overnight from a terminal or in a cloud session you follow from your phone. | [plugins/dev-workflow/README.md](plugins/dev-workflow/README.md) |

## Layout

```
.claude-plugin/marketplace.json                 # the catalog
plugins/<plugin>/.claude-plugin/plugin.json
plugins/<plugin>/skills/<skill>/SKILL.md
plugins/<plugin>/skills/<skill>/scripts/        # optional helper scripts
plugins/<plugin>/agents/<agent>.md              # subagent definitions
plugins/<plugin>/commands/<command>.md          # slash commands
plugins/<plugin>/README.md                      # the plugin's manual
tests/                                          # tests for the scripts
```

## Changing a plugin

1. Skill folder name = `name` in its frontmatter: lowercase, hyphens, gerund form preferred (`planning-coding-projects`). Agents are named for their role (`reviewer`).
2. Run the tests: `python3 -m unittest discover tests`.
3. Bump `version` in the plugin's `plugin.json` and add a CHANGELOG entry.
4. Run `claude plugin validate .`, then commit and push.

For a new plugin, also add its entry to `.claude-plugin/marketplace.json`, give it a `README.md` in its folder, and add a row to the table above.

## License

MIT. See [LICENSE](LICENSE).
