# Supplementary data (FABRICATED): provenance and assumptions

**Every file here is simulated by the project team. None of it comes from the official 10Alytics dataset or from any real source.** Each row carries `data_provenance = SIMULATED_SUPPLEMENTARY`. Keep these files separate from the official tables, and disclose them wherever results use them.

**Built-in relationships.** Several columns were generated from the official `burnout_index` and `vacancy_rate_pct` using the equations below. An analysis will therefore "find" these links because they were put there. Present them as scenario assumptions, never as discovered evidence. Reproducible with seed 2026 (`gen.py`).

## workforce_extension.csv (1,484 rows, keyed by workforce_id)
Let b = burnout_index − 64, v = vacancy_rate_pct − 8, noise ~ Normal(0, σ).
| Column | Equation (then clipped to the range shown) |
|---|---|
| ai_tool_adoption_pct | income base (4 / 2 / 1 / 0.4 for high / upper-mid / lower-mid / low) × (year − 2017)^1.2 ÷ 2.2 × lognormal noise; 0 to 45 |
| admin_time_pct | 32 + 0.15·b − 0.06·ai_tool_adoption_pct + noise(1.5); 15 to 50. **The −0.06 AI effect is an assumption, not an estimate.** |
| turnover_rate_pct | 8 + 0.30·b + 0.5·v + noise(1.2); 2 to 35 |
| sickness_absence_pct | 3.5 + 0.05·b + noise(0.4); 1 to 10 |
| agency_spend_share_pct | 4 + 0.8·v + noise(1); 0 to 30 |
| overtime_hours_per_fte_month | 10 + 0.45·b + 0.6·v + noise(2); 0 to 50 |

## country_workforce_economics.csv (32 rows)
Illustrative round numbers, not sourced. Doctor salary = income-group base (135k / 48k / 22k / 9k USD) × assumed country multiplier × lognormal(0, 0.15). Nurse salary ≈ 0.38 × doctor. Recruitment cost = 25% (doctor) or 20% (nurse) of salary. Graduates per 100k = income-group base (11 / 8 / 4.5 / 1.2) × lognormal(0, 0.25). Training cost = 250,000 × (doctor salary ÷ 135,000)^0.6. **Replace with cited public figures before using any dollar result.**

## international_recruit_flows.csv
For each destination, the top 6 source countries of equal or lower income, weighted by √population (×0.4 if same income group) with random noise, take 75% of internationally trained doctors in total; the rest is "Other / unspecified". Each source's implied outflow is capped at 12% of its doctor stock (an arbitrary assumption). Shares sum to 100 per destination. **Illustrative only: real bilateral flows differ.**
