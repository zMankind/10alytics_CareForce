"""Export everything the dashboard needs into one file.

Writes data/processed/model_outputs.json and dashboard/model_outputs.js
(window.CF = {...}) so the page works from file:// with no network.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from load_data import PROCESSED_DIR, ROOT, load_official, load_simulated

OUT = PROCESSED_DIR
FOOTER = "Synthetic data. Associations, not proven causes."
CHART_FOOTER = "Source: 10Alytics synthetic dataset (fictional regions). Not real health-system data."
SIM_FOOTER = "Includes team-simulated assumptions (SIMULATED_SUPPLEMENTARY)."
YEARS = list(range(2018, 2025))


def r(x, d=2):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    return round(float(x), d)


def build(panel, strain_regions, strain_country, strain_meta, summary, gate, expl, sim, slopes, slope_rows,
          flags, rec_meta) -> dict:
    t = load_official()
    date, perf = t["date"], t["health_performance"]

    # Country KPIs by year (means of regions; performance = calendar-year mean).
    kp = panel.groupby(["country_id", "t"]).agg(
        vacancy=("vacancy", "mean"), burnout=("burnout", "mean"), ed=("ed_t", "mean"), elective=("elective_t", "mean"),
        doctors=("doctors", "mean"), nurses=("nurses", "mean"), intl_recruit=("intl_recruit", "mean")).reset_index()
    countries = []
    cinfo = panel.drop_duplicates("country_id").set_index("country_id")
    for cid, g in strain_country.groupby("country_id"):
        k = kp[kp.country_id == cid].set_index("t")
        i = cinfo.loc[cid]
        countries.append({
            "country_id": int(cid), "name": i.country_name, "iso3": i.iso3, "income_group": i.income_group,
            "who_region": i.who_region,
            "strain_by_year": {str(int(y)): r(v, 1) for y, v in zip(g.t, g.strain_weighted)},
            "strain_unweighted_by_year": {str(int(y)): r(v, 1) for y, v in zip(g.t, g.strain_unweighted)},
            "rank_by_year": {str(int(y)): int(v) for y, v in zip(g.t, g["rank"])},
            "peer_median_income_by_year": {str(int(y)): r(v, 1) for y, v in zip(g.t, g.peer_median_income)},
            "peer_median_who_by_year": {str(int(y)): r(v, 1) for y, v in zip(g.t, g.peer_median_who)},
            "kpis_by_year": {str(int(y)): {c: r(k.loc[y, c], 2) for c in
                                           ["vacancy", "burnout", "ed", "elective", "doctors", "nurses", "intl_recruit"]}
                             for y in k.index},
        })

    regions = []
    for sid, g in strain_regions.groupby("system_id"):
        p = panel[panel.system_id == sid].sort_values("t")
        first = p.iloc[0]
        regions.append({
            "system_id": int(sid), "country_id": int(first.country_id), "name": first.system_name,
            "code": first.system_code, "area_type": first.area_type, "population_thousands": int(first.population_thousands),
            "strain_by_year": {str(int(y)): r(v, 1) for y, v in zip(g.t, g.strain)},
            "hotspot_by_year": {str(int(y)): bool(v) for y, v in zip(g.t, g.hotspot_top20)},
            "rising_by_year": {str(int(y)): bool(v) for y, v in zip(g.t, g.rising)},
            "trend": [{"t": int(x.t), "vacancy": r(x.vacancy, 1), "burnout": r(x.burnout, 1), "ed": r(x.ed_t, 1),
                       "elective": r(x.elective_t, 1), "staff": r(x.staff, 2)} for x in p.itertuples()],
        })

    # Overall series (unweighted means of region rows) and by phase.
    py = perf.merge(date[["date_id", "year", "pandemic_phase"]], on="date_id")
    series = {
        "overall_by_year": [{"t": int(y), "ed": r(g.ed_4hr_pct.mean(), 2), "elective": r(g.elective_wait_weeks.mean(), 2),
                             "vacancy": r(panel[panel.t == y].vacancy.mean(), 2), "burnout": r(panel[panel.t == y].burnout.mean(), 2)}
                            for y, g in py.groupby("year")],
        "overall_by_phase": [{"phase": ph, "ed": r(g.ed_4hr_pct.mean(), 2), "elective": r(g.elective_wait_weeks.mean(), 2)}
                             for ph, g in py.groupby("pandemic_phase")],
        "corr_vacancy_burnout_all": r(panel.vacancy.corr(panel.burnout), 3),
        "corr_vacancy_burnout_by_country": {str(int(c)): r(g.vacancy.corr(g.burnout), 3) for c, g in panel.groupby("country_id")},
        "n_by_country": {str(int(c)): int(len(g)) for c, g in panel.groupby("country_id")},
    }

    sim_by_region = {}
    for sid, g in sim.groupby("system_id"):
        sim_by_region[str(int(sid))] = [{k: (r(v, 3) if k not in ("d",) else float(v)) for k, v in row.items()
                                         if k not in ("system_id", "country_id")} for row in g.to_dict("records")]

    ed_card = summary[summary.target == "ed_next"]
    headline_mode = "predictive" if gate["ed_next"]["beats_strongest_baseline"] else "descriptive"
    validation = {
        "headline_mode": headline_mode,
        "gate": gate,
        "summary": json.loads(summary.round(4).to_json(orient="records")),
        "model_card": json.loads(ed_card.round(3).to_json(orient="records")),
        "best_model": gate["ed_next"]["best_model"],
        "mae_improvement_pct": r(gate["ed_next"]["mae_improvement_pct"], 1),
        "slopes": [{k: (r(v, 4) if isinstance(v, float) else v) for k, v in s.items()} for s in slope_rows],
        "notes": [
            "LOCO = leave one country out: train on 31 countries, test on the 32nd, for all 32.",
            "Time split: train on survey years 2018-2021, test on 2022-2023, without year effects.",
            "Trend baseline: this year's value plus the average change in the same year in the training data (LOCO), "
            "or plus the last training year's average change (time split).",
            "Country-level columns (staffing, beds, spending) are absorbed by country fixed effects.",
            "Per-country R2 is noisy (24 to 72 rows per fold); MAE is the headline measure.",
        ],
    }

    flows = load_simulated()["international_recruit_flows"]
    hn = pd.read_csv(PROCESSED_DIR / "headline_numbers.csv").fillna("")
    assumptions = [
        {"name": "Posts counted as head count, one person per post", "value": None, "unit": "", "provenance": "TEAM_CHOICE", "editable": False},
        {"name": "Funded posts held constant when posts are filled", "value": None, "unit": "", "provenance": "TEAM_CHOICE", "editable": False},
        {"name": "Vacancy rate (all funded clinical posts) applied to doctors + nurses only", "value": None, "unit": "", "provenance": "TEAM_CHOICE", "editable": False},
        {"name": "Lowest vacancy rate the simulator allows", "value": 0.5, "unit": "%", "provenance": "TEAM_CHOICE", "editable": False},
        {"name": "Bootstrap draws (whole countries resampled)", "value": slopes["n_boot"], "unit": "draws", "provenance": "TEAM_CHOICE", "editable": False},
        {"name": "Dependent: top-quartile threshold for doctors trained abroad, 2024", "value": rec_meta["dependent_threshold_pct"], "unit": "%", "provenance": "OFFICIAL", "editable": False},
        {"name": "Vulnerable: doctors per 1,000 below", "value": 1.0, "unit": "per 1,000", "provenance": "TEAM_CHOICE", "editable": False},
        {"name": "Strain index weights (vacancy, burnout, staff reversed)", "value": "equal", "unit": "", "provenance": "TEAM_CHOICE", "editable": False},
    ]
    b, e = slopes["beta_b"], slopes["beta_e"]
    data_notes = {
        "can_show": [
            "How workforce and service measures moved across 32 countries and 212 fictional regions, 2018-2024, including the pandemic phases.",
            "Which countries and regions score higher on our strain index (vacancy, burnout, staffing).",
            f"Within countries, a 1-point higher vacancy rate goes with about {b['est']:.2f} more burnout points in the same year "
            f"(80% band {b['p10']:.2f} to {b['p90']:.2f}).",
            "Posts-to-fill arithmetic under the stated assumptions.",
        ],
        "cannot_show": [
            "Real-world performance or effects: every performance, workforce and spending figure is simulated.",
            "Cause and effect: all relationships shown are associations.",
            f"That cutting vacancies would improve emergency care: within countries, vacancy is not clearly associated with next-year ED performance "
            f"(slope {e['est']:+.3f} points, 80% band {e['p10']:+.3f} to {e['p90']:+.3f}, which includes zero).",
            "Reliable predictions of ED performance or elective waits: our models did not beat last year's value plus the average yearly change.",
            "Real differences between regions of the same country for staffing, beds, spending, length of stay or doctors trained abroad (under 4% of their variation is within a country).",
            "Urban and rural differences: the data dictionary says rates carry no urban or rural pattern.",
            "Where doctors actually come from: the source-country mix is simulated by our team.",
            "Supplies, waste, procurement or environmental impact: the dataset has no columns for these.",
            "Any effect of AI tools: the simulated admin-time slope (-0.06) is a number our team chose.",
        ],
    }

    return {
        "meta": {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seed": 2026, "latest_year": 2024,
                 "years": YEARS, "footer": FOOTER, "chart_footer": CHART_FOOTER, "sim_footer": SIM_FOOTER},
        "countries": countries,
        "regions": regions,
        "strain": strain_meta,
        "validation": validation,
        "shap": {k: v for k, v in expl.items()},
        "simulator": {"beta_b": b, "beta_e": e, "beta_e_with_burnout": slopes["beta_e_with_burnout"],
                      "pooled_burnout_slope": slopes["pooled_burnout_slope"], "band_meaning": slopes["band_meaning"],
                      "steps": [x / 2 for x in range(11)], "year": 2024, "by_region": sim_by_region},
        "recruitment_flags": json.loads(flags.drop(columns=["who_safeguards_list"]).assign(who_safeguards_list=None).to_json(orient="records")),
        "recruitment_meta": {k: v for k, v in rec_meta.items() if k != "exposure"},
        "recruitment_flows": {"provenance": "SIMULATED_SUPPLEMENTARY", "rows": flows.to_dict("records"),
                              "exposure": rec_meta["exposure"]},
        "headline_numbers": hn.to_dict("records"),
        "assumptions": assumptions,
        "data_notes": data_notes,
        "series": series,
    }


def write(data: dict) -> None:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=lambda o: o.item() if hasattr(o, "item") else str(o))
    (OUT / "model_outputs.json").write_text(text, encoding="utf-8")
    js = ROOT / "dashboard" / "model_outputs.js"
    js.write_text("window.CF = " + text + ";\n", encoding="utf-8")
    print(f"export: model_outputs.js {js.stat().st_size / 1e6:.2f} MB; headline_mode = {data['validation']['headline_mode']}")
