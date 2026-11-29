"""Region-year panel: one row per (system_id, t = survey_year).

Workforce values are from the survey in year t (fieldwork in Q4).
Performance values are the mean of the 4 quarters of calendar year t.
Targets are next year's values: ed_next / elective_next = mean of the 4
quarters of year t+1; burnout_next = survey value in year t+1.
Official data only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from load_data import PROCESSED_DIR, load_official

OUT = PROCESSED_DIR
PERF_COLS = {
    "ed_4hr_pct": "ed", "elective_wait_weeks": "elective", "beds_per_1000": "beds",
    "health_spend_per_capita_usd": "spend", "respiratory_illness_pct": "resp", "icu_occupancy_pct": "icu",
}


def build_panel() -> pd.DataFrame:
    t = load_official()
    wf, perf, date, hs, country = (t[k] for k in ["workforce", "health_performance", "date", "health_system", "country"])

    yearly = (perf.merge(date[["date_id", "year"]], on="date_id")
              .groupby(["system_id", "year"])[list(PERF_COLS)].mean()
              .rename(columns=PERF_COLS).reset_index())

    panel = wf.rename(columns={
        "survey_year": "t", "vacancy_rate_pct": "vacancy", "burnout_index": "burnout",
        "doctors_per_1000": "doctors", "nurses_per_1000": "nurses", "international_recruit_pct": "intl_recruit",
    })[["system_id", "country_id", "t", "vacancy", "burnout", "doctors", "nurses", "intl_recruit"]]
    panel["staff"] = panel.doctors + panel.nurses
    panel = (panel
             .merge(hs[["system_id", "system_name", "system_code", "area_type", "population_thousands"]], on="system_id")
             .merge(country[["country_id", "country_name", "iso3", "income_group", "who_region"]], on="country_id"))

    cur = yearly.rename(columns={v: f"{v}_t" for v in PERF_COLS.values()}).rename(columns={"year": "t"})
    panel = panel.merge(cur, on=["system_id", "t"], how="left")

    nxt = yearly[["system_id", "year", "ed", "elective"]].rename(columns={"ed": "ed_next", "elective": "elective_next"})
    nxt["t"] = nxt.year - 1
    panel = panel.merge(nxt.drop(columns="year"), on=["system_id", "t"], how="left")
    bn = panel[["system_id", "t", "burnout"]].rename(columns={"burnout": "burnout_next"})
    bn["t"] = bn.t - 1
    panel = panel.merge(bn, on=["system_id", "t"], how="left")

    panel["log_spend_t"] = np.log(panel.spend_t)
    panel["has_target"] = panel.ed_next.notna()
    panel = panel.sort_values(["system_id", "t"]).reset_index(drop=True)
    assert len(panel) == len(wf), "panel must keep one row per workforce row"
    return panel


def main() -> pd.DataFrame:
    OUT.mkdir(parents=True, exist_ok=True)
    build_panel().to_csv(OUT / "panel.csv", index=False)
    # Every later step uses the saved file, so the pipeline and standalone runs give identical results
    # (a CSV round trip changes floats by ~1e-14, which can move gradient-boosting splits).
    panel = pd.read_csv(OUT / "panel.csv")
    m = panel[panel.has_target]
    within = m.groupby("country_id")[["vacancy", "ed_next"]].transform(lambda s: s - s.mean())
    print(f"panel: {len(panel)} rows, {len(m)} with targets; corr(vacancy, ed_next) = "
          f"{m.vacancy.corr(m.ed_next):.2f}, within countries = {within.vacancy.corr(within.ed_next):.2f}")
    return panel


if __name__ == "__main__":
    main()
