# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Personal site and public build log for Venkata Pedereddla, hosted on GitHub Pages as a user site (`venkata-agentic.github.io`). The whole site is `index.html`: inline CSS, no JavaScript, no dependencies except Google Fonts (Archivo, JetBrains Mono).

There is no build, lint or test step. Open `index.html` in a browser to preview. `main` is the only branch, so treat a push to it as a live deploy.

## Structure and conventions

- **Sections** follow one pattern: `<section aria-labelledby="h-x"><div class="sec"><h2 id="h-x">…</h2><div class="body">…</div></div></section>`. `.sec` puts the heading in a left column and collapses to one column at 860px. The 112px label columns (milestones, log, career) collapse at 520px.
- **Projects** are each an `<article class="project">` inside the Projects section, with an `h3` name and `h4` subheadings. Keep `id="jobpilot"`, because the hero links to it.
- **Colors** are custom properties in `:root`; the highlight colors inside the trace block are the exception and are hardcoded. Archivo is a variable font, and headings are condensed through `font-variation-settings: "wdth"`.
- **The trace** (`figure.trace`) is the page's one deliberately bold element.
  - Each line is a `<span class="line">` inside a `<pre>`, so whitespace is significant. Each newline sits inside its span, before `</span>`.
  - The reveal animation has one hardcoded `:nth-child` delay per line, for 8 lines. A new line needs its own delay, or it appears first, out of order.
  - The animation, including the initial `opacity: 0`, must stay inside the `prefers-reduced-motion: no-preference` query so the text is visible without it.
- **Milestones** (`ol.milestones`) are in build order, with status classes `s-done`, `s-doing` and `s-next`.
- **The build log** (`dl.log`) shows only the latest entry. Replace it rather than adding to it.
- **Notes** (`article.note` in the Notes section) are dated write-ups, newest first, each with a `<time>` and an `h3`. Unlike the build log, notes accumulate; don't replace them.
- **Observability deck** (`.deck` in the Observability section) is an 8-slide carousel with no JavaScript: hidden radios `d1`–`d8` drive `.track` through one `:checked` translate rule per slide, and each slide's arrows are `<label for>` the neighbouring radio. A new slide needs its own radio, translate rule, dot, and `N / total` counters updated on every slide. Slide 2 holds `ol.radar` (four phases, each with a concept, a metric and a control). It summarizes public Langfuse updates in my own words: no logos, screenshots, downloads, copied text or client details, Langfuse's figures marked "as Langfuse reports", and keep the short disclaimer under it.

## Content that must stay in sync

JobPilot's code is a separate local project that isn't on GitHub, so don't link to a repo for it. Its run figures come from its `logs/` and `jobs/reports/` folders. Don't publish the companies or roles named there. Details of a run appear in several places, so update them together:

- The trace's date and counts, the matching build log entry, and the footer's "JobPilot's latest run" panel.
  - Token counts come from that run's session transcript in `~/.claude/projects/C--Users-venka-job-pilot/`. Count each assistant message ID once, because its usage is repeated on several lines.
  - "MCP servers" shows only how many the run used. Don't name them on the page.
  - "Paid API use" is "None" only if that run called no paid API. Check it for each run: the daily run uses the Claude Pro plan, but `job_pilot/parse_jobs.py` bills the Anthropic API key in JobPilot's `.env`. If a run used a paid API, name it and give the cost instead of the "None" text.
- Milestone statuses, when the log reports progress on them.
- The claim that JobPilot never submits applications, which appears in the boundary statement, the trace's `gate` line, the constraints list and the log.

Run figures, dates and credentials are factual claims about a real person and real runs. Take them from the user or the JobPilot logs and reports; never invent them.
