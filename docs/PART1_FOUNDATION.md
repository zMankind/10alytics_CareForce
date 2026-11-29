# CareForce Twin: Part 1 Foundation

Status as of Sat 28 Nov 2026. Each item is marked **Done**, **Verified** (checked against the files), or **Needs a person** (it can't be settled from the files in this folder).

Sources used: `data/official/CHALLENGE_BRIEF.docx`, `data/official/DATA_DICTIONARY.md`, `data/simulated/SUPPLEMENT_DATA_DICTIONARY.md`, the official CSVs, and the two plan documents. Every number below comes from `notebooks/01_data_audit.py`. The full output is in `docs/data_audit_output.txt`.

---

## 0. Read this first: the brief and our plan don't fully match

The official brief (`CHALLENGE_BRIEF.docx`) sets a different task from the one our plan assumes.

| | Official brief | Our plan |
|---|---|---|
| Title | "Healthcare Capacity, Supplies and Waste (Track 1: Health)" | CareForce Twin, a workforce decision tool |
| Our role | "Healthcare operations analyst advising a regional health authority" | Builders of an AI decision-support tool |
| Deliverable | "A professional analytical report" with an executive summary (3 to 5 findings, each with a number, plus a headline recommendation), detailed analysis with visualisations, method notes, and actionable insights | Dashboard, live demo, 5-minute pitch, video |
| Coverage | Five analysis areas: (1) the pandemic shock in acute care, (2) the elective backlog, (3) health spending UK vs EU, (4) the workforce under strain, (5) long-running disease trends | Mostly area 4, plus ED (area 1) and elective waits (area 2) |
| Labelling | Every visualisation carries "the synthetic data footer" | Not mentioned |

Three more points from the brief:

- The brief asks for visualisations covering "capacity, supply availability, wastage and procurement, and environmental impact". **The dataset has no supply, waste, procurement or environmental columns** (checked against every column in the data dictionary). This looks like a template left over in the brief. Ask the organisers what they expect.
- The plan's six judging criteria and weights (20/20/20/20/10/10), the pitch format and the public vote **don't appear in any file in this folder**. They may be on the rules page, but they can't be checked here.
- The plan says "the 'workplace' is the hospital" to fit the hackathon theme. The brief doesn't mention a workplace theme. Check where this came from.

**Recommendation (for the team to decide):** make the report the main submission, because it's the only deliverable the brief names. Cover all five analysis areas, with numbers and method notes. Present CareForce Twin as the "Actionable insights" section and the live demo. Most of the analysis for area 4 is already in `headline_numbers.csv`. This is the biggest decision in Part 1. Make it before the scope is frozen.

---

## 1.1 Rules check

The brief answers none of the seven rules questions directly. Here is what the files say.

| Question | What the files say | Status |
|---|---|---|
| Is supplementary or simulated data allowed? | The brief doesn't say. It says "feel free to explore further" about the guiding questions, which isn't permission. | Needs a person: ask the organisers in writing |
| Is work done before 29 Nov allowed? | Not stated. The brief files are dated 10 Nov, so the dataset was released earlier. | Needs a person |
| What must the submission contain? | The brief lists a report: executive summary, detailed analysis with visualisations, method notes, and actionable insights. It says nothing about a deck, video, repo or live link, or about length or format. | Partly answered |
| Is the pitch live, recorded or both? How long? Q&A? | Not stated | Needs a person |
| How does public engagement work? | Not stated | Needs a person |
| Are AI coding assistants allowed, and must they be declared? | Not stated | Needs a person |
| Team size, and does everyone need to register? | Not stated | Needs a person |
| Deadline | The plan says 30 Nov, 10:59 PM GMT (11:59 PM WAT). The brief doesn't state a deadline. | Needs a person: confirm on the platform |

There's an extra question to ask the organisers: *"The deliverables mention supply availability, wastage, procurement and environmental impact, but the dataset has no columns for these. Should we cover the five analysis areas only?"*

## 1.2 Roles

**Needs a person.** No team member names appear in any file. Fill this in:

| Role | Name | Backup | Key deliverable |
|---|---|---|---|
| Data and modelling lead | | | `model_outputs.json`, validation table |
| Dashboard and design lead | | | Live prototype link |
| Method notes and research lead | | | Method notes (the brief requires these) |
| Pitch and demo lead | | | Deck, video, submission receipt |

If the report becomes the main deliverable (section 0), the research lead should own the report and the five analysis areas.

## 1.3 Problem statement (Verified, wording corrected)

The plan's version says EDs "met the 4-hour target 81% … of the time". That's not what the column measures. `ed_4hr_pct` is the **share of ED patients** admitted, transferred or discharged within 4 hours. Corrected:

> *As vacancies and staff burnout rose, the share of emergency patients seen within 4 hours fell from 81% before the pandemic to 70% after it, and planners have no simple way to see where to hire, how many posts to fill, or whether they are draining poorer countries to do it.*

| Number in the sentence | Value | Filter |
|---|---|---|
| ED patients within 4 hours, before | 81.1% | Pre-Pandemic phase (2018 Q1 to 2020 Q1), mean of region-quarters |
| ED patients within 4 hours, after | 70.3% | Post-Pandemic phase (2023 Q1 to 2024 Q4) |
| Burnout | 58.1 (2018), peak 72.3 (2022), 63.7 (2024) | Mean of region rows per survey year |
| Vacancy rate | 6.8% (2018), peak 11.1% (2022), 8.0% (2024) | Same |

Two cautions for the pitch:

- **ED performance was lowest in the Recovery phase, not the Acute phase:** 65.1% in Recovery against 77.4% in Acute. The lowest quarter was 2022 Q3 at 64.6%. Don't say "it fell during the pandemic"; say when.
- "Rose together" describes a correlation. Nothing in the data shows that vacancies cause ED decline.

Theme line (only if the "workplace" theme is confirmed, see section 0): *the workplace is the hospital, and AI turns workforce data into a staffing decision a planner can act on.*

## 1.4 Users

The three personas in the plan (Amara, David, Dr Banda) are **illustrative, not real people we interviewed**. Label them that way in the deck. The open action stays: if anyone on the team can reach a nurse, doctor or hospital manager, ask the two questions in the plan. Don't put a quote in the pitch unless someone actually said it.

## 1.5 Data audit (Done, Verified)

**Integrity.** All five tables match the row counts in the data dictionary (32 / 28 / 212 / 5,936 / 1,484). All primary keys are unique. Every foreign key resolves. Each fact row's country matches its region's country. Every workforce `date_id` is Q4 of its survey year. **No missing values in any column.**

Small note: the dictionary calls the performance file `health_performance.csv`, but the file supplied is `fact_health_performance.csv`. The loader handles this.

**Headline numbers.** All 27 numbers are in `docs/headline_numbers.csv`, each with its table, filter and method. Every figure in the project plan reproduces exactly, with one rounding correction:

| Plan said | Measured | Verdict |
|---|---|---|
| Burnout 58.1 → 72.3 (2022) → 63.7 | 58.1 → 72.3 (2022) → 63.7 | Matches |
| Vacancy 6.8% → 11.1% → 8.0% | Same | Matches |
| ED 81.1% pre, 70.3% in 2023–24 | 81.1%, 70.3% | Matches |
| Elective waits 9.2 → 15.2 (acute) → 12.2 weeks | Same | Matches |
| Norway, Germany, Finland, Sweden and Denmark back to pre-pandemic waits | 2024 vs 2019 within 0.3 weeks for all five | Matches |
| UK elective waits 15.6 vs 8.0 weeks | 15.6 (Post-Pandemic) vs 8.0 (Pre-Pandemic) | Matches |
| corr(vacancy, burnout) 0.58 pooled, 0.73 within countries | 0.58, 0.73 | Matches |
| corr(last year's vacancy, ED) −0.43; elective 0.21 | −0.43, 0.21 (n = 1,272 region-years) | Matches. Within countries it's −0.45 |
| Doctors per 1,000: 3.7 high income, 0.1 low income | **3.78** and 0.11 | **Use 3.8**, not 3.7 |

The plan's other numbers haven't been checked yet. They belong to Part 2 or use definitions that aren't written down: the gradient-boosting R² of about 30%, the resilience-score ranking, and the spend vs elective change correlation of −0.12. Don't quote them until Part 2 recomputes them.

**Which columns vary within a country?** This is the share of total variance left after removing country means:

| Essentially country-level (under 4%) | Varies within countries |
|---|---|
| doctors_per_1000 2.3%, nurses_per_1000 2.1%, **international_recruit_pct 2.8%**, beds_per_1000 1.8%, avg_length_of_stay_days 3.4%, health_spend_per_capita_usd 2.0% | vacancy_rate_pct 63%, burnout_index 86%, ed_4hr_pct 55%, elective_wait_weeks 62%, icu_occupancy_pct 54%, readmission_30d_pct 83% |

This confirms the plan's claim of about 2 to 3%. It adds one new consequence: **the recruitment lens is country-level.** International recruitment barely differs between regions of the same country, so show it per country, not per region.

Most within-country variation in burnout comes from time, not from differences between regions. Only 28% of burnout variance remains after removing country-by-year means; for vacancy it's 38%. So the "strain radar" will separate regions less than it separates countries and years.

**Posts-to-fill formula (fixed and recorded):**

```
filled posts  = (doctors_per_1000 + nurses_per_1000) × population_thousands
vacant posts  = filled posts / (1 − v) × v,   where v = vacancy_rate_pct / 100
```

Assumptions to state in the method notes:

1. Doctors and nurses per 1,000 count filled posts, one person per post (headcount, not full-time equivalent).
2. `vacancy_rate_pct` covers "funded clinical posts", which may include roles other than doctors and nurses. Applying it to doctors plus nurses is our assumption.

Applied to 2024, the formula implies about 3.09 million vacant doctor and nurse posts across all 212 regions. That's a sanity check, not a headline.

**Keeping the data apart (Done).** `model/load_data.py` loads the official tables with `load_official()`, which rejects any table carrying a `data_provenance` column. Simulated data can only be joined with `join_simulated(..., acknowledge_simulated=True)`, and the joined result is still rejected by `assert_official()`. `model/test_load_data.py` has 4 tests, all passing.

**Simulated files (Verified).** All rows are tagged `SIMULATED_SUPPLEMENTARY`. `workforce_extension` covers all 1,484 official workforce IDs. `country_workforce_economics` covers all 32 countries. `international_recruit_flows` has 32 destinations, and each sums to 100%. The supplement dictionary says several columns were generated from burnout and vacancy by formula, so any link "found" between them is built in, not discovered.

## 1.6 Scope (draft, needs team sign-off)

The plan's priority table stands, with three additions from this audit:

| Priority | Feature | Cut if behind? | Note from audit |
|---|---|---|---|
| Must | **Analytical report: 5 analysis areas, executive summary, method notes, synthetic data footer** | No | **Added.** It's the only deliverable the brief names |
| Must | Strain radar per country and region | No | Regions differ less than countries and years do (see 1.5) |
| Must | Vacancy slider with burnout and ED change, plus uncertainty bands | No | Vacancy is the right lever, because it varies within countries |
| Must | Posts-to-fill calculator | No | Uses the formula and assumptions in 1.5 |
| Must | "What this data can and can't show" panel | No | Include: synthetic data, country-level columns, correlation is not cause |
| Should | Ethical-recruitment lens | Simplify to a flag list | **Country-level only** |
| Should | Assumptions panel for costs and AI admin time | Drop if the rules forbid supplementary data | Every value is simulated; the −0.06 AI effect is our choice |
| Could | Auto-generated action brief | First to cut | |
| Could | PDF export of the brief | Second to cut | |

## 1.7 Workspace

| Item | Status |
|---|---|
| Folders `data/official`, `data/simulated`, `notebooks`, `model`, `dashboard`, `docs` | **Done** (this folder, `careforce-twin/`). It isn't a git repository yet |
| Shared drive, team chat, check-in times (08:00, 13:00, 18:00, 22:00) | Needs a person |
| Every member registered on the platform, Track 1 selected | Needs a person |

---

## Gate to Part 2

| Gate item | Status |
|---|---|
| Rules answered | **Open.** Seven questions plus the brief-mismatch question for the organisers |
| Roles filled in | **Open** |
| One-page brief agreed | **Draft ready** (`docs/ONE_PAGE_BRIEF.md`) |
| Scope table signed off | **Draft ready.** Decide first whether the report is the main deliverable |
| Data audit | **Done** |
