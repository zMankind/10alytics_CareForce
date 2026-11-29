"""Engine tests. Run `python run_all.py` first, then `python -m pytest model/`."""
import json
import re

import numpy as np
import pandas as pd
import pytest

from load_data import PROCESSED_DIR, ROOT

OUT = PROCESSED_DIR
SIM_COLUMNS = {"ai_tool_adoption_pct", "admin_time_pct", "turnover_rate_pct", "sickness_absence_pct",
               "agency_spend_share_pct", "overtime_hours_per_fte_month", "avg_doctor_salary_usd",
               "avg_nurse_salary_usd", "recruit_cost_per_doctor_usd", "recruit_cost_per_nurse_usd",
               "medical_grads_per_100k", "training_cost_per_doctor_usd", "share_of_intl_trained_doctors_pct"}
FROZEN_KEYS = {"meta", "countries", "regions", "strain", "validation", "shap", "simulator", "recruitment_flags",
               "recruitment_flows", "headline_numbers", "assumptions", "data_notes", "series"}


@pytest.fixture(scope="module")
def panel():
    return pd.read_csv(OUT / "panel.csv")


@pytest.fixture(scope="module")
def cf():
    return json.loads((OUT / "model_outputs.json").read_text(encoding="utf-8"))


def test_panel_shape_and_lagged_correlation(panel):
    assert len(panel) == 1484
    m = panel[panel.has_target]
    assert len(m) == 1272
    assert round(m.vacancy.corr(m.ed_next), 2) == -0.43
    w = m.groupby("country_id")[["vacancy", "ed_next"]].transform(lambda s: s - s.mean())
    assert round(w.vacancy.corr(w.ed_next), 2) == -0.45


def test_strain_range_and_hotspots():
    s = pd.read_csv(OUT / "strain_index.csv")
    assert s.strain.notna().all() and s.strain.between(0, 100).all()
    share = s.groupby("t").hotspot_top20.mean()
    assert share.between(0.18, 0.23).all(), share.to_dict()


def test_posts_to_fill():
    sim = pd.read_csv(OUT / "simulator.csv")
    assert (sim[sim.d == 0].posts_to_fill.abs() < 1e-9).all()
    diffs = sim.sort_values(["system_id", "d"]).groupby("system_id").posts_to_fill.diff().dropna()
    assert (diffs >= -1e-9).all()
    assert (sim.posts_to_fill <= sim.vacant_now + 1e-6).all()
    assert abs(sim[sim.d == 0].vacant_now.sum() - 3_091_000) <= 1_000
    assert len(sim) == 212 * 11


def test_bootstrap_bands(cf):
    for k in ("beta_b", "beta_e"):
        b = cf["simulator"][k]
        assert b["p10"] <= b["est"] <= b["p90"]


def test_frozen_keys(cf):
    assert FROZEN_KEYS <= set(cf)


def test_simulated_values_are_tagged(cf):
    def walk(node, tagged):
        if isinstance(node, dict):
            tagged = tagged or node.get("provenance") == "SIMULATED_SUPPLEMENTARY" \
                or node.get("data_provenance") == "SIMULATED_SUPPLEMENTARY"
            assert tagged or not (SIM_COLUMNS & set(node)), f"untagged simulated columns: {SIM_COLUMNS & set(node)}"
            for v in node.values():
                walk(v, tagged)
        elif isinstance(node, list):
            for v in node:
                walk(v, tagged)
    walk(cf, False)


BANNED = {  # unverified plan figures: regex -> description
    r"(?<![\d.])1\.17(?![\d])": "1.17 burnout points per vacancy point",
    r"(?<![\d.])(?:about |~)30\s?%": "about 30% (old R2 claim)",
    r"[−-]0\.12(?![\d])": "-0.12 spend vs elective correlation",
    r"(?i)explains about 11\s?%": "explains about 11% of elective waits",
    r"(?i)resilience score": "resilience score ranking",
}


def allowed_values(cf) -> set:
    vals = set()
    for row in cf["headline_numbers"]:
        for x in re.findall(r"-?\d+\.\d+|-?\d+", str(row.get("value", ""))):
            vals.add(x.lstrip("-"))
    vals.add(f"{cf['simulator']['pooled_burnout_slope']:.2f}")  # recomputed: pooled slope
    return vals


def test_number_guard(cf):
    allowed = allowed_values(cf)
    files = list((ROOT / "dashboard").glob("*.html")) + [ROOT / "docs" / f for f in
                                                          ("REPORT.md", "PITCH_SCRIPT.md", "SUBMISSION.md")]
    problems = []
    for f in files:
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8")
        for pat, why in BANNED.items():
            for m in re.finditer(pat, text):
                number = re.search(r"\d+(?:\.\d+)?", m.group(0))
                if number and number.group(0) in allowed and "resilience" not in pat:
                    continue
                problems.append(f"{f.name}: '{m.group(0)}' ({why})")
    assert not problems, problems
