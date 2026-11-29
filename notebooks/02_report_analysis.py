"""Report analysis for the brief's five areas.

Run from the project root:  python notebooks/02_report_analysis.py
(run_all.py runs it after the audit.)

Writes figures to docs/figures/ (each with the synthetic-data footer) and
appends every number to data/processed/headline_numbers.csv (rows tagged "R<area>: ...").
Averages are unweighted means of region rows unless stated. Official data only.
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "model"))
from load_data import FIGURES_DIR, PROCESSED_DIR, load_official  # noqa: E402

FIG = FIGURES_DIR
FIG.mkdir(parents=True, exist_ok=True)
HN = PROCESSED_DIR / "headline_numbers.csv"
FOOTER = "Source: 10Alytics synthetic dataset (fictional regions). Not real health-system data."
PHASES = ["Pre-Pandemic", "Acute Pandemic", "Recovery", "Post-Pandemic"]
TEAL, CORAL, BLUE, GOLD, GREY = "#167d78", "#e47c66", "#4b87a5", "#d6a940", "#8a989c"

t = load_official()
country, date, hs, perf, wf = (t[k] for k in ["country", "date", "health_system", "health_performance", "workforce"])
P = perf.merge(date[["date_id", "year", "quarter", "year_quarter", "pandemic_phase"]], on="date_id") \
        .merge(country[["country_id", "country_name", "who_region", "income_group", "is_eu_member"]], on="country_id")
W = wf.merge(country[["country_id", "country_name", "income_group", "is_eu_member"]], on="country_id")
rows: list[dict] = []


def rec(area, metric, value, unit, table, filter_, method):
    rows.append(dict(metric=f"R{area}: {metric}", value=value, unit=unit, table=table, filter=filter_,
                     method=method, plan_value=""))
    print(f"  R{area} {metric}: {value} {unit}")


def save(fig, name):
    fig.text(0.01, 0.01, FOOTER, fontsize=7, color="#555")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(FIG / name, dpi=150)
    plt.close(fig)


def r1(x, d=1):
    return round(float(x), d)


# ---------------- Area 1: the pandemic shock in acute care ----------------
print("== Area 1")
ph = P.groupby("pandemic_phase")[["icu_occupancy_pct", "ed_4hr_pct", "respiratory_illness_pct", "excess_mortality_per_100k"]].mean().loc[PHASES]
for col, unit in [("icu_occupancy_pct", "%"), ("ed_4hr_pct", "%"), ("respiratory_illness_pct", "%"), ("excess_mortality_per_100k", "per 100k per quarter")]:
    for phase in PHASES:
        rec(1, f"{col} mean, {phase}", r1(ph.loc[phase, col], 2), unit, "health_performance",
            f"pandemic_phase = {phase}", "unweighted mean of region-quarters")
icu_c = P[P.pandemic_phase.isin(["Pre-Pandemic", "Acute Pandemic"])].pivot_table(
    index="country_name", columns="pandemic_phase", values="icu_occupancy_pct", aggfunc="mean")
icu_c["change"] = icu_c["Acute Pandemic"] - icu_c["Pre-Pandemic"]
icu_c = icu_c.sort_values("change")
rec(1, "ICU occupancy change Acute vs Pre, median country", r1(icu_c.change.median()), "points", "health_performance",
    "country means by phase", "Acute minus Pre-Pandemic, median of 32 countries")
rec(1, "ICU occupancy change, largest rise", f"{icu_c.index[-1]} {r1(icu_c.change.iloc[-1])}", "points",
    "health_performance", "country means by phase", "max over countries")
rec(1, "ICU occupancy change, smallest rise", f"{icu_c.index[0]} {r1(icu_c.change.iloc[0])}", "points",
    "health_performance", "country means by phase", "min over countries")
q = P.groupby(["date_id", "year_quarter"]).ed_4hr_pct.mean().reset_index()
low = q.loc[q.ed_4hr_pct.idxmin()]
rec(1, "ED 4-hour share, lowest quarter", f"{r1(low.ed_4hr_pct)} ({low.year_quarter})", "%", "health_performance",
    "all regions, each quarter", "min over quarters of the all-region mean")
resp_q = P.groupby(["date_id", "year_quarter"]).respiratory_illness_pct.mean().reset_index()
pre_resp = P[P.pandemic_phase == "Pre-Pandemic"].respiratory_illness_pct.mean()
peak_resp = resp_q.loc[resp_q.respiratory_illness_pct.idxmax()]
rec(1, "respiratory illness, peak quarter", f"{r1(peak_resp.respiratory_illness_pct, 2)} ({peak_resp.year_quarter})", "%",
    "health_performance", "all regions, each quarter", "max over quarters of the all-region mean")
after_peak = resp_q[resp_q.date_id > peak_resp.date_id]
back = after_peak[after_peak.respiratory_illness_pct <= pre_resp * 1.02]
rec(1, "respiratory illness, first quarter back within 2% of pre-pandemic mean",
    back.iloc[0].year_quarter if len(back) else "not by 2024 Q4", "", "health_performance",
    f"pre-pandemic mean {pre_resp:.2f}%", "first quarter after the peak with all-region mean <= 1.02 x pre-pandemic mean")
ed_c = P.pivot_table(index="country_name", columns="pandemic_phase", values="ed_4hr_pct", aggfunc="mean")
ed_c["drop_to_worst"] = ed_c[["Acute Pandemic", "Recovery"]].min(axis=1) - ed_c["Pre-Pandemic"]
ed_c["post_vs_pre"] = ed_c["Post-Pandemic"] - ed_c["Pre-Pandemic"]
fell = ed_c.drop_to_worst.idxmin()
rec(1, "ED share, country that fell most (worst of Acute/Recovery vs Pre)", f"{fell} {r1(ed_c.loc[fell, 'drop_to_worst'])}",
    "points", "health_performance", "country means by phase", "min over countries")
rec(1, "ED share, countries back at or above pre-pandemic level in Post-Pandemic phase",
    int((ed_c.post_vs_pre >= 0).sum()), "of 32 countries", "health_performance", "country means by phase", "count post_vs_pre >= 0")
best = ed_c.post_vs_pre.idxmax()
rec(1, "ED share, closest to pre-pandemic level (Post minus Pre)", f"{best} {r1(ed_c.loc[best, 'post_vs_pre'])}", "points",
    "health_performance", "country means by phase", "max over countries")

fig, ax = plt.subplots(1, 2, figsize=(11, 4))
xq = np.arange(len(q))
ax[0].plot(xq, q.ed_4hr_pct, color=TEAL, lw=2)
ax[0].axvspan(9, 14, color="#eef1ec")
ax[0].set_xticks(xq[::4]); ax[0].set_xticklabels(q.year_quarter[::4], fontsize=8)
ax[0].set_title("ED patients seen within 4 hours, % (all regions)"); ax[0].annotate(f"Lowest: {low.year_quarter}", (low.date_id - 1, low.ed_4hr_pct), fontsize=8)
ax[1].plot(xq, resp_q.respiratory_illness_pct, color=CORAL, lw=2)
ax[1].axhline(pre_resp, color=GREY, ls="--", lw=1); ax[1].axvspan(9, 14, color="#eef1ec")
ax[1].set_xticks(xq[::4]); ax[1].set_xticklabels(q.year_quarter[::4], fontsize=8)
ax[1].set_title("Respiratory illness consultations, % (dashed: pre-pandemic mean)")
save(fig, "area1_ed_respiratory.png")
fig, ax = plt.subplots(figsize=(8, 7))
ax.barh(icu_c.index, icu_c.change, color=TEAL)
ax.set_xlabel("ICU occupancy, Acute minus Pre-Pandemic (percentage points)"); ax.set_title("ICU occupancy rise by country")
ax.tick_params(axis="y", labelsize=8)
save(fig, "area1_icu_by_country.png")

# ---------------- Area 2: elective backlog ----------------
print("== Area 2")
cy = P.groupby(["country_name", "year"]).elective_wait_weeks.mean().unstack()
chg = (cy[2021] - cy[2019]).sort_values()
med = chg.median()
similar = int(((chg - med).abs() <= 2).sum())
rec(2, "elective wait 2019 (all regions)", r1(P[P.year == 2019].elective_wait_weeks.mean()), "weeks", "health_performance", "year = 2019", "unweighted mean of region-quarters")
rec(2, "elective wait 2021 (all regions)", r1(P[P.year == 2021].elective_wait_weeks.mean()), "weeks", "health_performance", "year = 2021", "unweighted mean of region-quarters")
rec(2, "elective wait change 2019 to 2021, median country", r1(med), "weeks", "health_performance", "country means, 2021 minus 2019", "median of 32")
rec(2, "countries within 2 weeks of the median change", similar, "of 32 countries", "health_performance", "country means, 2021 minus 2019", "count |change - median| <= 2 weeks")
rec(2, "largest 2019 to 2021 rise", f"{chg.index[-1]} {r1(chg.iloc[-1])}", "weeks", "health_performance", "country means", "max")
nordic = ["Sweden", "Norway", "Denmark", "Finland", "Germany"]
nq = P[P.country_name.isin(nordic) & (P.year >= 2021)].groupby(["country_name", "date_id", "year_quarter"]).elective_wait_weeks.mean().reset_index()
for c in nordic:
    sub = nq[nq.country_name == c]
    base = cy.loc[c, 2019]
    back_q = sub[sub.elective_wait_weeks <= base + 0.5]
    rec(2, f"{c}: first quarter from 2021 within 0.5 weeks of its 2019 mean",
        back_q.iloc[0].year_quarter if len(back_q) else "not by 2024 Q4", "", "health_performance",
        f"country = {c}; 2019 mean {base:.1f} weeks", "first quarter, 2021 onwards, with mean <= 2019 mean + 0.5")
eu = P[P.is_eu_member].groupby("year").elective_wait_weeks.mean()
uk = P[P.country_name == "United Kingdom"].groupby("year").elective_wait_weeks.mean()
for y in [2019, 2021, 2024]:
    rec(2, f"elective wait {y}: UK vs EU-member mean", f"{r1(uk[y])} vs {r1(eu[y])}", "weeks", "health_performance",
        f"year = {y}; EU = 10 is_eu_member countries", "unweighted mean of region-quarters")
fig, ax = plt.subplots(1, 2, figsize=(11, 4))
for c, col in zip(nordic, [TEAL, BLUE, CORAL, GOLD, GREY]):
    s = nq[nq.country_name == c]
    ax[0].plot(range(len(s)), s.elective_wait_weeks, color=col, lw=2, label=c)
labels = nq[nq.country_name == nordic[0]].year_quarter.tolist()
ax[0].set_xticks(range(0, len(labels), 4)); ax[0].set_xticklabels(labels[::4], fontsize=8)
ax[0].set_title("Elective wait (weeks), 2021 onwards"); ax[0].legend(fontsize=8)
ax[1].plot(uk.index, uk.values, color=CORAL, lw=2, marker="o", label="United Kingdom")
ax[1].plot(eu.index, eu.values, color=TEAL, lw=2, marker="o", label="EU-member mean")
ax[1].set_title("Elective wait (weeks): UK vs EU members"); ax[1].legend(fontsize=8)
save(fig, "area2_elective.png")

# ---------------- Area 3: health spending ----------------
print("== Area 3")
sp_eu = P[P.is_eu_member].groupby("year").health_spend_per_capita_usd.mean()
sp_uk = P[P.country_name == "United Kingdom"].groupby("year").health_spend_per_capita_usd.mean()
rec(3, "health spend per person, whole period: UK vs EU-member mean",
    f"{int(round(P[P.country_name == 'United Kingdom'].health_spend_per_capita_usd.mean()))} vs {int(round(P[P.is_eu_member].health_spend_per_capita_usd.mean()))}",
    "USD per person per year", "health_performance", "2018-2024; EU = 10 is_eu_member countries", "unweighted mean of region-quarters")
for y in [2018, 2021, 2024]:
    rec(3, f"health spend per person {y}: UK vs EU-member mean", f"{int(round(sp_uk[y]))} vs {int(round(sp_eu[y]))}",
        "USD per person per year", "health_performance", f"year = {y}", "unweighted mean of region-quarters")
uk_rank = P.groupby(["country_name"]).health_spend_per_capita_usd.mean().rank(ascending=False).loc["United Kingdom"]
rec(3, "UK rank for spend per person, whole period", int(uk_rank), "of 32 countries", "health_performance", "2018-2024", "rank of country means")
cs = P.pivot_table(index="country_name", columns="pandemic_phase", values=["health_spend_per_capita_usd", "elective_wait_weeks"], aggfunc="mean")
d_spend = (cs[("health_spend_per_capita_usd", "Post-Pandemic")] / cs[("health_spend_per_capita_usd", "Pre-Pandemic")] - 1) * 100
d_wait = cs[("elective_wait_weeks", "Post-Pandemic")] - cs[("elective_wait_weeks", "Pre-Pandemic")]
r_sw = float(np.corrcoef(d_spend, d_wait)[0, 1])
rec(3, "corr(% change in spend, change in elective wait), Post vs Pre", r1(r_sw, 2), "Pearson r", "health_performance",
    "32 country means by phase", "Pearson across 32 countries (replaces the plan's unverified figure)")
fig, ax = plt.subplots(1, 2, figsize=(11, 4))
ax[0].plot(sp_uk.index, sp_uk.values, color=CORAL, lw=2, marker="o", label="United Kingdom")
ax[0].plot(sp_eu.index, sp_eu.values, color=TEAL, lw=2, marker="o", label="EU-member mean")
ax[0].set_title("Health spend per person (USD per year)"); ax[0].legend(fontsize=8)
ax[1].scatter(d_spend, d_wait, color=BLUE)
for n in ["United Kingdom", "France", "Germany", "Norway"]:
    ax[1].annotate(n, (d_spend[n], d_wait[n]), fontsize=7)
ax[1].set_xlabel("Change in spend per person, Post vs Pre (%)"); ax[1].set_ylabel("Change in elective wait (weeks)")
ax[1].set_title(f"Spend change vs wait change, 32 countries (r = {r_sw:.2f})")
save(fig, "area3_spending.png")

# ---------------- Area 4: workforce under strain ----------------
print("== Area 4")
vac_eu = W[W.is_eu_member].groupby("survey_year").vacancy_rate_pct.mean()
vac_uk = W[W.country_name == "United Kingdom"].groupby("survey_year").vacancy_rate_pct.mean()
for y in [2018, 2022, 2024]:
    rec(4, f"vacancy rate {y}: UK vs EU-member mean", f"{r1(vac_uk[y])} vs {r1(vac_eu[y])}", "%", "workforce",
        f"survey_year = {y}", "unweighted mean of regions")
bo = W.groupby(["country_name", "survey_year"]).burnout_index.mean().unstack()
hi = W[(W.income_group == "High income") & (W.country_name != "United Kingdom")].groupby("survey_year").burnout_index.mean()
rec(4, "burnout change 2022 to 2024: UK", r1(bo.loc["United Kingdom", 2024] - bo.loc["United Kingdom", 2022]), "points",
    "workforce", "United Kingdom", "2024 minus 2022, mean of regions")
rec(4, "burnout change 2022 to 2024: other high-income countries", r1(hi[2024] - hi[2022]), "points", "workforce",
    "18 high-income countries excluding the UK", "2024 minus 2022, mean of their regions")
fig, ax = plt.subplots(1, 2, figsize=(11, 4))
ax[0].scatter(W.vacancy_rate_pct, W.burnout_index, s=6, color=TEAL, alpha=.4)
ax[0].set_xlabel("Vacancy rate (%)"); ax[0].set_ylabel("Burnout index")
ax[0].set_title(f"Vacancy vs burnout, 1,484 region-years (r = {W.vacancy_rate_pct.corr(W.burnout_index):.2f})")
ax[1].plot(vac_uk.index, vac_uk.values, color=CORAL, lw=2, marker="o", label="United Kingdom")
ax[1].plot(vac_eu.index, vac_eu.values, color=TEAL, lw=2, marker="o", label="EU-member mean")
ax[1].set_title("Vacancy rate (%): UK vs EU members"); ax[1].legend(fontsize=8)
save(fig, "area4_workforce.png")

# ---------------- Area 5: long-running disease trends ----------------
print("== Area 5")
fig, ax = plt.subplots(1, 3, figsize=(13, 4))
for i, (col, title, grp) in enumerate([("cardiovascular_prevalence_pct", "Recorded cardiovascular disease (%)", "who_region"),
                                       ("diabetes_prevalence_pct", "Diabetes, age-adjusted (%)", "who_region"),
                                       ("cancer_incidence_per_100k", "Recorded cancer incidence (per 100k)", "income_group")]):
    g = P.groupby([grp, "year"])[col].mean().unstack()
    for name, s in g.iterrows():
        ax[i].plot(s.index, s.values, lw=1.8, label=name.replace(" Region", "").replace("Region of the ", ""))
        rec(5, f"{col} 2018 to 2024, {name}", f"{r1(s[2018], 2)} to {r1(s[2024], 2)}", "% or per 100k",
            "health_performance", f"{grp} = {name}", "unweighted mean of region-quarters by year")
    ax[i].set_title(title, fontsize=10); ax[i].legend(fontsize=6)
save(fig, "area5_disease_trends.png")
ra = P.groupby("pandemic_phase").readmission_30d_pct.mean().loc[PHASES]
for phase in PHASES:
    rec(5, f"30-day readmission, {phase}", r1(ra[phase], 2), "%", "health_performance", f"pandemic_phase = {phase}", "unweighted mean of region-quarters")

# ---------------- write ----------------
hn = pd.read_csv(HN)
hn = hn[~hn.metric.astype(str).str.match(r"^R\d: ")]
pd.concat([hn, pd.DataFrame(rows)], ignore_index=True).to_csv(HN, index=False)
print(f"Appended {len(rows)} report rows to data/processed/headline_numbers.csv; figures in docs/figures/")
