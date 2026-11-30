"""Rebuild everything: audit -> panel -> strain -> recruitment -> simulator -> models -> export -> Ask CareForce answers.

Run from the project root:  python run_all.py
Stops on the first error. Seed 2026 throughout.
"""
import runpy
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "model"))


def step(name, fn):
    t0 = time.time()
    print(f"\n=== {name}")
    out = fn()
    print(f"--- {name} done in {time.time() - t0:.0f}s")
    return out


def main():
    step("1. data audit -> data/processed/headline_numbers.csv", lambda: runpy.run_path(str(ROOT / "notebooks" / "01_data_audit.py"), run_name="__main__"))
    report = ROOT / "notebooks" / "02_report_analysis.py"
    if report.exists():  # report numbers are appended to headline_numbers.csv before export
        step("2. report analysis -> docs/figures, headline_numbers.csv", lambda: runpy.run_path(str(report), run_name="__main__"))

    import export
    import features
    import models
    import recruitment
    import simulator
    import strain

    panel = step("3. region-year panel", features.main)
    s_regions, s_country, s_meta = step("4. strain index", lambda: strain.main(panel))
    flags, rec_meta = step("5. recruitment flags", lambda: recruitment.main(panel))
    sim, slopes, slope_rows = step("6. simulator + bootstrap", lambda: simulator.main(panel))
    summary, folds, gate, expl = step("7. models + validation + explainability", lambda: models.main(panel))
    step("8. export", lambda: export.write(export.build(panel, s_regions, s_country, s_meta, summary, gate, expl,
                                                       sim, slopes, slope_rows, flags, rec_meta)))
    offline = ROOT / "agent" / "build_offline.py"
    if offline.exists():  # Ask CareForce preset answers refresh whenever the data does
        step("9. Ask CareForce offline answers -> dashboard/ask_offline.js",
             lambda: runpy.run_path(str(offline), run_name="__main__"))
    print("\nAll steps finished.")


if __name__ == "__main__":
    main()
