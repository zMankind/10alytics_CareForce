"""Guard tests (Nahom.md 11.2). No API calls."""
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guard import check_answer, extract_numbers  # noqa: E402

TRACE = [{"tool": "simulate_vacancy_cut", "args": {}, "result": {
    "values": {"posts_to_fill": 1780, "burnout_change": -1.91, "burnout_range": [-2.05, -1.78],
               "vacancy_rate_pct": 13.6, "strain": 73.9995, "country_id": 42}, "source": "simulator"}}]


def nums(text):
    return [d for d, _ in extract_numbers(text)]


def test_number_parsing():
    assert nums("about 1,780 posts") == [Decimal("1780")]
    assert nums("burnout −1.91") == [Decimal("-1.91")]
    assert nums("13.6% and 0.95") == [Decimal("13.6"), Decimal("0.95")]
    assert nums("range -2.05 to -1.78") == [Decimal("-2.05"), Decimal("-1.78")]


def test_codes_and_year_ranges_are_not_misread():
    assert nums("GBR-R05") == []
    assert nums("2018-2024") == [Decimal("2018"), Decimal("2024")]
    assert nums("regions 5, 6 and 7") == [Decimal("5"), Decimal("6"), Decimal("7")]


def test_made_up_number_is_blocked():
    res = check_answer("Burnout fell 42% after the cut.", TRACE, "test")
    assert not res["passed"] and res["unsupported"] == ["42"]
    assert "did not come from a tool: 42" in res["message"]


def test_tool_backed_numbers_pass_at_any_display_rounding():
    ans = ("About 1,780 posts; burnout about 1.9 points lower (−2.05 to −1.78), "
           "vacancy 13.6%, strain 74 (74.0).")
    assert check_answer(ans, TRACE, "test")["passed"]


def test_ids_do_not_count_as_evidence():
    assert not check_answer("That is 42 posts.", TRACE, "")["passed"]


def test_question_numbers_years_and_small_counts_are_allowed():
    q = "What if vacancies fall by 2.5 points?"
    assert check_answer("A 2.5-point cut over 2018-2024 for the top 3 regions.", TRACE, q)["passed"]


def test_earlier_turns_are_allowed():
    history = [{"role": "user", "content": "Kenya?"}, {"role": "assistant", "content": "About 1,234 posts."}]
    assert check_answer("As before, 1,234 posts.", [], "And again?", history)["passed"]


def test_wording_guard():
    res = check_answer("Vacancies cause burnout.", [], "")
    assert not res["passed"] and res["reason"] == "wording" and res["causal"] == ["cause"]
    for bad in ["High vacancies drive burnout.", "This leads to longer waits.", "The impact of staffing."]:
        assert not check_answer(bad, [], "")["passed"], bad
    assert check_answer("Vacancies are associated with burnout and move with ED waits.", [], "")["passed"]


def test_both_failures_reported_together():
    res = check_answer("Vacancies cause a 42% rise.", TRACE, "")
    assert not res["passed"] and res["unsupported"] == ["42"] and res["causal"] == ["cause"]
