"""Tool tests: no API key or network needed. Run: python -m pytest agent/"""
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_offline  # noqa: E402
import tools as T  # noqa: E402
from guard import check_answer  # noqa: E402


def ok(res):
    assert "error" not in res, res
    assert res.get("source"), res
    return res["values"]


def test_every_tool_returns_values_and_source():
    ok(T.find_place("Kenya"))
    ok(T.get_country("KEN"))
    ok(T.get_region("GBR-R05"))
    ok(T.get_trend("all", "burnout"))
    ok(T.rank("regions"))
    ok(T.simulate_vacancy_cut("KEN", 2))
    ok(T.recruitment_check("MWI"))
    ok(T.explain_prediction("GBR-R05"))
    for topic in T.MODEL_TOPICS:
        ok(T.model_facts(topic))
    ok(T.lookup_headline("burnout 2018"))
    ok(T.query_data("icu", "phase"))
    ok(T.correlate("vacancy", "burnout"))
    ok(T.calculate("1 + 2"))


def test_find_place_typos_and_aliases():
    assert ok(T.find_place("kenia"))[0]["iso3"] == "KEN"
    assert ok(T.find_place("UK"))[0]["iso3"] == "GBR"
    assert ok(T.find_place("GBR-R05"))[0]["code"] == "GBR-R05"
    assert ok(T.find_place("turkey"))[0]["iso3"] == "TUR"


def test_bad_input_returns_error_never_raises():
    for res in (T.get_country("Narnia"), T.get_region("XXX-R99"), T.get_country("KEN", 1999),
                T.rank("planets"), T.simulate_vacancy_cut("KEN", 9), T.query_data("happiness"),
                T.query_data("icu", where="colour=blue"), T.correlate("icu", "nonsense"),
                T.calculate("__import__('os')"), T.model_facts("astrology"), T.get_trend("KEN", "icu")):
        assert "error" in res and "hint" in res


def test_country_figures_match_dashboard_export():
    v = ok(T.get_country("GBR", 2024))
    c = T.COUNTRIES["GBR"]
    assert v["vacancy_rate_pct"] == T.rnd(c["kpis_by_year"]["2024"]["vacancy"])
    assert v["strain_rank"] == 1 and v["strain"] == 74.0


def py_sim_rows(regions, d):
    """Python port of simRows + changes in dashboard/dashboard.js."""
    sim = T.DATA["simulator"]
    rows = [next(x for x in sim["by_region"][str(r["system_id"])] if x["d"] == d) for r in regions]
    posts = sum(x["posts_to_fill"] for x in rows)
    if len(rows) == 1:
        return posts, rows[0]["d_burnout"], rows[0]["d_ed"]
    return posts, -d * sim["beta_b"]["est"], -d * sim["beta_e"]["est"]


def test_simulator_matches_dashboard_slider():
    rnd = random.Random(2026)
    places = list(T.COUNTRIES) + [r["code"] for r in rnd.sample(list(T.REGIONS.values()), 8)] + ["all"]
    for place in places:
        for d in (0.0, 2.0, 5.0):
            v = ok(T.simulate_vacancy_cut(place, d))
            kind, obj, _ = T._place(place)
            regs = (list(T.REGIONS.values()) if kind == "all" else
                    [r for r in T.REGIONS.values() if r["country_id"] == obj["country_id"]] if kind == "country" else [obj])
            posts, b, e = py_sim_rows(regs, d)
            assert v["posts_to_fill"] == T.rnd(posts, 0)
            assert math.isclose(v["burnout_change"], T.rnd(b, 2))
            assert math.isclose(v["ed_change_points"], T.rnd(e, 2))
            if d == 0:
                assert v["posts_to_fill"] == 0


def test_simulator_posts_never_decrease():
    for code in list(T.REGIONS)[:40]:
        posts = [ok(T.simulate_vacancy_cut(code, d / 2))["posts_to_fill"] for d in range(11)]
        assert posts == sorted(posts)


def test_simulator_rounds_to_half_points():
    res = T.simulate_vacancy_cut("KEN", 2.2)
    assert res["values"]["points"] == 2.0 and "Rounded" in res["caveat"]


def test_simulated_data_is_tagged():
    assert T.recruitment_check("MWI", include_simulated=True)["provenance"] == T.SIMULATED
    assert "provenance" not in T.recruitment_check("MWI")
    assert T.query_data("turnover", "country")["provenance"] == T.SIMULATED
    assert "provenance" not in T.query_data("icu", "country")


def test_query_data_reproduces_headline_numbers():
    icu = {r["group"]: r["value"] for r in ok(T.query_data("icu", "phase"))["rows"]}
    assert icu["Acute Pandemic"] == 81.8 and icu["Pre-Pandemic"] == 72.3
    years = {r["group"]: r["value"] for r in ok(T.query_data("burnout", "year", order="key"))["rows"]}
    assert years[2018] == 58.1 and years[2022] == 72.3
    one = ok(T.query_data("vacancy", where="year=2024"))["rows"]
    assert len(one) == 1 and one[0]["value"] == 8.0


def test_correlate_reproduces_headline_numbers():
    assert ok(T.correlate("vacancy", "burnout"))["r"] == 0.58
    assert ok(T.correlate("vacancy", "burnout", within_country=True))["r"] == 0.73
    assert ok(T.correlate("vacancy", "ed", lag_years=1))["r"] == -0.43


def test_calculate_only_accepts_numbers_from_the_trace():
    trace = [{"tool": "get_trend", "result": T.get_trend("all", "burnout")}]
    token = T.TRACE.set(trace)
    try:
        assert ok(T.calculate("72.3 - 58.1"))["result"] == 14.2
        assert ok(T.calculate("(63.7 - 58.1) / 58.1 * 100"))["result_1dp"] == 9.6
        assert "error" in T.calculate("99.9 - 58.1")
    finally:
        T.TRACE.reset(token)


def test_offline_answers_build_and_pass_guards():
    qs = build_offline.build()
    assert len(qs) >= 10
    for q in qs:
        assert q["answer"] and q["trace"] and q["links"]


def test_guard_blocks_made_up_numbers_against_real_tool_results():
    res = T.simulate_vacancy_cut("KEN", 2)
    trace = [{"tool": "simulate_vacancy_cut", "result": res}]
    assert check_answer("Kenya needs about 1,780 posts; burnout about 1.91 points lower.", trace)["passed"]
    assert not check_answer("Kenya needs about 2,500 posts.", trace)["passed"]
    assert not check_answer("Vacancies cause burnout.", trace)["passed"]


def test_wording_guard_allows_disclaimers_but_not_claims():
    for ok_text in ("This is an association rather than direct cause.", "It is not a proven cause.",
                    "Associations, not proven causes.", "The data can't show cause and effect."):
        assert check_answer(ok_text, [])["passed"], ok_text
    for bad in ("Vacancies cause burnout.", "Burnout is driven by vacancies.", "This leads to longer waits."):
        assert not check_answer(bad, [])["passed"], bad


def test_hotspot_rank_carries_its_rule():
    res = T.rank("regions", country="GBR", flag="hotspot")
    assert check_answer("These are the hotspots, the top 20% of regions.", [{"tool": "rank", "result": res}])["passed"]
