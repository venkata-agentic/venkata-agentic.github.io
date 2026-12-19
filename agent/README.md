# Drone Watch agent

A small Claude agent that runs every week. It searches the web for the drones people are talking about most, checks its own work, and publishes a table to [`/drone-watch/`](../drone-watch/).

**Scope:** only current-generation drones, first launched or unveiled on or after `DRONE_AGENT_SINCE` (default `2026-01-01`), that are likely to stay relevant for the next 5+ years. Legacy models are rejected in code, so a drone from 2022 that is back in the news never reaches the table.

```
GitHub Actions (Mon 13:17 UTC)
   │
   ├─ pytest agent/            ← guardrail tests must pass first
   │
   └─ python agent/drone_agent.py
         1. Research   Claude + web_search tool (server tool, max 8 searches)
                       → free-text notes + every URL the search returned
         2. Structure  Claude + publish_drone_table tool, forced with tool_choice
                       → JSON matching a schema
         3. Validate   plain Python: fields, categories, stage, dates, launched >= 2026, duplicates,
                       and "is this source URL one the search really returned?"
         4. Publish    merge with last week (keep first_seen) → drone-watch/drones.json
   │
   └─ git commit + push (only if the file changed) → GitHub Pages redeploys
```

## Set it up (one time)

1. Copy `agent/`, `drone-watch/` and `.github/workflows/drone-watch.yml` into the repo.
2. In the repo, go to **Settings → Secrets and variables → Actions → New repository secret** and add `ANTHROPIC_API_KEY`. Get the key from the Claude Console.
3. Under **Settings → Actions → General → Workflow permissions**, choose **Read and write**, so the job can commit.
4. Under **Actions → Drone Watch agent → Run workflow**, run it once by hand and watch the logs.
5. Add a link to `/drone-watch/` from your home page's Projects section.

Optional settings, as repo **variables** or `env:` values in the workflow:
`DRONE_AGENT_MODEL` (default `claude-sonnet-5-5`), `DRONE_AGENT_MAX_SEARCHES` (default `8`) and `DRONE_AGENT_SINCE` (default `2026-01-01`; roll it forward each year to keep the table current-generation).

## Run it locally

```bash
pip install -r agent/requirements.txt pytest
python -m pytest -q agent/                  # offline, no key needed
export ANTHROPIC_API_KEY=sk-ant-...
python agent/drone_agent.py --dry-run       # prints the JSON, writes nothing
python agent/drone_agent.py                 # writes drone-watch/drones.json
python -m http.server  # then open http://localhost:8000/drone-watch/
```

## What this project teaches (talking points)

| Concept | Where it is in the code |
|---|---|
| **Server tools vs. client tools.** Anthropic runs `web_search` for you. Your code runs `publish_drone_table`, which here just captures the arguments. | `research()` vs. `structure()` |
| **The agent loop.** A long search turn can stop with `pause_turn`. Send the assistant turn back unchanged to continue. | the `for _ in range(6)` loop |
| **Structured output.** `tool_choice` forces one tool call with a JSON schema, so the result is always parseable. | `PUBLISH_TOOL`, `tool_choice` |
| **Grounding.** Collect the URLs search really returned, then reject any row that cites anything else. This catches hallucinated sources. | `validate()` |
| **Rules in code, not just prompts.** The prompt asks for 2026 launches only, and `is_recent()` enforces it, because prompts are requests and code is a guarantee. | `is_recent()`, `validate()` |
| **Fail closed.** If too few rows survive, write nothing; last week's table stays live. | `main()` returns 1 |
| **Cost control.** Cap with `max_uses`, read `usage.server_tool_use.web_search_requests`, and show the fee on the page. | `MAX_SEARCHES`, `_add_usage()` |
| **Untrusted output.** The page renders every field as text and links only to `https` URLs. | `esc()` and `safeUrl()` in `index.html` |
| **Tests on the deterministic part.** The model's answer varies, but the guardrails don't, so test those. | `test_drone_agent.py` |
| **Observability.** Model, token counts, search count and timestamp are saved with the data and shown on the page. | `merge_and_build()` |

## Maintaining it (the part most demos skip)

- **Model upgrades:** change `DRONE_AGENT_MODEL`, run with `--dry-run`, compare the output with last week's, then merge.
- **Tool versions:** `web_search_20250305` is the basic version. Newer versions (`web_search_20260209`, `web_search_20260318`) add dynamic filtering. Test before switching.
- **Prompt drift:** if the table leans too far one way (for example, all defense), adjust `RESEARCH_SYSTEM` and keep a note of why in the commit message.
- **Failures:** a failed run shows red in the Actions tab, and GitHub emails the repo owner. Check the `!` validation lines in the log first.
- **Cost:** roughly 8 searches × $0.01 plus tokens per weekly run. Check the Claude Console usage page monthly.

Docs: [Web search tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool) · [Tool use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview)
