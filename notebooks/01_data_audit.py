"""Part 1.5 data audit: integrity checks and headline numbers.

Run from the project root:  python3 notebooks/01_data_audit.py
Writes:  data/processed/headline_numbers.csv
The printed audit is kept in data/processed/data_audit_output.txt:
    python3 notebooks/01_data_audit.py > data/processed/data_audit_output.txt

Every headline number is computed here with its filter written next to it.
Averages are unweighted means over region rows unless stated otherwise.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "model"))
from load_data import PROCESSED_DIR, load_official, load_simulated  # noqa: E402

t = load_official()
country, date, hs, perf, wf = (t[k] for k in
                               ["country", "date", "health_system", "health_performance", "workforce"])
rows: list[dict] = []


def record(metric, value, unit, table, filter_, method, plan_value=""):
    rows.append(dict(metric=metric, value=value, unit=unit, table=table, filter=filter_,
                     method=method, plan_value=plan_value))
    print(f"  {metric}: {value} {unit}   (plan said: {plan_value})")


print("== 1. Row counts and keys")
expected = {"country": 32, "date": 28, "health_system": 212, "health_performance": 5936, "workforce": 1484}
for name, n in expected.items():
    print(f"  {name}: {len(t[name])} rows (dictionary says {n}) {'OK' if len(t[name]) == n else 'MISMATCH'}")
for name, key in [("country", "country_id"), ("date", "date_id"), ("health_system", "system_id"),
                  ("health_performance", "perf_id"), ("workforce", "workforce_id")]:
    print(f"  {name}.{key} unique: {t[name][key].is_unique}")
print(f"  perf unique on (system_id, date_id): {not perf.duplicated(['system_id', 'date_id']).any()}")
print(f"  workforce unique on (system_id, survey_year): {not wf.duplicated(['system_id', 'survey_year']).any()}")
print(f"  years: {date.year.min()}-{date.year.max()}, survey years: {sorted(wf.survey_year.unique())}")
print(f"  regions per country: {sorted(hs.groupby('country_id').size().value_counts().to_dict().items())}")

print("== 2. Referential integrity")
for name, df in [("health_performance", perf), ("workforce", wf)]:
    print(f"  {name}: system_id all in health_system {df.system_id.isin(hs.system_id).all()}, "
          f"country_id all in country {df.country_id.isin(country.country_id).all()}, "
          f"date_id all in date {df.date_id.isin(date.date_id).all()}")
    m = df.merge(hs[["system_id", "country_id"]], on="system_id", suffixes=("", "_hs"))
    print(f"  {name}: fact country_id matches region's country {(m.country_id == m.country_id_hs).all()}")
wq = wf.merge(date[["date_id", "year", "quarter"]], on="date_id")
print(f"  workforce date_id is Q4 of survey_year: {((wq.quarter == 4) & (wq.year == wq.survey_year)).all()}")

print("== 3. Missing values (count of nulls per column; only non-zero shown)")
for name, df in t.items():
    nulls = df.isna().sum()
    nulls = nulls[nulls > 0]
    print(f"  {name}: {'none' if nulls.empty else nulls.to_dict()}")

print("== 4. Value ranges")
for name, df in [("health_performance", perf), ("workforce", wf)]:
    num = df.drop(columns=[c for c in df.columns if c.endswith("_id") or c == "survey_year"])
    print(num.describe().T[["min", "mean", "max"]].round(2).to_string())

print("== 5. Within-country share of variance (within-country variance / total variance)")
print("   Low share = the column is essentially country-level.")
P = perf.merge(date[["date_id", "year", "pandemic_phase"]], on="date_id")


def within_share(df, col):
    total = df[col].var(ddof=0)
    within = (df[col] - df.groupby("country_id")[col].transform("mean")).var(ddof=0)
    return within / total


def within_region_year_share(df, col, time_col):
    """Share of variance left after removing country-by-time means
    (variation between regions of the same country in the same period)."""
    total = df[col].var(ddof=0)
    within = (df[col] - df.groupby(["country_id", time_col])[col].transform("mean")).var(ddof=0)
    return within / total


var_rows = []
for col in ["doctors_per_1000", "nurses_per_1000", "vacancy_rate_pct", "burnout_index", "international_recruit_pct"]:
    var_rows.append(("workforce", col, within_share(wf, col), within_region_year_share(wf, col, "survey_year")))
for col in ["beds_per_1000", "icu_occupancy_pct", "ed_4hr_pct", "elective_wait_weeks", "avg_length_of_stay_days",
            "health_spend_per_capita_usd", "readmission_30d_pct", "excess_mortality_per_100k"]:
    var_rows.append(("health_performance", col, within_share(P, col), within_region_year_share(P, col, "date_id")))
for tbl, col, s1, s2 in var_rows:
    print(f"  {tbl}.{col}: within-country {s1:.1%}; between regions in same country & period {s2:.1%}")

print("== 6. Headline numbers")
# Burnout and vacancy by survey year
by_year = wf.groupby("survey_year")[["burnout_index", "vacancy_rate_pct"]].mean().round(1)
print(by_year.to_string())
peak_year = int(by_year.burnout_index.idxmax())
record("burnout_index mean, 2018", by_year.loc[2018, "burnout_index"], "index 0-100", "workforce",
       "survey_year = 2018, all 212 regions", "unweighted mean of region rows", "58.1")
record(f"burnout_index mean, peak year ({peak_year})", by_year.burnout_index.max(), "index 0-100", "workforce",
       f"survey_year = {peak_year}, all regions", "unweighted mean; peak = max over survey years", "72.3 (2022)")
record("burnout_index mean, 2024", by_year.loc[2024, "burnout_index"], "index 0-100", "workforce",
       "survey_year = 2024", "unweighted mean", "63.7")
vpk = int(by_year.vacancy_rate_pct.idxmax())
record("vacancy_rate_pct mean, 2018", by_year.loc[2018, "vacancy_rate_pct"], "%", "workforce",
       "survey_year = 2018", "unweighted mean", "6.8")
record(f"vacancy_rate_pct mean, peak year ({vpk})", by_year.vacancy_rate_pct.max(), "%", "workforce",
       f"survey_year = {vpk}", "unweighted mean; peak = max over survey years", "11.1")
record("vacancy_rate_pct mean, 2024", by_year.loc[2024, "vacancy_rate_pct"], "%", "workforce",
       "survey_year = 2024", "unweighted mean", "8.0")

# ED 4-hour by phase and by year
ph = P.groupby("pandemic_phase")[["ed_4hr_pct", "elective_wait_weeks"]].mean().round(1)
print(ph.to_string())
yr = P.groupby("year")[["ed_4hr_pct", "elective_wait_weeks"]].mean().round(1)
print(yr.to_string())
q = P.groupby("date_id").ed_4hr_pct.mean()
low_q = date.set_index("date_id").loc[q.idxmin(), "year_quarter"]
record("ed_4hr_pct mean, Pre-Pandemic phase", ph.loc["Pre-Pandemic", "ed_4hr_pct"], "%", "health_performance",
       "pandemic_phase = Pre-Pandemic (2018 Q1-2020 Q1)", "unweighted mean of region-quarters", "81.1")
record("ed_4hr_pct mean, Post-Pandemic phase", ph.loc["Post-Pandemic", "ed_4hr_pct"], "%", "health_performance",
       "pandemic_phase = Post-Pandemic (2023 Q1-2024 Q4)", "unweighted mean of region-quarters", "70.3 (2023-24)")
record("ed_4hr_pct lowest quarter", f"{round(q.min(), 1)} ({low_q})", "%", "health_performance",
       "all regions, each quarter", "min over quarters of the all-region mean", "")
for phase, plan in [("Pre-Pandemic", "9.2"), ("Acute Pandemic", "15.2"), ("Post-Pandemic", "12.2 (2023-24)")]:
    record(f"elective_wait_weeks mean, {phase}", ph.loc[phase, "elective_wait_weeks"], "weeks",
           "health_performance", f"pandemic_phase = {phase}", "unweighted mean of region-quarters", plan)

# Elective waits: 2019 vs 2021 and recovery (brief analysis area 2)
cy = P.merge(country[["country_id", "country_name"]], on="country_id").groupby(["country_name", "year"]) \
    .elective_wait_weeks.mean().unstack()
recov = pd.DataFrame({"2019": cy[2019], "2021": cy[2021], "2024": cy[2024],
                      "post_2023_24": P[P.pandemic_phase == "Post-Pandemic"].merge(
                          country[["country_id", "country_name"]]).groupby("country_name").elective_wait_weeks.mean(),
                      "pre_phase": P[P.pandemic_phase == "Pre-Pandemic"].merge(
                          country[["country_id", "country_name"]]).groupby("country_name").elective_wait_weeks.mean()})
recov["post_minus_pre"] = recov.post_2023_24 - recov.pre_phase
print(recov.round(1).sort_values("post_minus_pre").to_string())
for c in ["Norway", "Germany", "Finland", "Sweden", "Denmark"]:
    record(f"elective_wait_weeks {c}: 2024 vs 2019", f"{cy.loc[c, 2024]:.1f} vs {cy.loc[c, 2019]:.1f}", "weeks",
           "health_performance", f"country = {c}, calendar years 2019 and 2024", "unweighted mean of region-quarters",
           "returned to pre-pandemic level")
uk = "United Kingdom"
record("elective_wait_weeks UK, Post-Pandemic vs Pre-Pandemic",
       f"{recov.loc[uk, 'post_2023_24']:.1f} vs {recov.loc[uk, 'pre_phase']:.1f}", "weeks", "health_performance",
       "country = United Kingdom; phases Post-Pandemic and Pre-Pandemic", "unweighted mean of region-quarters",
       "15.6 vs 8.0")
record("elective_wait_weeks UK, 2024 vs 2019", f"{cy.loc[uk, 2024]:.1f} vs {cy.loc[uk, 2019]:.1f}", "weeks",
       "health_performance", "country = United Kingdom; calendar years", "unweighted mean of region-quarters", "")

# Correlations
wf_c = wf.copy()
r_pooled = wf_c.vacancy_rate_pct.corr(wf_c.burnout_index)
dm = wf_c.groupby("country_id")[["vacancy_rate_pct", "burnout_index"]].transform(lambda s: s - s.mean())
r_within = dm.vacancy_rate_pct.corr(dm.burnout_index)
record("corr(vacancy, burnout), all region-years", round(r_pooled, 2), "Pearson r", "workforce",
       "all 1,484 region-years", "Pearson on raw values", "0.58")
record("corr(vacancy, burnout), within countries", round(r_within, 2), "Pearson r", "workforce",
       "all region-years", "Pearson after subtracting each country's mean (country-demeaned)", "0.73")

# Lagged vacancy (survey year t, Q4) vs next calendar year mean ED / elective, per region
ann = P.groupby(["system_id", "year"])[["ed_4hr_pct", "elective_wait_weeks"]].mean().reset_index()
lag = wf[["system_id", "survey_year", "vacancy_rate_pct"]].assign(year=lambda d: d.survey_year + 1) \
    .merge(ann, on=["system_id", "year"])
record("corr(vacancy year t, ED 4hr year t+1)", round(lag.vacancy_rate_pct.corr(lag.ed_4hr_pct), 2), "Pearson r",
       "workforce + health_performance", f"region-years with survey_year 2018-2023 (n={len(lag)})",
       "Pearson, pooled raw values; ED = mean of the 4 quarters of year t+1", "-0.43")
record("corr(vacancy year t, elective wait year t+1)",
       round(lag.vacancy_rate_pct.corr(lag.elective_wait_weeks), 2), "Pearson r",
       "workforce + health_performance", f"same as above (n={len(lag)})", "Pearson, pooled raw values", "0.21")
lag_dm = lag.merge(hs[["system_id", "country_id"]])
d2 = lag_dm.groupby("country_id")[["vacancy_rate_pct", "ed_4hr_pct"]].transform(lambda s: s - s.mean())
record("corr(vacancy t, ED t+1), within countries", round(d2.vacancy_rate_pct.corr(d2.ed_4hr_pct), 2), "Pearson r",
       "workforce + health_performance", "same rows, country-demeaned", "Pearson after country demeaning", "")

# Doctors per 1,000 by income group
W = wf.merge(country[["country_id", "income_group"]])
cd = W.groupby(["income_group", "country_id"]).doctors_per_1000.mean().groupby("income_group").mean().round(2)
print(cd.to_string())
for g, plan in [("High income", "3.7"), ("Low income", "0.1")]:
    record(f"doctors_per_1000, {g}", cd[g], "per 1,000", "workforce",
           f"income_group = {g}, all survey years", "mean of country means (each country = mean of its region-years)",
           plan)

# Posts-to-fill formula check (region level, latest survey year)
w24 = wf[wf.survey_year == 2024].merge(hs[["system_id", "population_thousands"]])
filled = (w24.doctors_per_1000 + w24.nurses_per_1000) * w24.population_thousands  # per 1,000 x thousands = people
v = w24.vacancy_rate_pct / 100
vacant = filled / (1 - v) * v
record("vacant doctor+nurse posts implied, 2024, all regions", int(round(vacant.sum(), -3)), "posts",
       "workforce + health_system", "survey_year = 2024",
       "sum over regions of filled/(1-v)*v; filled = (doctors+nurses per 1,000) x population_thousands", "")

out = pd.DataFrame(rows)
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
out.to_csv(PROCESSED_DIR / "headline_numbers.csv", index=False)
print(f"\nWrote {len(out)} rows to data/processed/headline_numbers.csv")

print("== 7. Simulated files")
s = load_simulated()
ext = s["workforce_extension"]
print(f"  workforce_extension rows {len(ext)}; workforce_id matches official "
      f"{set(ext.workforce_id) == set(wf.workforce_id)}")
cwe = s["country_workforce_economics"]
print(f"  country_workforce_economics rows {len(cwe)}; country_id matches {set(cwe.country_id) == set(country.country_id)}")
fl = s["international_recruit_flows"]
sums = fl.groupby("destination_country_id").share_of_intl_trained_doctors_pct.sum()
print(f"  international_recruit_flows rows {len(fl)}; destinations {fl.destination_country_id.nunique()}; "
      f"share sums min {sums.min():.1f} max {sums.max():.1f}")
