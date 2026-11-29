"""Scenario simulator (Module 3).

Lever: reduce each region's 2024 vacancy rate by d points (0 to 5, step 0.5),
floored at 0.5%.

Within-country slopes (two-way fixed effects, country and year):
  beta_b: burnout ~ vacancy + C(country) + C(t)                (same survey year, 1,484 rows)
  beta_e: ed_next ~ vacancy + C(country) + C(t)                (reduced form, next calendar year, 1,272 rows)
  beta_e_with_burnout: ed_next ~ vacancy + burnout + C(country) + C(t)   (method notes only)
Changes at step d: d_burnout = -d * beta_b, d_ed = -d * beta_e. These are
associations in our model, not causal effects.

Bands: cluster bootstrap, 1,000 draws, resampling whole countries with
replacement (duplicates get distinct ids), refitting both regressions, and
keeping the 10th and 90th percentiles of each slope. Seed 2026.

Posts to fill (funded posts held constant):
  filled F = (doctors + nurses per 1,000) x population_thousands   (people)
  funded P = F / (1 - v)
  vacant now = P x v
  posts to fill at d = P x (v - v_new), v_new = max(v - d/100, 0.005)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from load_data import PROCESSED_DIR

OUT = PROCESSED_DIR
SEED = 2026
N_BOOT = 1000
STEPS = [x / 2 for x in range(11)]
YEAR = 2024
FLOOR = 0.005


def fe_slope(df: pd.DataFrame, y: str, xs: list[str], cluster: str = "country_id") -> np.ndarray:
    """OLS with cluster and year dummies via least squares; returns coefficients of xs."""
    d = pd.get_dummies(df[cluster].astype(str), drop_first=True, dtype=float)
    tt = pd.get_dummies(df["t"].astype(str), prefix="t", drop_first=True, dtype=float)
    X = np.column_stack([np.ones(len(df)), df[xs].to_numpy(float), d.to_numpy(), tt.to_numpy()])
    coef, *_ = np.linalg.lstsq(X, df[y].to_numpy(float), rcond=None)
    return coef[1:1 + len(xs)]


def clustered(formula: str, df: pd.DataFrame):
    return smf.ols(formula, data=df).fit(cov_type="cluster", cov_kwds={"groups": df["country_id"]})


def slope_row(res, term: str, label: str) -> dict:
    ci = res.conf_int().loc[term]
    return {"model": label, "term": term, "coef": float(res.params[term]), "se": float(res.bse[term]),
            "ci_low": float(ci[0]), "ci_high": float(ci[1]), "n": int(res.nobs), "se_type": "clustered by country"}


def bootstrap(panel: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(SEED)
    countries = panel.country_id.unique()
    groups = {c: panel[panel.country_id == c] for c in countries}
    bb, be = [], []
    for _ in range(N_BOOT):
        draw = rng.choice(countries, size=len(countries), replace=True)
        df = pd.concat([groups[c].assign(boot_id=i) for i, c in enumerate(draw)], ignore_index=True)
        bb.append(fe_slope(df, "burnout", ["vacancy"], cluster="boot_id")[0])
        m = df[df.has_target]
        be.append(fe_slope(m, "ed_next", ["vacancy"], cluster="boot_id")[0])
    return np.array(bb), np.array(be)


def posts_table(panel: pd.DataFrame, slopes: dict) -> pd.DataFrame:
    p = panel[panel.t == YEAR].copy()
    p["v_now"] = p.vacancy / 100
    p["filled"] = p.staff * p.population_thousands
    p["funded"] = p.filled / (1 - p.v_now)
    p["vacant_now"] = p.funded * p.v_now
    rows = []
    b, e = slopes["beta_b"], slopes["beta_e"]
    for _, r in p.iterrows():
        for d in STEPS:
            v_new = max(r.v_now - d / 100, FLOOR)
            dd = (r.v_now - v_new) * 100  # actual reduction in points after the floor
            b_vals = sorted([-dd * b["p10"], -dd * b["p90"]])
            e_vals = sorted([-dd * e["p10"], -dd * e["p90"]])
            rows.append({"system_id": r.system_id, "country_id": r.country_id, "d": d, "d_applied": round(dd, 4),
                         "v_now": round(r.v_now * 100, 3), "v_new": round(v_new * 100, 3),
                         "vacant_now": r.vacant_now, "posts_to_fill": r.funded * (r.v_now - v_new),
                         "d_burnout": -dd * b["est"], "d_burnout_p10": b_vals[0], "d_burnout_p90": b_vals[1],
                         "d_ed": -dd * e["est"], "d_ed_p10": e_vals[0], "d_ed_p90": e_vals[1]})
    return pd.DataFrame(rows)


def main(panel: pd.DataFrame | None = None):
    if panel is None:
        panel = pd.read_csv(OUT / "panel.csv")
    m = panel[panel.has_target]
    rb = clustered("burnout ~ vacancy + C(country_id) + C(t)", panel)
    re_ = clustered("ed_next ~ vacancy + C(country_id) + C(t)", m)
    rew = clustered("ed_next ~ vacancy + burnout + C(country_id) + C(t)", m)
    pooled = smf.ols("burnout ~ vacancy", data=panel).fit()
    bb, be = bootstrap(panel)
    slopes = {
        "beta_b": {"est": float(rb.params["vacancy"]), "p10": float(np.percentile(bb, 10)), "p90": float(np.percentile(bb, 90)),
                   "meaning": "Burnout index points per 1 point of vacancy rate, same survey year, within countries"},
        "beta_e": {"est": float(re_.params["vacancy"]), "p10": float(np.percentile(be, 10)), "p90": float(np.percentile(be, 90)),
                   "meaning": "ED 4-hour share (percentage points) the following calendar year per 1 point of vacancy rate, within countries"},
        "beta_e_with_burnout": {"vacancy": float(rew.params["vacancy"]), "burnout": float(rew.params["burnout"])},
        "pooled_burnout_slope": float(pooled.params["vacancy"]),
        "n_boot": N_BOOT, "seed": SEED,
        "band_meaning": "80% of country-resampled estimates fall in this range (10th to 90th percentile).",
    }
    slope_rows = [slope_row(rb, "vacancy", "burnout ~ vacancy + country + year FE"),
                  slope_row(re_, "vacancy", "ed_next ~ vacancy + country + year FE"),
                  slope_row(rew, "vacancy", "ed_next ~ vacancy + burnout + country + year FE"),
                  slope_row(rew, "burnout", "ed_next ~ vacancy + burnout + country + year FE")]
    sim = posts_table(panel, slopes)
    sim.to_csv(OUT / "simulator.csv", index=False)
    pd.DataFrame(slope_rows).to_csv(OUT / "simulator_slopes.csv", index=False)
    total = sim[sim.d == 0].vacant_now.sum()
    print(f"simulator: beta_b = {slopes['beta_b']['est']:.3f} (p10 {slopes['beta_b']['p10']:.3f}, p90 {slopes['beta_b']['p90']:.3f}); "
          f"pooled slope = {slopes['pooled_burnout_slope']:.3f} (plan said 1.17)")
    print(f"  beta_e = {slopes['beta_e']['est']:.3f} (p10 {slopes['beta_e']['p10']:.3f}, p90 {slopes['beta_e']['p90']:.3f}); "
          f"2024 vacant posts total = {total:,.0f}")
    return sim, slopes, slope_rows


if __name__ == "__main__":
    main()
