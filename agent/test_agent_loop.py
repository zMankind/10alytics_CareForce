"""Agent loop tests with a fake Claude client: guard retry, blocking, refusal, context, links.
No API key or network needed; skipped if the anthropic package is not installed."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("anthropic")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent as A  # noqa: E402


def msg(text, stop="end_turn"):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop,
                           usage=SimpleNamespace(input_tokens=10, output_tokens=5))


class FakeClient:
    """Each tool_runner call runs the scripted tool calls, then yields the scripted final message."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(tool_runner=self._runner))

    def _runner(self, **kwargs):
        self.calls.append(kwargs)
        tool_calls, final = self.script.pop(0)
        tools = {t.name: t for t in kwargs["tools"]}
        for name, args in tool_calls:
            tools[name].call(args)
        return iter([final])


KENYA = [("find_place", {"query": "Kenya"}), ("simulate_vacancy_cut", {"place": "KEN", "points": 2})]


def test_good_answer_passes_with_trace_sources_and_links():
    client = FakeClient([(KENYA, msg("Kenya would need about 1,780 posts; burnout goes with a 1.91-point fall."))])
    res = A.ask("How many posts for Kenya at 2 points?", client=client)
    assert not res["blocked"] and not res["retried"]
    assert [t["tool"] for t in res["trace"]] == ["find_place", "simulate_vacancy_cut"]
    assert res["sources"] and res["links"][0]["href"] == "#simulator"
    kw = client.calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["max_tokens"] == 16000
    assert "thinking" not in kw and "temperature" not in kw and "tool_choice" not in kw
    assert len(kw["tools"]) == len(A.T.TOOL_FUNCTIONS)


def test_bad_number_is_retried_once_then_passes():
    client = FakeClient([(KENYA, msg("Kenya needs 2,000 posts.")), ([], msg("Kenya needs about 1,780 posts."))])
    res = A.ask("Kenya posts?", client=client)
    assert res["retried"] and not res["blocked"] and "1,780" in res["answer"]
    assert "did not come from a tool: 2,000" in client.calls[1]["messages"][-1]["content"]


def test_still_bad_after_retry_is_blocked_with_table():
    client = FakeClient([(KENYA, msg("Vacancies cause 2,000 posts.")), ([], msg("Still 2,000 posts."))])
    res = A.ask("Kenya posts?", client=client)
    assert res["blocked"] and res["answer"] == A.BLOCKED_TEXT
    assert any(r["field"] == "posts_to_fill" and r["value"] == 1780 for r in res["table"])
    assert res["links"] == []


def test_calculate_result_is_an_allowed_number():
    calls = [("get_trend", {"place": "all", "metric": "burnout"}), ("calculate", {"expression": "72.3 - 58.1"})]
    res = A.ask("How much did burnout rise to its peak?",
                client=FakeClient([(calls, msg("Burnout rose 14.2 points from 2018 to its 2022 peak."))]))
    assert not res["blocked"]
    assert res["trace"][1]["result"]["values"]["result"] == 14.2


def test_calculate_rejects_invented_inputs():
    calls = [("calculate", {"expression": "123.4 * 2"})]
    res = A.ask("Double it", client=FakeClient([(calls, msg("I can't compute that from the data."))]))
    assert "error" in res["trace"][0]["result"]


def test_refusal_is_blocked():
    res = A.ask("Something odd", client=FakeClient([([], msg("", stop="refusal"))]))
    assert res["blocked"] and res["answer"] == A.REFUSAL_TEXT


def test_simulated_flag_from_tool_provenance():
    calls = [("recruitment_check", {"country": "MWI", "include_simulated": True})]
    res = A.ask("Who recruits from Malawi?", client=FakeClient([(calls, msg("Malawi has 0.05 doctors per 1,000."))]))
    assert res["simulated"] is True


def test_region_link_points_at_dashboard_region():
    calls = [("get_region", {"region": "GBR-R05"})]
    res = A.ask("Tell me about GBR-R05", client=FakeClient([(calls, msg("Its strain is 83.2."))]))
    assert res["links"][0]["href"].startswith("index.html?region=")


def test_context_preface_and_history_limits():
    q = A.format_question("How many posts here?", {"country": "KEN", "region": "KEN-R01", "year": 2024, "slider": 2})
    assert q.startswith("[Dashboard selection: country = Kenya (KEN), region = Kenya Region 01 (KEN-R01), year = 2024")
    assert A.format_question("Hi", {}) == "Hi"
    hist = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}] * 10
    assert len(A.clean_history(hist)) == 12


def test_input_limits():
    with pytest.raises(ValueError):
        A.ask("", client=FakeClient([]))
    with pytest.raises(ValueError):
        A.ask("x" * 501, client=FakeClient([]))
