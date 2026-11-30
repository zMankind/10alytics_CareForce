# Ask CareForce

The AI assistant on the CareForce dashboard homepage: a floating iPhone-style chat docked top right (drag it; "‹ Dashboard" hides it; the sidebar link or gold button reopens it). A language model (Gemini by default when `GEMINI_API_KEY` is set, or Claude `claude-opus-5-5` with `ANTHROPIC_API_KEY`) picks lookups, runs them against the CareForce data, and writes a short plain-English answer. Every number comes from a lookup. A guard blocks any answer with a number no lookup returned, or with causal wording. Without the server or a key, the panel answers 12 preset questions offline.

## Run it

```bash
pip install -r agent/requirements.txt     # the main pipeline doesn't need this
export GEMINI_API_KEY=...                 # or ANTHROPIC_API_KEY=... Never commit it or put it under dashboard/
python run_all.py                         # optional: rebuilds outputs and dashboard/ask_offline.js
python agent/server.py                    # http://127.0.0.1:8000/  (bound to this machine only)
```

- Dashboard with live AI: `http://127.0.0.1:8000/` (the panel badge reads **Live AI**).
- Terminal: `python agent/agent.py "Which UK regions are hotspots, and how many posts would GBR-R05 need for a 3-point cut?"`
- Offline: open `dashboard/index.html` from disk or any static host; the badge reads **Preset answers**.
- Demo link: `index.html?ask=How+did+ICU+occupancy+change+during+the+pandemic%3F` asks on load.

| Variable | Effect |
| --- | --- |
| `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) | Enables Gemini. Models tried in order: `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.8-flash`; an overloaded or unavailable one falls through to the next. `CF_GEMINI_MODEL` (comma-separated) overrides. |
| `ANTHROPIC_API_KEY` | Enables Claude (`claude-opus-5-5`, effort `CF_ASK_EFFORT`, default `medium`). |
| `CF_PROVIDER` | `gemini` or `claude`. Unset: Gemini if its key is set, else Claude. |
| `CF_PORT` | Server port, default 8000. |

## What it can answer

| Tool | Covers |
| --- | --- |
| `find_place` | Countries and regions by name, ISO3, code, alias or typo |
| `get_country`, `get_region` | Every dashboard figure for a place and year, ranks, peer medians, hotspot/rising flags |
| `get_trend` | 2018–2024 series for a country, region or all countries, with peak, low and change |
| `rank` | Most/least strained, highest vacancy, lowest ED…, regions in a country, hotspots, rising |
| `simulate_vacancy_cut` | The vacancy slider: posts to fill, burnout and ED change with 80% ranges, top regions |
| `recruitment_check` | Dependent/vulnerable flags and recommendations; simulated source flows on request |
| `explain_prediction` | What moves a region's 2025 ED prediction (labelled illustrative) |
| `model_facts` | Accuracy vs baselines, limits, associations, strain/posts/recruitment methods, assumptions |
| `lookup_headline` | The 96 report figures (pandemic phases, UK vs EU, ICU, elective recovery, disease…) |
| `query_data` | Any mean/median/min/max/sum/count of any column of the raw official or simulated tables, grouped by country, region, year, quarter, pandemic phase, income group, WHO region, healthcare model, EU/OECD or area type, with filters |
| `correlate` | Pearson r between any two measures across region-years, within countries, or with a 1-year lag |
| `calculate` | Differences, ratios and % changes, but only on numbers earlier lookups returned |

Out of scope by design: real-world facts, forecasts other than the labelled 2025 ED prediction, medical advice.

## How it works

```
 browser (dashboard/ask.js, floating window on index.html)
   │  GET /api/health  → Live AI or Preset answers
   │  POST /api/ask {question, history (last 6 turns), context (country, region, year, slider)}
   ▼
 agent/server.py   127.0.0.1 only, Host check, 30 requests/min, 500-character questions, key stays here
   ▼
 agent/agent.py    tool loop (Claude tool runner or Gemini function calling), max 8 tool turns
   ├─► agent/tools.py   13 read-only lookups over model_outputs.json + data/official + data/simulated
   └─► agent/guard.py   number guard + wording guard → retry once → else blocked + numbers table
 offline: agent/build_offline.py runs the same tools with fixed arguments → dashboard/ask_offline.js
```

## Checks

```bash
python -m pytest agent/ model/            # no API key needed
python agent/eval_golden.py --runs 1      # live; 14 golden + 3 should-refuse questions; costs money
```

## Hosting note

The static site (GitHub Pages, opened from disk) can only show the preset answers, because the API key must never reach the browser. For live answers on a public link, run `agent/server.py` on a host you control with the key in its environment, add a spending cap with the provider, and change the bind address and Host check in `server.py` deliberately.
