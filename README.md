# CareForce

**Health workforce intelligence: where to hire, how many posts to fill, and whether it's ethical.**

Team 263 · 10Alytics Global Hackathon 2026 · Track 1 (Health)

> **Synthetic data.** Every figure comes from the 10Alytics synthetic dataset (fictional regions). Nothing here describes a real health system. Results are associations, not proven causes.

---

## The problem

Between 2018 and 2022, staff vacancies rose from 6.8% to 11.1% and burnout rose from 58.1 to 72.3 (index 0–100). Over the same years, the share of emergency patients seen within 4 hours fell from 81.1% before the pandemic to 70.3% after it. Planners have no simple way to see where the workforce is under most strain, how many posts it would take to close the gap, or whether filling them would drain poorer countries.

## What CareForce does

A static dashboard (no server, no network calls) backed by a reproducible Python engine:

| Module | Question it answers |
|---|---|
| **1. Strain radar** | Which countries and regions are under most workforce pressure? Percentile index of vacancies, burnout and staffing, 0–100 |
| **2. Predictive engine** | Can we forecast next year's ED performance and burnout? Validated on countries the model never saw, against two baselines |
| **3. Scenario simulator** | If a region cuts vacancies by X points, how many posts is that, and what moves with it? Includes country-bootstrap uncertainty bands |
| **4. Ethical-recruitment lens** | Is the country dependent on foreign-trained doctors, or exposed to having its own recruited away? Framed by the WHO Global Code of Practice |
| **Action brief** | A plain-language summary for the selected region, built only from exported numbers |

## Key results

| Finding | Value |
|---|---|
| Vacancy and burnout move together | r = 0.58 across all region-years, 0.73 within countries |
| Implied vacant doctor and nurse posts, 2024 | about 3.09 million |
| Most strained country, 2024 | United Kingdom (74.0), then Uganda (71.5) and India (71.4) |
| Burnout change per vacancy point (within countries, year effects removed) | 0.95 points (80% band 0.89 to 1.03) |
| ED change per vacancy point (same model) | 0.02 points, not distinguishable from zero |
| Doctors per 1,000 people | 3.78 in high-income countries vs 0.11 in low-income ones |

**Honest validation.** The best ED model (gradient boosting with last year's value) is 15% worse than the strongest baseline (last year's value plus the average yearly change) on held-out countries. The dashboard therefore runs in **descriptive mode**: it leads with strain and associations, not forecasts. Next-year burnout is the one target where a model wins, by 6.1% on held-out countries. Full tables are in [`data/processed/validation.csv`](data/processed/validation.csv) and the model card inside the dashboard.

Every number above, in the dashboard and in the docs is traceable to [`data/processed/headline_numbers.csv`](data/processed/headline_numbers.csv) or [`data/processed/model_outputs.json`](data/processed/model_outputs.json).

## Quick start

**View the dashboard:** open [`dashboard/index.html`](dashboard/index.html) in a browser. It works straight from the file system. Each sidebar tab is its own page (`index.html` overview, `countries.html`, `regions.html`, `simulator.html`, `recruitment.html`, `brief.html`, `model.html`, `limits.html`); the selected country, year, region and slider travel in the URL, e.g. `dashboard/regions.html?country=GBR&year=2022`.

**Editing pages:** change [`dashboard/src/dashboard.html`](dashboard/src/dashboard.html) (shared layout plus every section), then run `python dashboard/build_pages.py` to regenerate the pages.

**Rebuild everything from the raw data** (about 3 minutes, seed 2026):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run_all.py          # audit -> report charts -> panel -> strain -> recruitment -> simulator -> models -> export
python -m pytest model/ agent/   # engine tests + Ask CareForce tests (no API key needed)
```

**Self-test the dashboard:** serve the folder (`python -m http.server -d dashboard 8000`) and open `http://localhost:8000/selftest.html`. It checks the data and renders every country (45 checks).

`shap` is optional. Without it the engine uses permutation importance and labels it as an approximation.

## Ask CareForce (AI assistant on the homepage)

