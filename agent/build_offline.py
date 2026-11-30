"""Write dashboard/ask_offline.js: precomputed answers to preset questions.

Runs the same tool functions as the live agent with fixed arguments and no AI call, and fills a
hand-written template per question. Every answer must pass the same number and wording guards as
live answers, or the build fails. run_all.py calls this last, so the answers refresh whenever the
data does. Standard library only.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tools as T  # noqa: E402
from guard import CAUSAL, check_answer  # noqa: E402

OUT_FILE = Path(__file__).resolve().parents[1] / "dashboard" / "ask_offline.js"


def _call(trace: list, fn, **args) -> dict:
    token = T.TRACE.set(trace)
    try:
        result = fn(**args)
    finally:
        T.TRACE.reset(token)
    if "error" in result:
        raise RuntimeError(f"{fn.__name__}({args}) failed: {result['error']}")
    trace.append({"tool": fn.__name__, "args": args, "result": result, "summary": T.summarize(result)})
    return result["values"]


def _n(x, nd=1) -> str:
    return f"{x:,.{nd}f}" if nd else f"{x:,}"


def _signed(x) -> str:
    return f"−{abs(x):.2f}" if x < 0 else f"+{x:.2f}"


def _the(name: str) -> str:
    return f"the {name}" if name.startswith(("United", "Netherlands")) else name


def _cap(s: str) -> str:
    return s[0].upper() + s[1:]


def q_countries(trace):
    v = _call(trace, T.rank, level="countries", metric="strain", year=T.LATEST, n=3)
    a, b, c = v["rows"]
    return (f"{_cap(_the(a['name']))} is the most strained country in {T.LATEST}, with a strain score of "
            f"{a['value']:.1f} out of 100, followed by {b['name']} ({b['value']:.1f}) and {c['name']} ({c['value']:.1f}). "
            "The score combines vacancies, burnout and staffing, so it shows where pressure is highest, not why.")


def q_uk_regions(trace):
    v = _call(trace, T.rank, level="regions", metric="strain", year=T.LATEST, country="GBR", n=3)
    a, b, c = v["rows"]
    return (f"In the United Kingdom, {a['name']} is under most strain in {T.LATEST} ({a['value']:.1f} out of 100), "
            f"then {b['name']} ({b['value']:.1f}) and {c['name']} ({c['value']:.1f}). Staffing is recorded per country, "
            "so differences between these regions come from vacancies and burnout.")


def q_kenya_posts(trace):
    s = _call(trace, T.simulate_vacancy_cut, place="KEN", points=2)
    r = _call(trace, T.recruitment_check, country="KEN")
    lo, hi = s["burnout_range"]
    text = (f"Kenya would need to fill about {_n(s['posts_to_fill'], 0)} posts to cut its vacancy rate by 2 points. "
            f"In our model that goes with burnout about {abs(s['burnout_change']):.2f} points lower "
            f"(range {_signed(lo)} to {_signed(hi)}). ")
    if r["vulnerable"]:
        text += (f"Kenya has only {r['doctors_per_1000']:.2f} doctors per 1,000, so treat these posts as a target for "
                 "domestic training and retention.")
    elif r["dependent"]:
        text += "Kenya already relies heavily on doctors trained abroad, so treat these posts as a domestic-pipeline target."
    else:
        text += "Kenya carries no recruitment flag."
    return text


def q_burnout_trend(trace):
    v = _call(trace, T.get_trend, place="all", metric="burnout")
    w = _call(trace, T.get_trend, place="all", metric="vacancy")
    return (f"Average burnout rose from {v['first_value']:.1f} in {v['first_year']} to a peak of {v['peak_value']:.1f} "
            f"in {v['peak_year']}, and was {v['last_value']:.1f} in {v['last_year']}. Vacancies followed a similar path: "
            f"{w['first_value']:.1f}% in {w['first_year']}, {w['peak_value']:.1f}% at the {w['peak_year']} peak and "
            f"{w['last_value']:.1f}% in {w['last_year']}. The two move together, which is an association, not proof.")


def q_ed_cut(trace):
    s = _call(trace, T.simulate_vacancy_cut, place="all", points=1)
    lo, hi = s["ed_range"]
    if s["ed_zero_in_range"]:
        return (f"The data shows no clear association. For a 1-point vacancy cut, the change in next year's share of "
                f"ED patients seen within 4 hours ranges from {_signed(lo)} to {_signed(hi)} points, and that range "
                "includes zero. Burnout is where the association is clear.")
    return (f"A 1-point vacancy cut goes with a change of {_signed(s['ed_change_points'])} points in next year's "
            f"ED 4-hour performance (range {_signed(lo)} to {_signed(hi)}).")


def q_malawi(trace):
    r = _call(trace, T.recruitment_check, country="MWI", include_simulated=True)
    drawing = r.get("simulated_flows", {}).get("dependent_countries_drawing_on_it", [])
    text = (f"Yes. Malawi has only {r['doctors_per_1000']:.2f} doctors per 1,000 people, so it is flagged as "
            "vulnerable and other countries should not actively recruit from it, in line with the WHO Global Code.")
    if drawing:
        names = ", ".join(d["country"] for d in drawing[:3])
        text += f" As a simulated assumption, the dependent countries drawing on Malawi's doctors include {names}."
    return text


def q_dependent(trace):
    v = _call(trace, T.recruitment_check, country="all")
    dep = v["dependent"]
    names = ", ".join(f"{d['country']} ({d['intl_recruit_pct']:.1f}%)" for d in dep[:4])
    return (f"{len(dep)} countries are flagged as dependent on doctors trained abroad, above the "
            f"{v['dependent_threshold_pct']:.2f}% top-quarter threshold. The highest are {names}. "
            "For these, the recommendation is to fill posts through domestic training and retention first.")


def q_icu(trace):
    v = _call(trace, T.query_data, measure="icu_occupancy_pct", group_by="phase", order="key")
    by = {r["group"]: r["value"] for r in v["rows"]}
    return (f"Average ICU occupancy was {by['Pre-Pandemic']:.1f}% before the pandemic, rose to "
            f"{by['Acute Pandemic']:.1f}% in the acute phase, eased to {by['Recovery']:.1f}% in recovery and was "
            f"{by['Post-Pandemic']:.1f}% after it. These are unweighted means of region-quarters in synthetic data.")


def q_spend(trace):
    v = _call(trace, T.query_data, measure="health_spend_per_capita_usd", group_by="income_group",
              where=f"year={T.LATEST}")
    rows = v["rows"]
    hi, lo = rows[0], rows[-1]
    return (f"In {T.LATEST}, health spending averaged about {_n(hi['value'], 0)} USD per person in "
            f"{hi['group'].lower()} countries against about {_n(lo['value'], 0)} USD in {lo['group'].lower()} ones. "
            "Spending is recorded per country, so regions within a country barely differ.")


def q_accuracy(trace):
    v = _call(trace, T.model_facts, topic="accuracy")
    ed, bo = v["ed_next"], v["burnout_next"]
    held = ed["change_vs_strongest_baseline_pct"]
    text = (f"Not well enough to lead with. On countries it never saw, our best ED model was {abs(held):.1f}% "
            f"{'worse' if held < 0 else 'better'} than the simple baseline (last year plus the average yearly change), "
            "so the dashboard runs in descriptive mode.")
    if bo["beats_strongest_baseline"]:
        text += (f" Next-year burnout is the one target where a model wins, by {bo['change_vs_strongest_baseline_pct']:.1f}%. "
                 "Elective waits are descriptive only.")
    return text


def q_limits(trace):
    v = _call(trace, T.model_facts, topic="limits")
    cannot = [c.rstrip(".") for c in v["cannot_show"] if not CAUSAL.search(c) and not any(ch.isdigit() for ch in c)][:4]
    return ("This data can't tell us about " + "; ".join(c[0].lower() + c[1:] for c in cannot) + ". "
            "Every relationship it shows is an association, not proof, and anything simulated is labelled.")


def q_strain_method(trace):
    _call(trace, T.model_facts, topic="strain_method")
    return ("The strain index averages three percentile ranks across all region-years: vacancy rate, burnout, and "
            "doctors plus nurses per 1,000 (reversed, so fewer staff means more strain). It runs from 0 to 100, "
            "higher means more strain, and a country's score is the population-weighted mean of its regions. "
            "Ranking with weights from a principal component analysis gives almost the same order.")


PRESETS = [
    ("q1", "Which countries are most strained in 2024?", q_countries, [("Open the country ranking", "#countries")]),
    ("q2", "Which regions in the United Kingdom are under most strain?", q_uk_regions,
     [("Show the United Kingdom", "index.html?country=GBR#regions")]),
    ("q3", "How many posts would Kenya need to fill to cut vacancies by 2 points?", q_kenya_posts,
     [("Open the vacancy slider", "#simulator"), ("Show Kenya", "index.html?country=KEN#simulator")]),
    ("q4", "How have burnout and vacancies changed since 2018?", q_burnout_trend, [("See the overview charts", "#overview")]),
    ("q5", "Does cutting vacancies improve emergency-department waits?", q_ed_cut, [("Open the vacancy slider", "#simulator")]),
    ("q6", "Is Malawi exposed to doctors being recruited away?", q_malawi, [("See the recruitment check", "#recruitment")]),
    ("q7", "Which countries depend most on doctors trained abroad?", q_dependent, [("See the recruitment check", "#recruitment")]),
    ("q8", "How did ICU occupancy change during the pandemic?", q_icu, [("See what the data can and can't show", "#limits")]),
    ("q9", "How does health spending differ by income group?", q_spend, [("See what the data can and can't show", "#limits")]),
    ("q10", "How is the strain index calculated?", q_strain_method, [("Open the country ranking", "#countries")]),
    ("q11", "How accurate are your predictions?", q_accuracy, [("See the model card", "#model")]),
    ("q12", "What can't this data tell us?", q_limits, [("See what the data can and can't show", "#limits")]),
]


def build() -> list:
    questions = []
    for qid, question, fn, links in PRESETS:
        trace: list = []
        answer = fn(trace)
        verdict = check_answer(answer, trace, question)
        if not verdict["passed"]:
            raise RuntimeError(f"Offline answer {qid} fails the guard: {verdict['message']}\n{answer}")
        questions.append({
            "id": qid, "question": question, "answer": answer,
            "trace": [{"tool": t["tool"], "args": t["args"], "summary": t["summary"]} for t in trace],
            "sources": list(dict.fromkeys(t["result"]["source"] for t in trace)),
            "links": [{"label": label, "href": href} for label, href in links],
            "simulated": any(t["result"].get("provenance") == T.SIMULATED for t in trace),
        })
    return questions


def main() -> None:
    questions = build()
    payload = {"generated_from": "data/processed/model_outputs.json", "footer": T.FOOTER, "questions": questions}
    OUT_FILE.write_text("// Generated by agent/build_offline.py. Do not edit; rerun python run_all.py.\n"
                        "window.CF_ASK_OFFLINE = " + json.dumps(payload, ensure_ascii=False, indent=1) + ";\n",
                        encoding="utf-8")
    print(f"Wrote {OUT_FILE} ({len(questions)} preset answers, all guard-checked)")


if __name__ == "__main__":
    main()
