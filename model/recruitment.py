"""Ethical-recruitment lens (Module 4). Country level only.

dependent:  2024 country mean international_recruit_pct in the top quartile of the 32 countries.
vulnerable: 2024 country mean doctors_per_1000 below 1.0.
The dataset has no WHO health workforce support and safeguards list field, so
who_safeguards_list is left empty (TODO: fill only from a verified source).
Flows come from the team's SIMULATED_SUPPLEMENTARY file and are illustrative.
"""
from __future__ import annotations

import pandas as pd

from load_data import PROCESSED_DIR, load_simulated

OUT = PROCESSED_DIR
YEAR = 2024
TXT_DEPENDENT = ("Prioritise domestic training and retention; treat posts to fill as a domestic-pipeline target; "
                 "avoid active recruitment from vulnerable systems (WHO Global Code of Practice on the "
                 "International Recruitment of Health Personnel).")
TXT_VULNERABLE = "Exposed to outward recruitment; monitor departures and use bilateral agreements."
TXT_NONE = "No recruitment flag."


def build(panel: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    p = panel[panel.t == YEAR]
    c = (p.groupby(["country_id", "country_name", "iso3", "income_group"])
         [["intl_recruit", "doctors"]].mean().reset_index()
         .rename(columns={"intl_recruit": "intl_recruit_pct", "doctors": "doctors_per_1000"}))
    q75 = c.intl_recruit_pct.quantile(0.75)
    c["dependent"] = c.intl_recruit_pct >= q75
    c["vulnerable"] = c.doctors_per_1000 < 1.0
    c["who_safeguards_list"] = None
    c["recommendation"] = [
        " ".join(x for x in [TXT_DEPENDENT if d else "", TXT_VULNERABLE if v else ""] if x) or TXT_NONE
        for d, v in zip(c.dependent, c.vulnerable)]
    c["year"] = YEAR

    flows = load_simulated()["international_recruit_flows"]
    dep_ids = set(c.loc[c.dependent, "country_id"])
    exposure = (flows[flows.destination_country_id.isin(dep_ids) & (flows.source_country_id != 0)]
                .groupby(["source_country_id", "source_country"])
                .apply(lambda x: [{"destination": d, "share_pct": float(s)} for d, s in
                                  zip(x.destination_country, x.share_of_intl_trained_doctors_pct)], include_groups=False)
                .reset_index(name="dependent_destinations"))
    meta = {"year": YEAR, "dependent_threshold_pct": round(float(q75), 2),
            "dependent_rule": f"Top quartile of 32 countries for share of doctors trained abroad ({YEAR})",
            "vulnerable_rule": f"Below 1.0 doctors per 1,000 ({YEAR})",
            "who_safeguards_list": "Not in the dataset; not used.",
            "exposure": {"provenance": "SIMULATED_SUPPLEMENTARY", "rows": exposure.to_dict("records")}}
    return c, meta


def main(panel: pd.DataFrame | None = None):
    if panel is None:
        panel = pd.read_csv(OUT / "panel.csv")
    flags, meta = build(panel)
    flags.to_csv(OUT / "recruitment_flags.csv", index=False)
    print(f"recruitment: threshold {meta['dependent_threshold_pct']}%; dependent = "
          f"{list(flags[flags.dependent].country_name)}; vulnerable = {list(flags[flags.vulnerable].country_name)}")
    return flags, meta


if __name__ == "__main__":
    main()
