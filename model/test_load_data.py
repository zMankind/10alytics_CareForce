"""Run with:  python3 -m pytest model/  (from the project root)"""
import pytest

from load_data import SimulatedDataError, assert_official, join_simulated, load_official, load_simulated


def test_official_tables_have_expected_rows():
    t = load_official()
    assert {k: len(v) for k, v in t.items()} == {
        "country": 32, "date": 28, "health_system": 212, "health_performance": 5936, "workforce": 1484}


def test_simulated_rows_are_all_tagged():
    for df in load_simulated().values():
        assert (df["data_provenance"] == "SIMULATED_SUPPLEMENTARY").all()


def test_join_requires_acknowledgement():
    wf = load_official()["workforce"]
    ext = load_simulated()["workforce_extension"][["workforce_id", "admin_time_pct", "data_provenance"]]
    with pytest.raises(SimulatedDataError):
        join_simulated(wf, ext, on="workforce_id")


def test_joined_table_is_rejected_as_official():
    wf = load_official()["workforce"]
    ext = load_simulated()["workforce_extension"][["workforce_id", "admin_time_pct", "data_provenance"]]
    joined = join_simulated(wf, ext, on="workforce_id", acknowledge_simulated=True)
    assert len(joined) == len(wf)
    with pytest.raises(SimulatedDataError):
        assert_official(joined, "joined")
