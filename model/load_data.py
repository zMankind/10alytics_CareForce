"""Load the official and simulated tables, and keep them apart.

Official data: data/official (10Alytics dataset).
Simulated data: data/simulated (made by our team, every row marked
SIMULATED_SUPPLEMENTARY).

Analysis code that reports findings should use load_official() only. Simulated
columns may be joined in for scenario assumptions only, through
join_simulated(), which requires an explicit acknowledgement.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_DIR = ROOT / "data" / "official"
SIMULATED_DIR = ROOT / "data" / "simulated"
PROCESSED_DIR = ROOT / "data" / "processed"  # everything the pipeline generates
FIGURES_DIR = ROOT / "docs" / "figures"        # charts for the report and deck
SIMULATED_TAG = "SIMULATED_SUPPLEMENTARY"

OFFICIAL_FILES = {
    "country": "country.csv",
    "date": "date.csv",
    "health_system": "health_system.csv",
    "health_performance": "fact_health_performance.csv",
    "workforce": "workforce.csv",
}
SIMULATED_FILES = {
    "workforce_extension": "workforce_extension.csv",
    "country_workforce_economics": "country_workforce_economics.csv",
    "international_recruit_flows": "international_recruit_flows.csv",
}


class SimulatedDataError(RuntimeError):
    """Raised when simulated data reaches code that expects official data only."""


def assert_official(df: pd.DataFrame, name: str = "table") -> pd.DataFrame:
    """Fail if a table carries any simulated data."""
    if "data_provenance" in df.columns:
        raise SimulatedDataError(
            f"{name} contains a data_provenance column, so it includes simulated "
            "data. Use join_simulated(..., acknowledge_simulated=True) for "
            "scenario work, never for reported findings."
        )
    return df


def load_official() -> dict[str, pd.DataFrame]:
    """Return the five official tables, checked to contain no simulated data."""
    tables = {}
    for name, file in OFFICIAL_FILES.items():
        df = pd.read_csv(OFFICIAL_DIR / file, encoding="utf-8-sig")
        tables[name] = assert_official(df, name)
    return tables


def load_simulated() -> dict[str, pd.DataFrame]:
    """Return the three simulated tables, checked to be tagged on every row."""
    tables = {}
    for name, file in SIMULATED_FILES.items():
        df = pd.read_csv(SIMULATED_DIR / file, encoding="utf-8-sig")
        if "data_provenance" not in df.columns or not (df["data_provenance"] == SIMULATED_TAG).all():
            raise SimulatedDataError(f"{name}: not every row is tagged {SIMULATED_TAG}")
        tables[name] = df
    return tables


def join_simulated(official: pd.DataFrame, simulated: pd.DataFrame, on: str | list[str],
                   *, acknowledge_simulated: bool = False) -> pd.DataFrame:
    """Join a simulated table onto an official one, for scenario assumptions only.

    The result keeps the data_provenance column, so assert_official() will
    reject it if it ever reaches code that reports findings.
    """
    if not acknowledge_simulated:
        raise SimulatedDataError(
            "Joining simulated data needs acknowledge_simulated=True. Results "
            "using it must be disclosed as SIMULATED_SUPPLEMENTARY."
        )
    return official.merge(simulated, on=on, how="left", validate="many_to_one")
