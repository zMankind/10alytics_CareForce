# CareForce Twin

10Alytics Global Hackathon 2026, Track 1 (Health). The dataset is synthetic.

```
data/official/    10Alytics dataset and brief (do not edit)
data/simulated/   team-made SIMULATED_SUPPLEMENTARY files (keep separate)
model/            load_data.py (official/simulated guard) + tests
notebooks/        01_data_audit.py (Part 1.5 audit)
dashboard/        static dashboard: open index.html (links: index.html?country=GBR&year=2022)
                  rebuild data.js with: python3 dashboard/build_data.py
docs/             PART1_FOUNDATION.md, ONE_PAGE_BRIEF.md, DASHBOARD_CHANGES.md, headline_numbers.csv, data_audit_output.txt
```

Reproduce the audit: `python3 notebooks/01_data_audit.py`
Run the tests: `python -m pytest model/` (needs pandas and pytest)
