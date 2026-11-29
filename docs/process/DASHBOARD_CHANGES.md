# Dashboard changes, 29 Nov 2026

Starting point: the dashboard in `HCK.zip`. `HCK.zip` itself was not changed. The updated dashboard is in `dashboard/`. (This log predates Part 2: `data.js` and `build_data.py` were later replaced by `model_outputs.js`, written by `model/export.py`.)

Every number was checked against the official CSVs with an independent Python calculation. The page loads with no JavaScript errors in headless Chrome for: all countries, United Kingdom 2018, India 2022, Malawi 2024, and an invalid link (which falls back to all countries).

## Bugs fixed

| Bug | Effect before | Fix |
|---|---|---|
| Posts-to-fill formula held filled staff constant and shrank funded posts | UK, 5% target: showed 85,570; correct is 81,291 | Per region: funded posts = filled ÷ (1 − v); posts to fill = funded × (v − target), at least 0. Funded posts held constant |
| Regions below the target cancelled out regions above it | All countries, 8% target: showed 470,837; region-by-region total is 636,314 | Sum region by region, each floored at 0 |
| Fixed chart axes (ED 55–90, waits 5–25, vacancy 4–13) | Lines ran off the chart for 6 countries (ED), 2 (waits) and 9 (vacancy), e.g. France's 31.4-week wait in 2021 | Axes widen to fit the data |
| Year selector changed only workforce numbers | ED, elective-wait KPIs and the country table stayed on 2024 while labelled with the chosen year | Everything follows the selected year |
| Country rank showed "01" when one country was selected | Wrong rank | Rank comes from all 32 countries |
| "Baseline" label printed a stray decimal ("…open posts" with ".0") | Formatting | Now shows the weighted rate, the mean of regions, and whole open posts |
| Readout text hard-coded ("peaked in 2022", "remain above 2018 levels", r = 0.58) | Wrong if the data or scope changed | Computed from the data for the selected scope |

## Added (official data only, nothing from Part 2)

- **Regions with the most posts to fill:** the top 5 regions for the selected scope, with the assumptions written out next to the calculator.
- **Official recruitment measure:** share of doctors trained abroad (`international_recruit_pct`) for the top 8 countries, plus the selected country with its rank. Before, the recruitment section showed only simulated data, so it would be empty if the rules forbid simulated data.
- **"What this data can and can't show" panel:** linked from the navigation and from a fixed bar at the bottom ("Synthetic data. Associations, not proven causes."). Every statement in it comes from the data dictionary or the Part 1 audit.
- **Synthetic-data footer on every chart and table.** The brief requires this.
- **Shareable links:** `index.html?country=GBR&year=2022`, using ISO3 codes. Useful for the demo and the backup video.
- **Navigation:** the current section is highlighted as you scroll.

## Readability and size

- Body text is 14 px and the smallest labels are 12 px. Before, most text was 9–11 px.
- The vacancy and burnout charts are stacked so their axes can be read.
- On phones, KPI labels wrap instead of being cut off, and axis numbers are larger. Checked at 390 px wide, with no sideways scrolling.
- `data.js` went from 3.7 MB to 1.1 MB. It now keeps only the columns the page uses (values unchanged) and drops two simulated tables the page never used. Rebuild it with `python3 dashboard/build_data.py`.
- Printing hides the fixed bar and the navigation.

## Not done (waiting for Part 2: model_outputs.json)

- Strain index and strain radar (Module 1)
- Burnout and ED change with uncertainty bands on the slider (Module 3)
- SHAP explanations and the model card (Module 2)
- Recruitment flags for dependent or vulnerable countries (Module 4)
- Action brief (Module 5)

## Open points for the team

- The simulated source-country chart stays in, labelled. Remove it if the organisers forbid supplementary data.
- The posts-to-fill vacancy rate is applied to doctors and nurses only, but the survey covers all funded clinical posts. This is stated on the page. Keep it in the method notes.