**Ask CareForce** is a chat panel opened from the "Ask CareForce" button in the bottom-right corner of every page (✕ or Esc closes it; drag it by its header). It is an AI agent that answers plain-English questions about the dashboard and the whole dataset. The language model never makes up a number: it chooses from 13 read-only lookups (strain, trends, rankings, the vacancy slider, recruitment flags, the model card, the 96 headline figures, any figure from the raw official and simulated tables, correlations, and checked arithmetic). A guard blocks any answer containing a number no lookup returned, or causal wording, and the model gets one retry before the answer is replaced by a table of the numbers found.

```bash
pip install -r agent/requirements.txt
# put GEMINI_API_KEY=... in .env at the repo root (gitignored; shell env vars are ignored)
python agent/server.py           # http://127.0.0.1:8000/  dashboard + live AI
```

Without the server or a key (opened from disk, or on GitHub Pages) the panel shows **12 precomputed answers** built from the same lookups and checks, and suggests the closest one for any typed question. `index.html?ask=<question>` asks a question on load. Details: [`agent/README.md`](agent/README.md).

## Repository layout

```
careforce/
├── index.html               redirects to the dashboard (for GitHub Pages)
├── run_all.py               one command rebuilds every output
├── requirements.txt
├── data/
│   ├── official/            10Alytics dataset + DATA_DICTIONARY.md (never edited)
│   ├── simulated/           team-made assumptions, every row tagged SIMULATED_SUPPLEMENTARY
│   └── processed/           generated: panel, strain, simulator, validation, recruitment flags,
│                            headline_numbers.csv, model_outputs.json
├── model/                   the engine
│   ├── load_data.py         loaders + guard that keeps official and simulated data apart
│   ├── features.py          region-year panel with next-year targets
│   ├── strain.py            Module 1: strain index, hotspots, PCA robustness check
│   ├── models.py            Module 2: baselines, FE regression, gradient boosting, LOCO + time split
│   ├── simulator.py         Module 3: within-country slopes, country bootstrap, posts to fill
│   ├── recruitment.py       Module 4: dependent / vulnerable flags and recommendations
│   ├── export.py            writes model_outputs.json and dashboard/model_outputs.js
│   └── test_*.py            tests
├── notebooks/
│   ├── 01_data_audit.py     integrity checks + headline numbers
│   └── 02_report_analysis.py  charts for the five analysis areas of the brief
├── agent/                   Ask CareForce: tools, guard, agent loop, local server, offline answers, tests
├── dashboard/               static site: one page per tab (built by build_pages.py from src/), dashboard.js/css, theme.css, model_outputs.js, ask.js/css, selftest.html
└── docs/
    ├── ONE_PAGE_BRIEF.md    problem, evidence, users, scope
    ├── CHALLENGE_BRIEF.docx official hackathon brief
    ├── figures/             report and deck charts (synthetic-data footer on each)
    └── process/             build log: Part 1 foundation, dashboard change log
```

## Method in brief

- **Panel.** One row per region and survey year (212 regions × 2018–2024). Targets are next year's ED 4-hour share, burnout and elective wait. 1,272 rows have targets.
- **Strain.** The mean of percentile ranks of vacancy rate, burnout and staff per 1,000 (reversed), over all 1,484 region-years. Equal weights. A PCA-weighted version ranks almost identically (Spearman 0.96).
- **Validation.** Leave-one-country-out (32 folds) and a time split. Every model is compared against last year's value and against last year's value plus the average yearly change. Regression slopes use country-clustered standard errors.
- **Simulator.** Slopes come from within-country regressions with year effects. Bands are the 10th to 90th percentile of 1,000 bootstrap draws that resample whole countries. Posts to fill hold total funded posts constant: `funded = filled / (1 − v)`, `posts = funded × (v − v_new)`.
- **Recruitment.** A country is *dependent* if its share of internationally trained doctors is in the top quartile, and *vulnerable* if it has fewer than 1 doctor per 1,000 people.

## Limitations

- The data is synthetic, so no real-world effect can be claimed.
- Results are associations, not causes.
- Staffing, beds and spending are country-level columns, so regions within a country differ only by vacancies and burnout.
- Elective waits are reported descriptively. No model beats the baseline for them.
- The dataset has no supply, waste, procurement or environmental data.
- Recruitment costs and source-country flows in `data/simulated/` are team assumptions. They are labelled as such wherever they appear.
