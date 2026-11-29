"""Strain index (Module 1).

Strain per region-year = mean of three percentile ranks (0-100) taken across
all 1,484 region-years: vacancy rate, burnout index, and staff per 1,000
reversed (fewer doctors + nurses = more strain). Higher = more strain.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from load_data import PROCESSED_DIR

OUT = PROCESSED_DIR
CAVEAT = ("Staffing is country-level in this dataset, so regions within a country "
          "differ by vacancies and burnout only.")
METHOD = ("Mean of three percentile ranks (0-100) across all 1,484 region-years: vacancy rate, "
          "burnout index, and doctors + nurses per 1,000 reversed. Equal weights. Higher = more strain.")


def pct_rank(s: pd.Series) -> pd.Series:
    return s.rank(pct=True, method="average") * 100


def build(panel: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    df = panel[["system_id", "country_id", "country_name", "system_name", "income_group", "who_region",
                "population_thousands", "t", "vacancy", "burnout", "staff"]].copy()
    df["p_vacancy"] = pct_rank(df.vacancy)
    df["p_burnout"] = pct_rank(df.burnout)
    df["p_staff_rev"] = pct_rank(-df.staff)
    df["strain"] = df[["p_vacancy", "p_burnout", "p_staff_rev"]].mean(axis=1)

    # Robustness: first principal component of the standardised inputs.
    z = np.column_stack([(x - x.mean()) / x.std(ddof=0) for x in (df.vacancy, df.burnout, -df.staff)])
    _, svals, vt = np.linalg.svd(z, full_matrices=False)
    load = vt[0] * (1 if vt[0].sum() >= 0 else -1)
    df["strain_pca"] = pct_rank(pd.Series(z @ load, index=df.index))
    rho = float(spearmanr(df.strain, df.strain_pca).statistic)
    var_share = float(svals[0] ** 2 / (svals ** 2).sum())

    # Flags.
    df["hotspot_top20"] = df.groupby("t").strain.transform(lambda s: s >= s.quantile(0.8))
    prev = df[["system_id", "t", "strain"]].assign(t=lambda d: d.t + 2).rename(columns={"strain": "strain_t_minus_2"})
    df = df.merge(prev, on=["system_id", "t"], how="left")
    df["rising"] = (df.strain - df.strain_t_minus_2) > 10

    # Country scores (population-weighted, used by the UI; unweighted also exported).
    g = df.groupby(["country_id", "country_name", "income_group", "who_region", "t"])
    country = g.apply(lambda x: pd.Series({
        "strain_weighted": np.average(x.strain, weights=x.population_thousands),
        "strain_unweighted": x.strain.mean(),
    }), include_groups=False).reset_index()
    country["rank"] = country.groupby("t").strain_weighted.rank(ascending=False, method="min").astype(int)
    country["peer_median_income"] = country.groupby(["t", "income_group"]).strain_weighted.transform("median")
    country["peer_median_who"] = country.groupby(["t", "who_region"]).strain_weighted.transform("median")

    summary = {
        "method": METHOD, "caveat": CAVEAT, "weights_used_in_ui": "population-weighted country mean of regions",
        "pca_loadings": {"vacancy": round(float(load[0]), 3), "burnout": round(float(load[1]), 3),
                         "staff_reversed": round(float(load[2]), 3)},
        "pca_variance_share": round(var_share, 3),
        "spearman_equal_vs_pca": round(rho, 3),
        "robustness_note": ("Rankings barely change with PCA weights (Spearman >= 0.95)." if rho >= 0.95 else
                            "Rankings change with PCA weights; the UI shows equal weights and both are exported."),
    }
    return df, country, summary


def main(panel: pd.DataFrame | None = None):
    if panel is None:
        panel = pd.read_csv(OUT / "panel.csv")
    regions, country, summary = build(panel)
    regions.to_csv(OUT / "strain_index.csv", index=False)
    country.to_csv(OUT / "strain_country.csv", index=False)
    top = country[country.t == 2024].nsmallest(5, "rank")[["country_name", "strain_weighted"]].round(1)
    print(f"strain: Spearman equal vs PCA = {summary['spearman_equal_vs_pca']}; PCA loadings {summary['pca_loadings']}; "
          f"hotspot share 2024 = {regions[regions.t == 2024].hotspot_top20.mean():.1%}")
    print("  most strained countries 2024:", top.values.tolist())
    return regions, country, summary


if __name__ == "__main__":
    main()
