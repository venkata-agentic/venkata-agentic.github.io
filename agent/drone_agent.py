"""
Drone Watch agent
=================

A small, production-style Claude agent that:

  1. RESEARCHES  - asks Claude (with the server-side web_search tool) which drones
                   are most talked about right now, and collects every URL it read.
  2. STRUCTURES  - makes a second call that forces Claude to fill a strict JSON
                   schema through a client tool (`publish_drone_table`).
  3. VALIDATES   - checks every row in plain Python: required fields, allowed
                   categories, date format, and that each source URL was actually
                   returned by a search in step 1 (no invented links).
  4. PUBLISHES   - merges with last week's data (keeps `first_seen`), and writes
                   drone-watch/drones.json, which the web page renders as a table.

If validation fails, the script exits non-zero and writes nothing, so the
GitHub Action never commits bad data and the site keeps last week's table.

Run locally:
    export ANTHROPIC_API_KEY=sk-ant-...
    pip install -r agent/requirements.txt
    python agent/drone_agent.py            # writes drone-watch/drones.json
    python agent/drone_agent.py --dry-run  # prints the result, writes nothing
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_FILE = ROOT / "drone-watch" / "drones.json"

MODEL = os.environ.get("DRONE_AGENT_MODEL", "claude-sonnet-5-5")
MAX_SEARCHES = int(os.environ.get("DRONE_AGENT_MAX_SEARCHES", "8"))  # cost cap: $10 per 1,000 searches
MIN_ROWS, MAX_ROWS = 5, 12
CATEGORIES = ["Consumer", "Enterprise", "Public safety", "Delivery", "Defense", "Other"]
DATE_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")  # YYYY, YYYY-MM or YYYY-MM-DD
# Only current-generation drones: first launched/unveiled on or after this date.
SINCE = os.environ.get("DRONE_AGENT_SINCE", "2026-01-01")
STAGES = ["Prototype / testing", "Pre-order / early access", "Shipping", "In service"]

RESEARCH_SYSTEM = """You are a drone-industry analyst who writes a weekly "Drone Watch" briefing.
Today is {today}. Use web search to find the drones (aircraft, not companies or policies)
that are being talked about the most right now.

Scope (strict):
- ONLY drones first launched, unveiled or announced on or after {since}. Ignore legacy
  models, refreshes of older airframes, and drones that are merely in the news again.
- ONLY current-generation platforms likely to stay relevant for the next 5+ years:
  shipping, in early access, or a real prototype with a stated production or service path.
  Skip discontinued, end-of-life, or one-off concept art.

Rules:
- Search several angles: consumer/camera drones, enterprise and public-safety drones,
  delivery drones, and defense/uncrewed combat aircraft. Aim for a balanced mix.
- Prefer primary or reputable trade sources (manufacturer releases, DroneLife, DroneXL,
  DroneDJ, The War Zone, Defense News, major tech reviewers).
- For each drone, note: name, maker, category, the date it was FIRST launched or unveiled,
  its stage (prototype, early access, shipping or in service),
  2-3 headline specs, one sentence on why people are talking about it, and the URL of
  the best source you actually read.
