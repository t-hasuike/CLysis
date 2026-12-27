#!/usr/bin/env bash
# Prints the note that tells a session, or a subagent, where the CLysis files are
# when CLysis is loaded as a plugin. Called by the hooks in .claude-plugin/plugin.json.
# $1: hook event name (SessionStart or SubagentStart)
set -u
root="${CLAUDE_PLUGIN_ROOT:-}"
[ -n "$root" ] || exit 0
event="${1:-SessionStart}"
note="CLysis plugin root: ${root}
The CLysis skills and agents were written to be used from inside a clone of CLysis.
When a CLysis skill or agent definition names one of the paths below, read it under the plugin root, not under the current project:
- flows/ (flow definitions and flows/bin/check_flows.py)
- .claude/skills/ and .claude/agents/ (other skills, _shared, reference material)
- IMPACT_AXES.md, DOC_UPDATE_MAP.md
- CLAUDE.md (the rules the skills cite as 'CLAUDE.md §N' are in ${root}/CLAUDE.md)
- README.md (cited as 'README' for the environment variables) and knowledge/README.md (CLysis's operating rules; always CLysis's copy)
- the samples to copy from: review_targets.example.yml, .claude/settings.local.json.example
Paths that hold the user's own material stay in the current project: knowledge/ (everything except knowledge/README.md), reports/, workspace/, .claude/agent-memory/, CONVENTIONS.md, DOMAIN.md, review_targets.yml, collection.json, collection-runs/, .claude/settings.local.json.
Where a skill, a flow definition or CLAUDE.md names the agents code-reviewer, doc-reviewer or investigator, start them as clysis:code-reviewer, clysis:doc-reviewer and clysis:investigator.
Do not change the working directory to the plugin root. Pass the files under it by absolute path, quoted (for example: python3 \"${root}/flows/bin/check_flows.py\" \"${root}/flows/<name>.yaml\")."
jq -n --arg e "$event" --arg c "$note" '{hookSpecificOutput:{hookEventName:$e,additionalContext:$c}}'
