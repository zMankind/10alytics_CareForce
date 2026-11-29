"""Rebuild dashboard/data.js from the CSVs.

Run from the project root:  python3 dashboard/build_data.py

Official tables keep only the columns the page uses, with values copied
exactly as text from the CSV (this keeps the file small for phones).
Only one simulated table is included, recruitmentFlows, because the
recruitment section shows it with a SIMULATED_SUPPLEMENTARY label. The other
simulated tables are not used by the page, so they are left out.
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = {
    "countries": "country.csv",
    "dates": "date.csv",
    "systems": "health_system.csv",
    "performance": "fact_health_performance.csv",
    "workforce": "workforce.csv",
}
SIMULATED = {"recruitmentFlows": "international_recruit_flows.csv"}
# Columns the page reads. Tables not listed keep all their columns.
KEEP = {
    "performance": ["perf_id", "system_id", "country_id", "date_id", "ed_4hr_pct", "elective_wait_weeks"],
}


def read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


data = {}
for k, f in OFFICIAL.items():
    rows = read(ROOT / "data" / "official" / f)
    if k in KEEP:
        rows = [{c: r[c] for c in KEEP[k]} for r in rows]
    data[k] = rows
for k, f in SIMULATED.items():
    rows = read(ROOT / "data" / "simulated" / f)
    assert all(r["data_provenance"] == "SIMULATED_SUPPLEMENTARY" for r in rows), f
    data[k] = rows
for k in OFFICIAL:
    assert "data_provenance" not in data[k][0], f"{k} must be official data only"

out = ROOT / "dashboard" / "data.js"
out.write_text("window.CAREFORCE_DATA = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n",
               encoding="utf-8")
print(f"Wrote {out} ({out.stat().st_size / 1e6:.2f} MB): " + ", ".join(f"{k} {len(v)}" for k, v in data.items()))