- Only state facts you found in search results. If a spec or date is unclear, say so.
- Write your notes in your own words; do not copy article text."""

STRUCTURE_SYSTEM = """Convert the research notes into the Drone Watch table by calling
publish_drone_table exactly once. Use only facts and URLs present in the notes.
Pick the {min_rows}-{max_rows} most talked-about drones, and leave out any drone first launched
before {since}. Keep wording short and original."""

PUBLISH_TOOL = {
    "name": "publish_drone_table",
    "description": "Publish the weekly table of the most talked-about drones.",
    "input_schema": {
        "type": "object",
        "properties": {
            "summary": {"type": "string", "description": "Two-sentence overview of this week's drone news."},
            "drones": {
                "type": "array",
                "minItems": MIN_ROWS,
                "maxItems": MAX_ROWS,
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "maker": {"type": "string"},
                        "category": {"type": "string", "enum": CATEGORIES},
                        "announced": {"type": "string", "description": f"Date first launched/unveiled, on or after {SINCE}. YYYY-MM-DD, YYYY-MM or YYYY"},
                        "stage": {"type": "string", "enum": STAGES},
                        "key_specs": {"type": "string", "description": "Under 120 characters."},
                        "why_trending": {"type": "string", "description": "One sentence, under 200 characters."},
                        "source_url": {"type": "string"},
                        "source_name": {"type": "string", "description": "Publication name, e.g. DroneLife"},
                    },
                    "required": ["name", "maker", "category", "announced", "stage", "key_specs",
                                 "why_trending", "source_url", "source_name"],
                },
            },
        },
        "required": ["summary", "drones"],
    },
}


# ---------------------------------------------------------------- step 1: research
def research(client) -> tuple[str, set[str], dict]:
    """Run the web-search turn. Returns (notes, urls_seen, usage)."""
    today = dt.date.today().isoformat()
    messages = [{"role": "user", "content": "Find this week's most talked-about drones."}]
    tools = [{"type": "web_search_20250305", "name": "web_search", "max_uses": MAX_SEARCHES}]
    notes, urls, usage = [], set(), {"input_tokens": 0, "output_tokens": 0, "web_searches": 0}

    for _ in range(6):  # a long search turn can pause; we resume it a few times at most
        resp = client.messages.create(
            model=MODEL, max_tokens=6000, system=RESEARCH_SYSTEM.format(today=today, since=SINCE),
            messages=messages, tools=tools,
        )
        _add_usage(usage, resp)
        for block in resp.content:
            if block.type == "text":
                notes.append(block.text)
                for c in getattr(block, "citations", None) or []:
                    if getattr(c, "url", None):
                        urls.add(normalize_url(c.url))
            elif block.type == "web_search_tool_result":
                content = block.content
                if isinstance(content, list):
                    for r in content:
                        if getattr(r, "url", None):
                            urls.add(normalize_url(r.url))
                else:  # an error object, e.g. max_uses_exceeded
                    print(f"  search error: {getattr(content, 'error_code', content)}", file=sys.stderr)
        if resp.stop_reason == "pause_turn":
            # Send the paused turn back unchanged so Claude can keep going.
            messages.append({"role": "assistant", "content": resp.content})
            continue
        break

    return "\n".join(notes).strip(), urls, usage


# -------------------------------------------------------------- step 2: structure
def structure(client, notes: str, urls: set[str], usage: dict) -> dict:
    """Force a schema-shaped answer through a client tool call."""
    resp = client.messages.create(
        model=MODEL, max_tokens=4000,
        system=STRUCTURE_SYSTEM.format(min_rows=MIN_ROWS, max_rows=MAX_ROWS, since=SINCE),
        tools=[PUBLISH_TOOL],
        tool_choice={"type": "tool", "name": "publish_drone_table"},
        messages=[{"role": "user", "content":
                   f"<research_notes>\n{notes}\n</research_notes>\n\n"
                   f"<allowed_source_urls>\n" + "\n".join(sorted(urls)) + "\n</allowed_source_urls>"}],
    )
    _add_usage(usage, resp)
    for block in resp.content:
        if block.type == "tool_use" and block.name == "publish_drone_table":
            return block.input
    raise RuntimeError("Claude did not call publish_drone_table")


# --------------------------------------------------------------- step 3: validate
def normalize_url(u: str) -> str:
    return u.strip().split("#")[0].rstrip("/").lower()


def is_recent(announced: str, since: str = None) -> bool:
    """True if the launch date is on/after SINCE. A bare year or month counts as its last day."""
    since = since or SINCE
    padded = announced + {4: "-12-31", 7: "-31"}.get(len(announced), "")
    return padded >= since


def validate(table: dict, urls_seen: set[str]) -> tuple[list[dict], list[str]]:
    """Return (clean_rows, problems). Rows with problems are dropped, not repaired."""
    rows, problems, names = [], [], set()
    for i, d in enumerate(table.get("drones", [])):
        tag = f"row {i + 1} ({d.get('name', '?')})"
        missing = [k for k in PUBLISH_TOOL["input_schema"]["properties"]["drones"]["items"]["required"]
                   if not str(d.get(k, "")).strip()]
        if missing:
            problems.append(f"{tag}: missing {', '.join(missing)}"); continue
        if d["category"] not in CATEGORIES:
            problems.append(f"{tag}: bad category {d['category']!r}"); continue
        if not DATE_RE.match(d["announced"]):
            problems.append(f"{tag}: bad date {d['announced']!r}"); continue
        if not is_recent(d["announced"]):
            problems.append(f"{tag}: launched {d['announced']}, before {SINCE} (legacy, excluded)"); continue
        if d["stage"] not in STAGES:
            problems.append(f"{tag}: bad stage {d['stage']!r}"); continue
        if not d["source_url"].startswith("https://"):
            problems.append(f"{tag}: source is not https"); continue
        if urls_seen and normalize_url(d["source_url"]) not in urls_seen:
            problems.append(f"{tag}: source URL was never returned by a search (possible hallucination)"); continue
        key = d["name"].strip().lower()
        if key in names:
            problems.append(f"{tag}: duplicate"); continue
        names.add(key)
        d["key_specs"] = d["key_specs"][:160]
        d["why_trending"] = d["why_trending"][:240]
        rows.append(d)
    if len(rows) < MIN_ROWS:
        problems.append(f"only {len(rows)} valid rows (need {MIN_ROWS})")
    return rows, problems


# ---------------------------------------------------------------- step 4: publish
def merge_and_build(rows: list[dict], summary: str, usage: dict, previous: dict | None) -> dict:
    today = dt.date.today().isoformat()
    first_seen = {r["name"].lower(): r.get("first_seen", today) for r in (previous or {}).get("drones", [])}
    for r in rows:
        r["first_seen"] = first_seen.get(r["name"].lower(), today)
        r["is_new"] = r["first_seen"] == today
    rows.sort(key=lambda r: r["announced"], reverse=True)
    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model": MODEL,
        "launched_since": SINCE,
        "summary": summary,
        "run": {**usage, "search_fee_usd": round(usage["web_searches"] * 0.01, 2)},
        "drones": rows,
    }


def _add_usage(usage: dict, resp) -> None:
    u = resp.usage
    usage["input_tokens"] += getattr(u, "input_tokens", 0) or 0
    usage["output_tokens"] += getattr(u, "output_tokens", 0) or 0
    stu = getattr(u, "server_tool_use", None)
    usage["web_searches"] += (getattr(stu, "web_search_requests", 0) or 0) if stu else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--dry-run", action="store_true", help="print the result instead of writing it")
    args = ap.parse_args()

    import anthropic  # imported here so the tests can run without the SDK installed
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY

    print(f"[1/4] researching with {MODEL} (max {MAX_SEARCHES} searches)...")
    notes, urls, usage = research(client)
    print(f"      {len(urls)} source URLs, {usage['web_searches']} searches")

    print("[2/4] structuring...")
    table = structure(client, notes, urls, usage)

    print("[3/4] validating...")
    rows, problems = validate(table, urls)
    for p in problems:
        print(f"      ! {p}")
    if len(rows) < MIN_ROWS:
        print("Validation failed; nothing written. Last week's table stays live.", file=sys.stderr)
        return 1

    previous = json.loads(OUT_FILE.read_text()) if OUT_FILE.exists() else None
    data = merge_and_build(rows, table.get("summary", ""), usage, previous)

    if args.dry_run:
        print(json.dumps(data, indent=2))
        return 0
    print(f"[4/4] writing {OUT_FILE.relative_to(ROOT)} ({len(rows)} drones)")
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
