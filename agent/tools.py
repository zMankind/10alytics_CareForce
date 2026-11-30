"""Ask CareForce tools: read-only lookups over the CareForce outputs and the raw dataset.

Two data sources, both read once at import:
  1. data/processed/model_outputs.json  (everything the dashboard shows: strain, simulator,
     recruitment flags, model card, headline numbers, limits)
  2. data/official/*.csv and data/simulated/*.csv  (the raw 10Alytics tables, for questions the
     dashboard doesn't chart: ICU, mortality, spending, beds, disease prevalence, quarters, phases...)

Standard library only (no pandas, no SDK), so tests and the offline build run without the API
package. agent.py wraps these functions as tools for the model.

Every tool returns a JSON-serialisable dict:
  {"values": ..., "source": "<where it came from>", "caveat"?: str, "provenance"?: str}
or, for bad input, {"error": "...", "hint": "..."}. Tools never raise.
Numbers are rounded to display precision (rates and indices 1 dp, posts whole numbers,
slopes 2 dp), so the number guard can match what the answer says.
"""
import ast
import contextvars
import csv
import difflib
import functools
import json
import math
import operator
import re
import statistics
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
PROCESSED_DIR = ROOT / "data" / "processed"
OFFICIAL_DIR = ROOT / "data" / "official"
SIMULATED_DIR = ROOT / "data" / "simulated"
DATA_PATHS = [PROCESSED_DIR / "model_outputs.json", ROOT / "dashboard" / "model_outputs.json"]
SIMULATED = "SIMULATED_SUPPLEMENTARY"

# The agent sets this per request so `calculate` can check its inputs against earlier tool results.
TRACE: contextvars.ContextVar = contextvars.ContextVar("cf_trace", default=None)


def _load() -> dict:
    for path in DATA_PATHS:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    return {}


DATA = _load()
META = DATA.get("meta", {})
LATEST = int(META.get("latest_year", 2024))
YEARS = [int(y) for y in META.get("years", range(2018, LATEST + 1))]
FOOTER = META.get("footer", "Synthetic data. Associations, not proven causes.")

COUNTRIES = {c["iso3"]: c for c in DATA.get("countries", [])}
COUNTRY_BY_ID = {c["country_id"]: c for c in DATA.get("countries", [])}
REGIONS = {r["code"]: r for r in DATA.get("regions", [])}
REGION_BY_SID = {str(r["system_id"]): r for r in DATA.get("regions", [])}
FLAGS = {f["iso3"]: f for f in DATA.get("recruitment_flags", [])}

ALIASES = {"uk": "GBR", "u.k.": "GBR", "britain": "GBR", "great britain": "GBR", "england": "GBR",
           "usa": "USA", "us": "USA", "u.s.": "USA", "u.s.a.": "USA", "america": "USA",
           "united states of america": "USA", "south korea": "KOR", "korea": "KOR",
           "turkey": "TUR", "turkiye": "TUR", "holland": "NLD"}
REGION_CODE = re.compile(r"^[A-Za-z]{3}-R\d{2}$")

# Dashboard metrics (model_outputs.json). Country KPIs use these keys in kpis_by_year.
KPI_LABELS = {"strain": "Strain index (0-100, higher = more strain)", "vacancy": "Vacancy rate (%)",
              "burnout": "Burnout index (0-100)", "ed": "ED patients seen within 4 hours (%)",
              "elective": "Elective wait (weeks)", "doctors": "Doctors per 1,000", "nurses": "Nurses per 1,000",
              "intl_recruit": "Doctors trained abroad (%)", "staff": "Doctors + nurses per 1,000"}
COUNTRY_METRICS = {"strain", "vacancy", "burnout", "ed", "elective", "doctors", "nurses", "intl_recruit"}
REGION_METRICS = {"strain", "vacancy", "burnout", "ed", "elective", "staff"}
METRIC_ALIASES = {"vacancies": "vacancy", "vacancy_rate": "vacancy", "burn_out": "burnout", "ed_4hr": "ed",
                  "emergency": "ed", "a&e": "ed", "waits": "elective", "elective_wait": "elective",
                  "international_recruitment": "intl_recruit", "foreign_trained": "intl_recruit",
                  "staffing": "staff", "doctors_per_1000": "doctors", "nurses_per_1000": "nurses"}
FEATURE_LABEL = {"vacancy": "Vacancy rate", "burnout": "Burnout index", "staff": "Doctors + nurses per 1,000",
                 "beds_t": "Beds per 1,000", "log_spend_t": "Health spend per person (log)",
                 "resp_t": "Respiratory illness %", "icu_t": "ICU occupancy %", "t": "Year",
                 "ed_t": "This year's ED 4-hour share", "elective_t": "This year's elective wait"}
MODEL_LABEL = {"baseline_persistence": "Baseline: last year's value",
               "baseline_persistence_trend": "Baseline: last year + average yearly change",
               "pooled_linear": "Pooled linear regression", "gbm": "Gradient boosting",
               "gbm_with_lag": "Gradient boosting + last year's value",
               "fe_regression": "Country fixed-effects regression"}


# ------------------------------------------------------------------ helpers

def rnd(x, nd: int = 1):
    """Round half up at display precision (69.85 -> 69.9), matching how the figure reads."""
    if x is None or isinstance(x, bool):
        return x
    try:
        f = float(x)
    except (TypeError, ValueError):
        return x
    if math.isnan(f) or math.isinf(f):
        return None
    q = Decimal(repr(f)).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP)
    return int(q) if nd == 0 else float(q)


def _err(error: str, hint: str) -> dict:
    return {"error": error, "hint": hint}


def _norm(s) -> str:
    return re.sub(r"\s+", " ", str(s if s is not None else "")).strip().lower()


def _key(s) -> str:
    return re.sub(r"[\s\-]+", "_", _norm(s))


def _year(year):
    try:
        y = int(float(year)) if year not in (None, "") else LATEST
    except (TypeError, ValueError):
        return None, _err(f"Invalid year '{year}'.", f"Use a year from {YEARS[0]} to {YEARS[-1]}.")
    if y not in YEARS:
        return None, _err(f"No data for {y}.", f"Use a year from {YEARS[0]} to {YEARS[-1]}.")
    return y, None


def _metric(metric, allowed):
    m = _key(metric) or "strain"
    m = METRIC_ALIASES.get(m, m)
    if m not in allowed:
        return None, _err(f"Unknown metric '{metric}'.", f"Use one of: {', '.join(sorted(allowed))}. "
                          "For other measures (ICU, spending, mortality...) use query_data.")
    return m, None


def _suggest(query, kinds=("country", "region")) -> str:
    names = {}
    if "country" in kinds:
        names.update({_norm(c["name"]): f"{c['name']} ({iso})" for iso, c in COUNTRIES.items()})
    if "region" in kinds:
        names.update({_norm(r["name"]): f"{r['name']} ({code})" for code, r in REGIONS.items()})
    close = difflib.get_close_matches(_norm(query), list(names), n=1, cutoff=0.6)
    if close:
        return f"Did you mean {names[close[0]]}?"
    return "Use find_place to look it up. The data covers 32 countries and 212 fictional regions."


def _country(query):
    """Exact match on ISO3, name or a common alias. Returns (country, error)."""
    n = _norm(query)
    if not n:
        return None, _err("Missing country.", "Pass a country name or ISO3 code, for example Kenya or KEN.")
    iso = ALIASES.get(n, n.upper())
    if iso in COUNTRIES:
        return COUNTRIES[iso], None
    if n.isdigit() and int(n) in COUNTRY_BY_ID:
        return COUNTRY_BY_ID[int(n)], None
    for c in COUNTRIES.values():
        if _norm(c["name"]) == n:
            return c, None
    if REGION_CODE.match(n) or any(_norm(r["name"]) == n for r in REGIONS.values()):
        return None, _err(f"'{query}' is a region, not a country.", "Use get_region for regions.")
    return None, _err(f"Unknown country '{query}'.", _suggest(query, ("country",)))


def _region(query):
    """Exact match on region code (GBR-R05) or name. Returns (region, error)."""
    n = _norm(query)
    if not n:
        return None, _err("Missing region.", "Pass a region code such as GBR-R05, or a region name.")
    if n.upper() in REGIONS:
        return REGIONS[n.upper()], None
    for r in REGIONS.values():
        if _norm(r["name"]) == n:
            return r, None
    c, _ = _country(query)
    if c:
        return None, _err(f"'{query}' is a country, not a region.",
                          f"Use get_country, or a region code such as {c['iso3']}-R01.")
    return None, _err(f"Unknown region '{query}'.", _suggest(query, ("region",)))


def _place(query):
    """Country, region or 'all'. Returns (kind, obj, error) with kind in country/region/all."""
    n = _norm(query)
    if n in ("", "all", "everywhere", "all countries", "all regions", "world", "overall", "global"):
        return "all", None, None
    if REGION_CODE.match(n):
        r, e = _region(query)
        return ("region", r, None) if r else (None, None, e)
    c, _ = _country(query)
    if c:
        return "country", c, None
    r, _ = _region(query)
    if r:
        return "region", r, None
    return None, None, _err(f"Unknown place '{query}'.", _suggest(query))


def _country_of(r: dict) -> dict:
    return COUNTRY_BY_ID.get(r["country_id"], {})


def _safe(fn):
    """Tools never raise: unexpected failures become an error dict the model can read."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if not DATA:
            return _err("model_outputs.json not found.", "Run python run_all.py first.")
        try:
            return fn(*args, **kwargs)
        except Exception as exc:                                    # noqa: BLE001
            return _err(f"Lookup failed in {fn.__name__}: {type(exc).__name__}: {exc}",
                        "Check the arguments and try again.")
    return wrapper


def _row_at(system_id, d):
    rows = DATA["simulator"]["by_region"].get(str(system_id), [])
    return next((r for r in rows if math.isclose(r["d"], d)), None)


def _region_value(r: dict, metric: str, y: int):
    if metric == "strain":
        return r["strain_by_year"][str(y)]
    t = next((row for row in r["trend"] if row["t"] == y), None)
    return t.get(metric) if t else None


def _country_value(c: dict, metric: str, y: int):
    if metric == "strain":
        return c["strain_by_year"][str(y)]
    return c["kpis_by_year"][str(y)].get(metric)


def _nd(metric: str) -> int:
    return 2 if metric in ("doctors", "nurses", "staff") else 1


def _region_match(r: dict) -> dict:
    c = _country_of(r)
    return {"type": "region", "name": r["name"], "code": r["code"], "system_id": r["system_id"],
            "country": c.get("name"), "iso3": c.get("iso3")}


# ------------------------------------------------------------- raw tables

def _read_csv(path: Path) -> list:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _truthy(x) -> bool:
    return str(x).strip().lower() in ("true", "1", "yes", "y")


# measure -> (table, unit, decimals, description)
MEASURES = {
    # fact_health_performance: one row per region per quarter
    "ed_4hr_pct": ("performance", "%", 1, "ED patients seen within 4 hours"),
    "elective_wait_weeks": ("performance", "weeks", 1, "Median elective (planned) treatment wait"),
    "icu_occupancy_pct": ("performance", "%", 1, "ICU bed occupancy"),
    "beds_per_1000": ("performance", "per 1,000 people", 2, "Hospital beds per 1,000 people"),
    "excess_mortality_per_100k": ("performance", "per 100k per quarter", 1, "Excess deaths per 100,000"),
    "mortality_per_1000": ("performance", "per 1,000", 2, "Deaths per 1,000 people"),
    "readmission_30d_pct": ("performance", "%", 1, "Patients readmitted within 30 days"),
    "avg_length_of_stay_days": ("performance", "days", 1, "Average hospital length of stay"),
    "cardiovascular_prevalence_pct": ("performance", "%", 2, "Cardiovascular disease prevalence"),
    "diabetes_prevalence_pct": ("performance", "%", 2, "Diabetes prevalence"),
    "cancer_incidence_per_100k": ("performance", "per 100k", 1, "Cancer incidence per 100,000"),
    "respiratory_illness_pct": ("performance", "%", 2, "Respiratory illness share"),
    "health_spend_per_capita_usd": ("performance", "USD per person", 0, "Health spending per person"),
    # workforce: one row per region per survey year
    "doctors_per_1000": ("workforce", "per 1,000", 2, "Doctors per 1,000 people"),
    "nurses_per_1000": ("workforce", "per 1,000", 2, "Nurses per 1,000 people"),
    "vacancy_rate_pct": ("workforce", "%", 1, "Funded clinical posts vacant"),
    "burnout_index": ("workforce", "index 0-100", 1, "Staff burnout index"),
    "international_recruit_pct": ("workforce", "%", 1, "Doctors trained abroad"),
    # health_system: one row per region
    "population_thousands": ("region", "thousand people", 0, "Region population"),
    "hospitals_count": ("region", "hospitals", 0, "Number of hospitals"),
    # country: one row per country
    "population_millions": ("country", "million people", 1, "Country population (2023)"),
    # SIMULATED_SUPPLEMENTARY (team-made, label as assumptions)
    "ai_tool_adoption_pct": ("sim_workforce", "%", 1, "AI tool adoption (simulated)"),
    "admin_time_pct": ("sim_workforce", "%", 1, "Share of time on admin (simulated)"),
    "turnover_rate_pct": ("sim_workforce", "%", 1, "Staff turnover (simulated)"),
    "sickness_absence_pct": ("sim_workforce", "%", 1, "Sickness absence (simulated)"),
    "agency_spend_share_pct": ("sim_workforce", "%", 1, "Agency staff spend share (simulated)"),
    "overtime_hours_per_fte_month": ("sim_workforce", "hours", 1, "Overtime per FTE per month (simulated)"),
    "avg_doctor_salary_usd": ("sim_country", "USD", 0, "Average doctor salary (simulated)"),
    "avg_nurse_salary_usd": ("sim_country", "USD", 0, "Average nurse salary (simulated)"),
    "recruit_cost_per_doctor_usd": ("sim_country", "USD", 0, "Cost to recruit one doctor (simulated)"),
    "recruit_cost_per_nurse_usd": ("sim_country", "USD", 0, "Cost to recruit one nurse (simulated)"),
    "medical_grads_per_100k": ("sim_country", "per 100k", 1, "Medical graduates per 100,000 (simulated)"),
    "training_cost_per_doctor_usd": ("sim_country", "USD", 0, "Cost to train one doctor (simulated)"),
}
MEASURE_ALIASES = {
    "ed": "ed_4hr_pct", "a&e": "ed_4hr_pct", "emergency": "ed_4hr_pct", "elective": "elective_wait_weeks",
    "waits": "elective_wait_weeks", "icu": "icu_occupancy_pct", "beds": "beds_per_1000",
    "excess_mortality": "excess_mortality_per_100k", "excess_deaths": "excess_mortality_per_100k",
    "mortality": "mortality_per_1000", "deaths": "mortality_per_1000", "readmission": "readmission_30d_pct",
    "readmissions": "readmission_30d_pct", "length_of_stay": "avg_length_of_stay_days", "los": "avg_length_of_stay_days",
    "cardiovascular": "cardiovascular_prevalence_pct", "heart_disease": "cardiovascular_prevalence_pct",
    "diabetes": "diabetes_prevalence_pct", "cancer": "cancer_incidence_per_100k",
    "respiratory": "respiratory_illness_pct", "spend": "health_spend_per_capita_usd",
    "spending": "health_spend_per_capita_usd", "health_spend": "health_spend_per_capita_usd",
    "doctors": "doctors_per_1000", "nurses": "nurses_per_1000", "vacancy": "vacancy_rate_pct",
    "vacancies": "vacancy_rate_pct", "burnout": "burnout_index", "intl_recruit": "international_recruit_pct",
    "international_recruitment": "international_recruit_pct", "population": "population_thousands",
    "hospitals": "hospitals_count", "ai_adoption": "ai_tool_adoption_pct", "turnover": "turnover_rate_pct",
    "sickness": "sickness_absence_pct", "absence": "sickness_absence_pct", "agency": "agency_spend_share_pct",
    "overtime": "overtime_hours_per_fte_month", "doctor_salary": "avg_doctor_salary_usd",
    "nurse_salary": "avg_nurse_salary_usd", "recruitment_cost": "recruit_cost_per_doctor_usd",
    "training_cost": "training_cost_per_doctor_usd", "medical_graduates": "medical_grads_per_100k",
}
GROUPS = {"none", "country", "region", "year", "quarter", "phase", "income_group", "who_region",
          "healthcare_model", "area_type", "eu_member", "oecd_member"}
GROUP_ALIASES = {"pandemic_phase": "phase", "year_quarter": "quarter", "income": "income_group",
                 "who": "who_region", "model": "healthcare_model", "eu": "eu_member", "oecd": "oecd_member",
                 "countries": "country", "regions": "region", "years": "year", "quarters": "quarter",
                 "phases": "phase", "": "none", "total": "none", "overall": "none"}
FILTER_KEYS = {"country", "region", "year", "quarter", "phase", "income_group", "who_region",
               "healthcare_model", "area_type", "eu_member", "oecd_member"}


@functools.lru_cache(maxsize=1)
def _raw() -> dict:
    """Join the raw CSVs into flat rows per table, each carrying every dimension."""
    countries = {}
    for c in _read_csv(OFFICIAL_DIR / "country.csv"):
        countries[c["country_id"]] = {
            "country": c["country_name"], "iso3": c["iso3"], "income_group": c["income_group"],
            "who_region": c["who_region"], "healthcare_model": c["healthcare_model"],
            "eu_member": _truthy(c["is_eu_member"]), "oecd_member": _truthy(c["is_oecd_member"]),
            "population_millions": _num(c["population_millions"]),
        }
    systems = {}
    for s in _read_csv(OFFICIAL_DIR / "health_system.csv"):
        systems[s["system_id"]] = {"region": s["system_code"], "region_name": s["system_name"],
                                   "area_type": s["area_type"], "country_id": s["country_id"],
                                   "population_thousands": _num(s["population_thousands"]),
                                   "hospitals_count": _num(s["hospitals_count"])}
    dates = {}
    phase_by_year = {}
    for d in _read_csv(OFFICIAL_DIR / "date.csv"):
        dates[d["date_id"]] = {"year": int(d["year"]), "quarter": d["year_quarter"], "phase": d["pandemic_phase"]}
        if d["quarter"] == "4":
            phase_by_year[int(d["year"])] = d["pandemic_phase"]

    def dims(system_id, date=None):
        s = systems.get(system_id, {})
        c = countries.get(s.get("country_id"), {})
        out = {k: c.get(k) for k in ("country", "iso3", "income_group", "who_region", "healthcare_model",
                                      "eu_member", "oecd_member")}
        out.update({"region": s.get("region"), "region_name": s.get("region_name"), "area_type": s.get("area_type"),
                    "system_id": system_id})
        if date:
            out.update(date)
        return out

    perf = []
    for row in _read_csv(OFFICIAL_DIR / "fact_health_performance.csv"):
        r = dims(row["system_id"], dates.get(row["date_id"]))
        for m, (table, *_rest) in MEASURES.items():
            if table == "performance":
                r[m] = _num(row.get(m))
        perf.append(r)
    work = []
    for row in _read_csv(OFFICIAL_DIR / "workforce.csv"):
        y = int(row["survey_year"])
        r = dims(row["system_id"], {"year": y, "quarter": f"{y} Q4", "phase": phase_by_year.get(y)})
        for m, (table, *_rest) in MEASURES.items():
            if table == "workforce":
                r[m] = _num(row.get(m))
        work.append(r)
    region_rows = []
    for sid, s in systems.items():
        r = dims(sid)
        r.update({"population_thousands": s["population_thousands"], "hospitals_count": s["hospitals_count"]})
        region_rows.append(r)
    country_rows = []
    for cid, c in countries.items():
        country_rows.append({**{k: c[k] for k in c}, "region": None, "area_type": None})
    sim_work = []
    for row in _read_csv(SIMULATED_DIR / "workforce_extension.csv"):
        y = int(row["survey_year"])
        r = dims(row["system_id"], {"year": y, "quarter": f"{y} Q4", "phase": phase_by_year.get(y)})
        for m, (table, *_rest) in MEASURES.items():
            if table == "sim_workforce":
                r[m] = _num(row.get(m))
        sim_work.append(r)
    sim_country = []
    for row in _read_csv(SIMULATED_DIR / "country_workforce_economics.csv"):
        c = countries.get(row["country_id"], {})
        r = {**c, "region": None, "area_type": None}
        for m, (table, *_rest) in MEASURES.items():
            if table == "sim_country":
                r[m] = _num(row.get(m))
        sim_country.append(r)
    return {"performance": perf, "workforce": work, "region": region_rows, "country": country_rows,
            "sim_workforce": sim_work, "sim_country": sim_country}


def _measure(name):
    m = _key(name)
    m = MEASURE_ALIASES.get(m, m)
    if m not in MEASURES:
        close = difflib.get_close_matches(m, list(MEASURES), n=3, cutoff=0.5)
        return None, _err(f"Unknown measure '{name}'.",
                          (f"Did you mean {', '.join(close)}? " if close else "") +
                          f"Measures: {', '.join(MEASURES)}.")
    return m, None


def _parse_where(where: str):
    """'income_group=Low income; eu_member=true; year=2024' -> {key: value}."""
    out = {}
    for part in re.split(r"[;&]|\band\b", where or ""):
        if not part.strip():
            continue
        if "=" not in part:
            return None, _err(f"Bad filter '{part.strip()}'.", "Write filters as key=value; key=value.")
        k, v = part.split("=", 1)
        k = GROUP_ALIASES.get(_key(k), _key(k))
        if k not in FILTER_KEYS:
            return None, _err(f"Unknown filter '{k}'.", f"Filter keys: {', '.join(sorted(FILTER_KEYS))}.")
        out[k] = v.strip().strip("'\"")
    return out, None


def _match_filter(row: dict, key: str, value: str) -> bool:
    if key == "country":
        c, _ = _country(value)
        return bool(c) and row.get("iso3") == c["iso3"]
    if key == "region":
        return _norm(row.get("region")) == _norm(value) or _norm(row.get("region_name")) == _norm(value)
    if key == "year":
        vals = {int(float(x)) for x in re.split(r"[,|]", value) if x.strip()}
        return row.get("year") in vals
    if key in ("eu_member", "oecd_member"):
        return bool(row.get(key)) == _truthy(value)
    have = _norm(row.get(key))
    return any(have == _norm(v) for v in re.split(r"[,|]", value))


def _group_key(row: dict, group: str):
    if group == "none":
        return "all"
    if group == "region":
        return row.get("region")
    v = row.get(group)
    if isinstance(v, bool):
        return "yes" if v else "no"
    return v


def _agg(values: list, how: str):
    if not values:
        return None
    if how == "mean":
        return sum(values) / len(values)
    if how == "median":
        return statistics.median(values)
    if how == "min":
        return min(values)
    if how == "max":
        return max(values)
    if how == "sum":
        return sum(values)
    if how == "count":
        return len(values)
    return None


# -------------------------------------------------------------------- tools

@_safe
def find_place(query: str) -> dict:
    """Resolve a country or region name, ISO3 code or region code to the exact place in the data.

    Use this first when the user names a place, unless the dashboard selection already gives it.
    Matching is case-insensitive and tolerates typos ("kenia" finds Kenya) and aliases (UK, USA).

    Args:
        query: Free text such as "Kenya", "kenia", "UK", "GBR-R05" or "United Kingdom Region 05".

    Returns:
        Up to 5 matches. Countries have name and iso3; regions have name, code (e.g. GBR-R05)
        and their country.
    """
    n = _norm(query)
    if not n:
        return _err("Empty query.", "Pass a place name or code.")
    scored = []
    alias = ALIASES.get(n)
    for iso, c in COUNTRIES.items():
        name = _norm(c["name"])
        if n in (iso.lower(), name) or alias == iso:
            s = 100
        elif name.startswith(n):
            s = 80
        elif len(n) >= 3 and n in name:
            s = 60
        else:
            s = 0
        if s:
            scored.append((s, 0, {"type": "country", "name": c["name"], "iso3": iso}))
    for code, r in REGIONS.items():
        name = _norm(r["name"])
        if n in (code.lower(), name):
            s = 100
        elif name.startswith(n) or code.lower().startswith(n):
            s = 70
        elif len(n) >= 3 and n in name:
            s = 50
        else:
            s = 0
        if s:
            scored.append((s, 1, _region_match(r)))
    if not scored:
        names = {_norm(c["name"]): ("country", c) for c in COUNTRIES.values()}
        names.update({_norm(r["name"]): ("region", r) for r in REGIONS.values()})
        for name in difflib.get_close_matches(n, list(names), n=5, cutoff=0.7):
            kind, obj = names[name]
            ratio = difflib.SequenceMatcher(None, n, name).ratio()
            match = ({"type": "country", "name": obj["name"], "iso3": obj["iso3"]}
                     if kind == "country" else _region_match(obj))
            match["match"] = "approximate"
            scored.append((40 * ratio, 0 if kind == "country" else 1, match))
    if not scored:
        return _err(f"No place matches '{query}'.", "The data covers 32 countries and 212 fictional regions.")
    scored.sort(key=lambda t: (-t[0], t[1], t[2]["name"]))
    return {"values": [m for _, _, m in scored[:5]], "source": "countries[].name/iso3, regions[].name/code"}


@_safe
def get_country(country: str, year: int = 2024) -> dict:
    """Get one country's dashboard figures for a year: vacancy, burnout, ED 4-hour %, elective
    waits, doctors and nurses per 1,000, doctors trained abroad, strain score, strain rank (of 32),
    peer medians, and its recruitment flags.

    Args:
        country: Country name or ISO3 code, e.g. "Kenya" or "KEN".
        year: Year from 2018 to 2024. Defaults to 2024.

    Returns:
        The figures, rounded as the dashboard shows them, with their source.
    """
    c, e = _country(country)
    if e:
        return e
    y, e = _year(year)
    if e:
        return e
    ys = str(y)
    k = c["kpis_by_year"][ys]
    rank_ = c["rank_by_year"][ys]
    f = FLAGS.get(c["iso3"], {})
    band = "higher strain (top third)" if rank_ <= 11 else "middle third" if rank_ <= 21 else "lower third"
    return {
        "values": {
            "country": c["name"], "iso3": c["iso3"], "year": y,
            "income_group": c["income_group"], "who_region": c["who_region"],
            "regions": sum(1 for r in REGIONS.values() if r["country_id"] == c["country_id"]),
            "vacancy_rate_pct": rnd(k["vacancy"]), "burnout_index": rnd(k["burnout"]),
            "ed_4hr_pct": rnd(k["ed"]), "elective_wait_weeks": rnd(k["elective"]),
            "doctors_per_1000": rnd(k["doctors"], 2), "nurses_per_1000": rnd(k["nurses"], 2),
            "intl_recruit_pct": rnd(k["intl_recruit"]),
            "strain": rnd(c["strain_by_year"][ys]), "strain_rank": rank_, "rank_out_of": len(COUNTRIES),
            "strain_band": band,
            "peer_median_strain_income_group": rnd(c["peer_median_income_by_year"][ys]),
            "peer_median_strain_who_region": rnd(c["peer_median_who_by_year"][ys]),
            "recruitment_dependent": f.get("dependent"), "recruitment_vulnerable": f.get("vulnerable"),
        },
        "source": f"countries[{c['iso3']}].kpis_by_year.{ys}, strain_by_year.{ys}, rank_by_year.{ys}",
        "caveat": "Strain rank 1 is the most strained. Country strain is the population-weighted mean of its "
                  "regions; other figures are the unweighted mean of its regions.",
    }


@_safe
def get_region(region: str, year: int = 2024) -> dict:
    """Get one region's figures for a year: vacancy, burnout, ED 4-hour %, elective waits,
    staffing, strain score and rank (of 212), whether it is a hotspot (top 20% of strain that year)
    or rising (strain up more than 10 points in two years), plus how it compares with its country.

    Args:
        region: Region code such as "GBR-R05", or the region name.
        year: Year from 2018 to 2024. Defaults to 2024.

    Returns:
        The region's figures with their source and the staffing caveat.
    """
    r, e = _region(region)
    if e:
        return e
    y, e = _year(year)
    if e:
        return e
    ys = str(y)
    t = next(row for row in r["trend"] if row["t"] == y)
    ranked = sorted(REGIONS.values(), key=lambda x: -x["strain_by_year"][ys])
    in_country = sorted((x for x in REGIONS.values() if x["country_id"] == r["country_id"]),
                        key=lambda x: -x["strain_by_year"][ys])
    c = _country_of(r)
    prev = r["strain_by_year"].get(str(y - 2))
    return {
        "values": {
            "region": r["name"], "code": r["code"], "country": c.get("name"), "iso3": c.get("iso3"), "year": y,
            "area_type": r["area_type"], "population_thousands": rnd(r["population_thousands"], 0),
            "vacancy_rate_pct": rnd(t["vacancy"]), "burnout_index": rnd(t["burnout"]),
            "ed_4hr_pct": rnd(t["ed"]), "elective_wait_weeks": rnd(t["elective"]),
            "staff_per_1000": rnd(t["staff"], 2),
            "strain": rnd(r["strain_by_year"][ys]),
            "strain_rank_all_regions": next(i for i, x in enumerate(ranked, 1) if x["code"] == r["code"]),
            "rank_out_of": len(REGIONS),
            "strain_rank_in_country": next(i for i, x in enumerate(in_country, 1) if x["code"] == r["code"]),
            "regions_in_country": len(in_country),
            "country_strain": rnd(c.get("strain_by_year", {}).get(ys)),
            "income_group_median_strain": rnd(c.get("peer_median_income_by_year", {}).get(ys)),
            "hotspot": r["hotspot_by_year"][ys], "rising": r["rising_by_year"][ys],
            "strain_change_2y": rnd(r["strain_by_year"][ys] - prev) if prev is not None else None,
        },
        "source": f"regions[{r['code']}].trend[t={y}], strain_by_year.{ys}, hotspot_by_year.{ys}, rising_by_year.{ys}",
        "caveat": DATA.get("strain", {}).get("caveat", ""),
    }


@_safe
def get_trend(place: str, metric: str) -> dict:
    """Year-by-year trend (2018-2024) of one dashboard metric for a country, a region, or all
    countries combined, with the first and last values, the change, and the peak and lowest years.

    Args:
        place: Country (name or ISO3), region (code such as GBR-R05), or "all" for the whole dataset.
        metric: strain, vacancy, burnout, ed, elective; for countries also doctors, nurses,
            intl_recruit; for regions also staff. "all" supports vacancy, burnout, ed, elective.

    Returns:
        One value per year plus summary figures.
    """
    kind, obj, e = _place(place)
    if e:
        return e
    if kind == "all":
        m, e = _metric(metric, {"vacancy", "burnout", "ed", "elective"})
        if e:
            return e
        series = {row["t"]: row.get(m) for row in DATA["series"]["overall_by_year"]}
        label, src = "all 212 regions (unweighted mean)", f"series.overall_by_year[].{m}"
    elif kind == "country":
        m, e = _metric(metric, COUNTRY_METRICS)
        if e:
            return e
        series = {y: _country_value(obj, m, y) for y in YEARS}
        label = obj["name"]
        src = f"countries[{obj['iso3']}].{'strain_by_year' if m == 'strain' else 'kpis_by_year'}"
    else:
        m, e = _metric(metric, REGION_METRICS)
        if e:
            return e
        series = {y: _region_value(obj, m, y) for y in YEARS}
        label, src = f"{obj['name']} ({obj['code']})", f"regions[{obj['code']}].{'strain_by_year' if m == 'strain' else 'trend'}"
    nd = _nd(m)
    pts = [(y, v) for y, v in sorted(series.items()) if v is not None]
    if not pts:
        return _err("No values for that metric and place.", "Try another metric.")
    first, last = pts[0], pts[-1]
    peak = max(pts, key=lambda p: p[1])
    low = min(pts, key=lambda p: p[1])
    note = {"ed": "Higher is better.", "elective": "Lower is better.",
            "strain": "Higher means more pressure on the workforce."}.get(m, "")
    return {"values": {"place": label, "metric": KPI_LABELS[m],
                       "by_year": [{"year": y, "value": rnd(v, nd)} for y, v in pts],
                       "first_year": first[0], "first_value": rnd(first[1], nd),
                       "last_year": last[0], "last_value": rnd(last[1], nd),
                       "change_first_to_last": rnd(last[1] - first[1], nd),
                       "peak_year": peak[0], "peak_value": rnd(peak[1], nd),
                       "lowest_year": low[0], "lowest_value": rnd(low[1], nd)},
            "source": src, "caveat": note}


@_safe
def rank(level: str, metric: str = "strain", year: int = 2024, country: Optional[str] = None,
         n: int = 5, order: str = "desc", flag: str = "") -> dict:
    """Rank countries or regions by a dashboard metric, e.g. the most strained regions in a country,
    the countries with the lowest ED performance, or all hotspot regions.

    Args:
        level: "countries" or "regions".
        metric: strain, vacancy, burnout, ed, elective; for countries also doctors, nurses,
            intl_recruit; for regions also staff. Defaults to strain.
        year: Year from 2018 to 2024. Defaults to 2024.
        country: Optional country name or ISO3 code; limits a region ranking to that country.
        n: How many to return (1 to 40). Defaults to 5.
        order: "desc" for highest first (default) or "asc" for lowest first.
        flag: Regions only: "hotspot" (top 20% strain that year) or "rising" (up 10+ points in two
            years) to keep only flagged regions. Leave empty for all.

    Returns:
        The top n rows with rank, name, code and value, and how many places were ranked.
    """
    level = _norm(level)
    if level in ("country", "regions", "region", "countries"):
        level = "countries" if level.startswith("countr") else "regions"
    else:
        return _err(f"Invalid level '{level}'.", "Use 'countries' or 'regions'.")
    m, e = _metric(metric, COUNTRY_METRICS if level == "countries" else REGION_METRICS)
    if e:
        return e
    y, e = _year(year)
    if e:
        return e
    order = _norm(order) or "desc"
    if order not in ("asc", "desc"):
        return _err(f"Invalid order '{order}'.", "Use 'desc' (highest first) or 'asc' (lowest first).")
    try:
        n = max(1, min(40, int(n)))
    except (TypeError, ValueError):
        n = 5
    flag = _norm(flag)
    if flag not in ("", "hotspot", "hotspots", "rising"):
        return _err(f"Invalid flag '{flag}'.", "Use 'hotspot', 'rising' or leave empty.")
    ys = str(y)
    rows = []
    if level == "countries":
        if country or flag:
            return _err("country and flag filters only apply to regions.", "Use level='regions'.")
        for iso, c in COUNTRIES.items():
            rows.append({"name": c["name"], "iso3": iso, "value": _country_value(c, m, y)})
        source = f"countries[].{'strain_by_year' if m == 'strain' else 'kpis_by_year'}.{ys}"
    else:
        cid = None
        if country:
            c, e = _country(country)
            if e:
                return e
            cid = c["country_id"]
        in_scope = 0
        for code, r in REGIONS.items():
            if cid is not None and r["country_id"] != cid:
                continue
            in_scope += 1
            if flag.startswith("hotspot") and not r["hotspot_by_year"][ys]:
                continue
            if flag == "rising" and not r["rising_by_year"][ys]:
                continue
            rows.append({"name": r["name"], "code": code, "value": _region_value(r, m, y)})
        source = f"regions[].{'strain_by_year' if m == 'strain' else 'trend'}.{ys}"
    rows = [x for x in rows if x["value"] is not None]
    rows.sort(key=lambda x: (-x["value"] if order == "desc" else x["value"], x["name"]))
    nd = _nd(m)
    out = [{"rank": i, **row, "value": rnd(row["value"], nd)} for i, row in enumerate(rows[:n], 1)]
    note = {"ed": "Higher ED 4-hour % is better.", "elective": "Shorter elective waits are better.",
            "strain": "Higher strain means more pressure on the workforce."}.get(m, "")
    rule = {"hotspot": "Hotspot = top 20% of all 212 regions by strain that year.",
            "hotspots": "Hotspot = top 20% of all 212 regions by strain that year.",
            "rising": "Rising = strain up more than 10 points in two years."}.get(flag)
    scope = (len(COUNTRIES) if level == "countries" else in_scope)
    return {"values": {"level": level, "metric": KPI_LABELS[m], "year": y, "order": order,
                       "filter": flag or None, "filter_rule": rule,
                       "places_in_scope": scope,
                       "places_matching_filter": len(rows) if flag else None,
                       "rows_returned": len(out), "rows": out},
            "source": source, "caveat": note}


def simulate_rows(place_regions: list, d: float) -> dict:
    """Shared simulator logic, identical to simRows + changes in dashboard.js:
    one region -> its own lookup row; several regions -> posts summed, and burnout/ED change
    from -d x beta with the bootstrap band ordered low to high."""
    sim = DATA["simulator"]
    rows = [_row_at(r["system_id"], d) for r in place_regions]
    posts = sum(r["posts_to_fill"] for r in rows)
    vacant = sum(r["vacant_now"] for r in rows)
    funded = sum(r["vacant_now"] / (r["v_now"] / 100) for r in rows if r["v_now"])
    capped = any(r["d_applied"] < d for r in rows)
    if len(rows) == 1:
        row = rows[0]
        b = (row["d_burnout"], row["d_burnout_p10"], row["d_burnout_p90"])
        e = (row["d_ed"], row["d_ed_p10"], row["d_ed_p90"])
    else:
        bb, be = sim["beta_b"], sim["beta_e"]
        b = (-d * bb["est"], min(-d * bb["p10"], -d * bb["p90"]), max(-d * bb["p10"], -d * bb["p90"]))
        e = (-d * be["est"], min(-d * be["p10"], -d * be["p90"]), max(-d * be["p10"], -d * be["p90"]))
    return {"posts": posts, "vacant": vacant, "funded": funded, "capped": capped, "burnout": b, "ed": e,
            "rows": rows}


@_safe
def simulate_vacancy_cut(place: str, points: float) -> dict:
    """The dashboard's vacancy slider: cut the vacancy rate by some points and get how many posts
    must be filled, the vacancy rate now, and the associated change in burnout (same year) and in
    next-year ED 4-hour %, with 80% uncertainty ranges. Also lists the regions with most posts.

    Args:
        place: A country (name or ISO3), a region (code such as GBR-R05), or "all" for every region.
        points: Vacancy-rate cut in percentage points, 0 to 5. Rounded to the nearest 0.5.

    Returns:
        Posts to fill (2024 base, head count), burnout and ED change with their ranges, and whether
        each range includes zero (then there is no clear association).
    """
    try:
        p = float(points)
    except (TypeError, ValueError):
        return _err(f"Invalid points '{points}'.", "Pass a number from 0 to 5.")
    if not 0 <= p <= 5:
        return _err(f"{p:g} points is outside the simulator range.", "Use a cut from 0 to 5 points.")
    d = math.floor(p * 2 + 0.5) / 2
    kind, obj, e = _place(place)
    if e:
        return e
    if kind == "all":
        regions, label, src = list(REGIONS.values()), f"all {len(REGIONS)} regions", "all"
    elif kind == "country":
        regions = [r for r in REGIONS.values() if r["country_id"] == obj["country_id"]]
        label, src = obj["name"], obj["iso3"]
    else:
        regions, label, src = [obj], f"{obj['name']} ({obj['code']})", obj["code"]
    s = simulate_rows(regions, d)
    b, ed = s["burnout"], s["ed"]
    sim = DATA["simulator"]
    top = sorted(zip(regions, s["rows"]), key=lambda t: -t[1]["posts_to_fill"])[:5]
    values = {
        "place": label, "level": kind, "regions": len(regions), "points": d, "base_year": sim["year"],
        "posts_to_fill": rnd(s["posts"], 0), "vacant_posts_now": rnd(s["vacant"], 0),
        "vacancy_now_pct": rnd(100 * s["vacant"] / s["funded"]) if s["funded"] else None,
        "burnout_change": rnd(b[0], 2), "burnout_range": [rnd(b[1], 2), rnd(b[2], 2)],
        "burnout_zero_in_range": b[1] <= 0 <= b[2],
        "ed_change_points": rnd(ed[0], 2), "ed_range": [rnd(ed[1], 2), rnd(ed[2], 2)],
        "ed_zero_in_range": ed[1] <= 0 <= ed[2],
        "band_meaning": sim["band_meaning"],
    }
    if kind == "region":
        values["vacancy_after_pct"] = rnd(s["rows"][0]["v_new"])
    elif d > 0:
        values["regions_with_most_posts"] = [{"region": r["name"], "code": r["code"], "vacancy_now_pct": rnd(x["v_now"]),
                                              "posts_to_fill": rnd(x["posts_to_fill"], 0)} for r, x in top]
    notes = ["Within-country association in synthetic data, not a proven effect.",
             "Posts are a head count; funded posts held constant; vacancy never set below 0.5%."]
    if d != p:
        notes.append(f"Rounded {p:g} to {d:g} points: the simulator moves in 0.5-point steps.")
    if s["capped"]:
        notes.append("In at least one region the cut is larger than its vacancy rate allows, so it stops at 0.5%.")
    return {"values": values, "source": f"simulator.by_region[{src}][d={d:g}], simulator.beta_b, simulator.beta_e",
            "caveat": " ".join(notes)}


@_safe
def recruitment_check(country: str = "all", include_simulated: bool = False) -> dict:
    """International-recruitment flags. For one country: dependent (top quarter for doctors
    trained abroad) or vulnerable (fewer than 1 doctor per 1,000), with the recommendation.
    For "all": the lists of dependent and vulnerable countries.

    Args:
        country: Country name or ISO3 code, or "all" for the full lists.
        include_simulated: If true, also return the team's simulated recruitment flows: where a
            destination's foreign-trained doctors come from, or which dependent countries draw on
            a source. These are simulated assumptions, not official data.

    Returns:
        The flags, thresholds, recommendation and, if asked, the simulated flows.
    """
    meta = DATA.get("recruitment_meta", {})
    rules = {"dependent_rule": meta.get("dependent_rule"), "dependent_threshold_pct": rnd(meta.get("dependent_threshold_pct"), 2),
             "vulnerable_rule": meta.get("vulnerable_rule"), "year": meta.get("year", LATEST)}
    framing = "Framed by the WHO Global Code of Practice on the International Recruitment of Health Personnel."
    if _norm(country) in ("", "all", "everywhere", "all countries"):
        flags = DATA.get("recruitment_flags", [])
        dep = sorted((f for f in flags if f["dependent"]), key=lambda f: -f["intl_recruit_pct"])
        vul = sorted((f for f in flags if f["vulnerable"]), key=lambda f: f["doctors_per_1000"])
        return {"values": {**rules,
                           "dependent": [{"country": f["country_name"], "intl_recruit_pct": rnd(f["intl_recruit_pct"])} for f in dep],
                           "vulnerable": [{"country": f["country_name"], "doctors_per_1000": rnd(f["doctors_per_1000"], 2)} for f in vul]},
                "source": "recruitment_flags, recruitment_meta", "caveat": framing}
    c, e = _country(country)
    if e:
        return e
    f = FLAGS[c["iso3"]]
    values = {"country": f["country_name"], "iso3": f["iso3"], **rules,
              "dependent": f["dependent"], "vulnerable": f["vulnerable"],
              "intl_recruit_pct": rnd(f["intl_recruit_pct"]), "doctors_per_1000": rnd(f["doctors_per_1000"], 2),
              "recommendation": f["recommendation"]}
    out = {"values": values, "source": f"recruitment_flags[{c['iso3']}], recruitment_meta", "caveat": framing}
    if str(include_simulated).strip().lower() in ("true", "1", "yes"):
        flows = DATA.get("recruitment_flows") or {}
        sources = sorted((r for r in flows.get("rows", []) if r["destination_country_id"] == c["country_id"]),
                         key=lambda r: -r["share_of_intl_trained_doctors_pct"])[:6]
        exp = next((x for x in flows.get("exposure", {}).get("rows", []) if x["source_country_id"] == c["country_id"]), {})
        values["simulated_flows"] = {
            "label": "simulated assumption (team-made, not observed migration)",
            "top_sources_of_its_foreign_trained_doctors": [
                {"country": r["source_country"], "share_pct": rnd(r["share_of_intl_trained_doctors_pct"])} for r in sources],
            "dependent_countries_drawing_on_it": [
                {"country": d["destination"], "share_of_their_foreign_trained_doctors_pct": rnd(d["share_pct"])}
                for d in exp.get("dependent_destinations", [])],
        }
        out["provenance"] = SIMULATED
        out["source"] += ", recruitment_flows (simulated)"
    return out


@_safe
def explain_prediction(region: str) -> dict:
    """Explain a region's model-predicted 2025 ED 4-hour %: which inputs pushed the prediction up
    or down (feature contributions). There is no observed 2025 value, and the model did not beat
    the simple baseline, so this is illustrative.

    Args:
        region: Region code such as "GBR-R05", or the region name.

    Returns:
        The prediction, the observed 2024 value, and the top factors with their effect in points.
    """
    r, e = _region(region)
    if e:
        return e
    shap = DATA.get("shap", {})
    ex = shap.get("by_region", {}).get(str(r["system_id"]))
    if not ex:
        return _err("No prediction explanation is available.", "Rerun run_all.py.")
    top = sorted(ex["contribs"], key=lambda x: -abs(x["value"]))[:5]
    obs = _region_value(r, "ed", LATEST)
    mode = DATA.get("validation", {}).get("headline_mode")
    return {
        "values": {
            "region": r["name"], "code": r["code"],
            "predicted_ed_4hr_pct_2025": rnd(ex["prediction"]),
            f"observed_ed_4hr_pct_{LATEST}": rnd(obs),
            "top_factors": [{"factor": FEATURE_LABEL.get(t["feature"], t["feature"]),
                             "effect_points": rnd(t["value"], 2)} for t in top],
            "method": shap.get("method"), "label": shap.get("label"),
        },
        "source": f"shap.by_region[{r['system_id']}]",
        "caveat": ("The prediction model did not beat a simple baseline, so this is illustrative, not a forecast to plan on."
                   if mode == "descriptive" else "Model explanation, not a cause."),
    }


MODEL_TOPICS = ("accuracy", "limits", "associations", "strain_method", "posts_method",
                "recruitment_method", "importance", "assumptions", "data")


@_safe
def model_facts(topic: str) -> dict:
    """Facts about the models, methods and data, for accuracy, limits and "how was this made" questions.

    Args:
        topic: One of
            "accuracy" (validation against baselines, incl. where models did not beat them, and
                whether elective waits or burnout can be predicted),
            "limits" (what the data can and cannot show),
            "associations" (vacancy-burnout and vacancy-ED slopes and correlations),
            "strain_method" (how the strain index, hotspots and rising flags are built),
            "posts_method" (the posts-to-fill formula behind the slider),
            "recruitment_method" (dependent/vulnerable rules and WHO Code framing),
            "importance" (which inputs the ED model relies on most),
            "assumptions" (the team's stated assumptions), or
            "data" (what the dataset is).

    Returns:
        The facts for that topic with their source.
    """
    topic = _key(topic)
    topic = {"slopes": "associations", "correlation": "associations", "correlations": "associations",
             "strain": "strain_method", "posts": "posts_method", "simulator": "posts_method",
             "recruitment": "recruitment_method", "shap": "importance", "features": "importance",
             "validation": "accuracy", "model": "accuracy", "dataset": "data"}.get(topic, topic)
    v = DATA.get("validation", {})
    sim = DATA.get("simulator", {})
    if topic == "accuracy":
        labels = {"ed_next": "next-year ED 4-hour %", "burnout_next": "next-year burnout",
                  "elective_next": "next-year elective wait"}
        out = {"headline_mode": v.get("headline_mode"),
               "sign_note": "Positive change_vs_strongest_baseline_pct = model error smaller than the baseline's "
                            "(better); negative = worse."}
        for target, label in labels.items():
            g = v["gate"][target]
            best = next((r for r in v.get("summary", []) if r["target"] == target and r["split"] == "loco"
                         and r["model"] == g["best_model"]), {})
            base = next((r for r in v.get("summary", []) if r["target"] == target and r["split"] == "loco"
                         and r["model"] == g["strongest_baseline"]), {})
            out[target] = {"target": label, "best_model": MODEL_LABEL.get(g["best_model"], g["best_model"]),
                           "strongest_baseline": MODEL_LABEL.get(g["strongest_baseline"], g["strongest_baseline"]),
                           "change_vs_strongest_baseline_pct": rnd(g["mae_improvement_pct"]),
                           "beats_strongest_baseline": g["beats_strongest_baseline"],
                           "best_model_mae_held_out_countries": rnd(best.get("pooled_mae"), 2),
                           "baseline_mae_held_out_countries": rnd(base.get("pooled_mae"), 2),
                           "best_model_median_r2_held_out_countries": rnd(best.get("median_fold_r2"), 2)}
        return {"values": out, "source": "validation.gate, validation.summary",
                "caveat": " ".join(v.get("notes", []))}
    if topic == "limits":
        notes = DATA.get("data_notes", {})
        return {"values": {"can_show": notes.get("can_show", []), "cannot_show": notes.get("cannot_show", []),
                           "footer": FOOTER}, "source": "data_notes, meta.footer"}
    if topic == "associations":
        def pack(b):
            lo, hi = min(b["p10"], b["p90"]), max(b["p10"], b["p90"])
            return {"est": rnd(b["est"], 2), "p10": rnd(lo, 2), "p90": rnd(hi, 2),
                    "range_includes_zero": lo <= 0 <= hi, "meaning": b["meaning"]}
        corr = [{"metric": h["metric"], "r": h["value"]} for h in DATA.get("headline_numbers", [])
                if str(h["metric"]).startswith("corr(")]
        return {"values": {"vacancy_and_burnout_slope": pack(sim["beta_b"]),
                           "vacancy_and_next_year_ed_slope": pack(sim["beta_e"]),
                           "pooled_burnout_slope_not_within_country": rnd(sim.get("pooled_burnout_slope"), 2),
                           "regressions": [{"model": s["model"], "term": s["term"], "coef": rnd(s["coef"], 3),
                                            "ci95": [rnd(s["ci_low"], 3), rnd(s["ci_high"], 3)], "n": s["n"]}
                                           for s in v.get("slopes", [])],
                           "correlations": corr, "band_meaning": sim.get("band_meaning")},
                "source": "simulator.beta_b, simulator.beta_e, validation.slopes, headline_numbers",
                "caveat": "Within-country associations with country-clustered errors, not proven effects."}
    if topic == "strain_method":
        s = DATA.get("strain", {})
        return {"values": {"method": s.get("method"), "country_score": s.get("weights_used_in_ui"),
                           "caveat": s.get("caveat"), "pca_loadings": s.get("pca_loadings"),
                           "spearman_equal_vs_pca": rnd(s.get("spearman_equal_vs_pca"), 2),
                           "robustness_note": s.get("robustness_note"),
                           "hotspot_rule": "Top 20% of all regions by strain that year.",
                           "rising_rule": "Strain up more than 10 points in two years.",
                           "country_bands": "Ranks 1-11 higher strain (top third), 12-21 middle third, 22-32 lower third."},
                "source": "strain"}
    if topic == "posts_method":
        return {"values": {"formula": ("Filled posts F = (doctors + nurses per 1,000) x population in thousands. "
                                       "Funded posts P = F / (1 - v). Vacant now = P x v. Posts to fill after a cut of "
                                       "d points = P x (v - v_new), where v_new = max(v - d, 0.5%)."),
                           "burnout_change": "-d x within-country slope of burnout on vacancy",
                           "ed_change": "-d x within-country slope of next-year ED 4-hour share on vacancy",
                           "base_year": sim.get("year"), "steps": sim.get("steps"),
                           "band_meaning": sim.get("band_meaning")},
                "source": "simulator, dashboard method notes"}
    if topic == "recruitment_method":
        m = DATA.get("recruitment_meta", {})
        return {"values": {**m, "framing": "WHO Global Code of Practice on the International Recruitment of Health "
                                           "Personnel: dependent countries are advised to train and retain domestically; "
                                           "vulnerable countries should not be actively recruited from.",
                           "simulated_flows": "The source-country mix is simulated by the team and illustrative only."},
                "source": "recruitment_meta"}
    if topic == "importance":
        sh = DATA.get("shap", {})
        return {"values": {"model": MODEL_LABEL.get(sh.get("model"), sh.get("model")), "method": sh.get("method"),
                           "label": sh.get("label"),
                           "ranking": [{"feature": FEATURE_LABEL.get(g["feature"], g["feature"]),
                                        "importance": rnd(g["mean_abs"], 2)} for g in sh.get("global", [])]},
                "source": "shap.global"}
    if topic == "assumptions":
        return {"values": [{"name": a["name"], "value": a["value"], "unit": a["unit"], "provenance": a["provenance"]}
                           for a in DATA.get("assumptions", [])], "source": "assumptions"}
    if topic == "data":
        return {"values": {"description": "10Alytics synthetic dataset (fictional regions; not real health-system data).",
                           "countries": len(COUNTRIES), "regions": len(REGIONS),
                           "first_year": YEARS[0], "last_year": YEARS[-1], "footer": FOOTER,
                           "tables": "country (32), health_system regions (212), quarterly performance (5,936 rows), "
                                     "annual workforce survey (1,484 rows)",
                           "pandemic_phases": "Pre-Pandemic 2018 Q1-2020 Q1, Acute 2020 Q2-2021 Q3, "
                                              "Recovery 2021 Q4-2022 Q4, Post-Pandemic 2023 Q1-2024 Q4",
                           "simulated_files": "Team-made SIMULATED_SUPPLEMENTARY files (recruitment flows, costs, "
                                              "salaries, turnover, AI adoption) are kept separate and labelled.",
                           "headline_mode": v.get("headline_mode"), "generated_at": META.get("generated_at")},
                "source": "meta, countries, regions"}
    return _err(f"Unknown topic '{topic}'.", f"Use one of: {', '.join(MODEL_TOPICS)}.")


_STOP = {"the", "and", "what", "was", "were", "is", "in", "of", "a", "an", "for", "to", "how", "did", "does", "by",
         "mean", "average", "value", "number", "show", "me", "tell", "vs"}


@_safe
def lookup_headline(query: str) -> dict:
    """Look up the team's 96 pre-computed headline figures from the analytical report: overall
    averages by year and pandemic phase, correlations, UK vs EU comparisons, ICU and respiratory
    trends, elective-wait recovery, spending, disease prevalence by region, implied vacant posts.

    Args:
        query: Free text such as "burnout 2018", "ED pandemic", "UK EU spend", "ICU acute",
            "correlation vacancy burnout" or "cancer income".

    Returns:
        Up to 8 matching headline rows with value, unit, filter and method.
    """
    words = [w for w in re.findall(r"[a-z]+|\d{4}", _norm(query)) if w not in _STOP]
    if not words:
        return _err("Empty query.", "Try words such as 'burnout 2018' or 'ED pandemic'.")
    syn = {"ed": "ed_4hr", "emergency": "ed_4hr", "vacancies": "vacancy", "waits": "elective",
           "wait": "elective", "spending": "spend", "uk": "uk", "eu": "eu-member", "deaths": "mortality",
           "heart": "cardiovascular", "correlation": "corr", "posts": "vacant"}
    scored = []
    for h in DATA.get("headline_numbers", []):
        text = _norm(f"{h['metric']} {h['filter']} {h['method']}")
        s = sum(1 for w in words if w in text or syn.get(w, "\0") in text)
        if s:
            scored.append((s, h))
    if not scored:
        return _err(f"No headline figure matches '{query}'.", "Try query_data for a custom figure.")
    scored.sort(key=lambda t: -t[0])
    best = scored[0][0]
    rows = [{"metric": h["metric"], "value": h["value"], "unit": h["unit"], "filter": h["filter"]}
            for s, h in scored if s >= max(1, best - 1)][:8]
    return {"values": rows, "source": "headline_numbers (data/processed/headline_numbers.csv)"}


@_safe
def query_data(measure: str, group_by: str = "none", where: str = "", agg: str = "mean",
               n: int = 15, order: str = "desc") -> dict:
    """Compute any figure from the raw 10Alytics tables: average, median, min, max, sum or count
    of a measure, optionally grouped and filtered. Use it for anything the other tools don't cover:
    ICU occupancy, beds, spending, mortality, excess deaths, readmissions, length of stay, disease
    prevalence, hospitals, population, quarterly or pandemic-phase figures, group comparisons
    (income group, WHO region, healthcare model, EU/OECD, area type), and the team's simulated
    extras (turnover, salaries, recruitment cost, AI adoption: label these as simulated).

    Args:
        measure: Column name, e.g. icu_occupancy_pct, ed_4hr_pct, elective_wait_weeks,
            health_spend_per_capita_usd, beds_per_1000, excess_mortality_per_100k, mortality_per_1000,
            readmission_30d_pct, avg_length_of_stay_days, cardiovascular_prevalence_pct,
            diabetes_prevalence_pct, cancer_incidence_per_100k, respiratory_illness_pct,
            doctors_per_1000, nurses_per_1000, vacancy_rate_pct, burnout_index,
            international_recruit_pct, population_thousands, hospitals_count, population_millions,
            turnover_rate_pct, avg_doctor_salary_usd, recruit_cost_per_doctor_usd, ...
            Short names such as "icu", "spend", "beds" also work.
        group_by: none (one overall figure), country, region, year, quarter, phase (pandemic phase),
            income_group, who_region, healthcare_model, area_type, eu_member or oecd_member.
        where: Optional filters as "key=value; key=value", e.g. "country=UK; year=2024",
            "phase=Acute Pandemic", "income_group=Low income", "eu_member=true", "year=2019,2024".
        agg: mean (default; unweighted mean of region rows), median, min, max, sum or count.
        n: Maximum groups to return (1 to 40). Defaults to 15.
        order: "desc" (highest first, default), "asc", or "key" (sorted by group name, e.g. years in order).

    Returns:
        One row per group with the value and how many rows went into it.
    """
    m, e = _measure(measure)
    if e:
        return e
    g = GROUP_ALIASES.get(_key(group_by), _key(group_by))
    if g not in GROUPS:
        return _err(f"Unknown group_by '{group_by}'.", f"Use one of: {', '.join(sorted(GROUPS))}.")
    filters, e = _parse_where(where)
    if e:
        return e
    how = _norm(agg) or "mean"
    if how not in ("mean", "median", "min", "max", "sum", "count"):
        return _err(f"Unknown agg '{agg}'.", "Use mean, median, min, max, sum or count.")
    order = _norm(order) or "desc"
    try:
        n = max(1, min(40, int(n)))
    except (TypeError, ValueError):
        n = 15
    table, unit, nd, desc = MEASURES[m]
    static = table in ("region", "country", "sim_country")
    if "country" in filters:
        c, err = _country(filters["country"])
        if err:
            return err
    notes = []
    if static and (g in ("year", "quarter", "phase") or {"year", "quarter", "phase"} & set(filters)):
        notes.append(f"{m} does not change over time in the data; year/quarter/phase were ignored.")
        filters = {k: v for k, v in filters.items() if k not in ("year", "quarter", "phase")}
        if g in ("year", "quarter", "phase"):
            g = "none"
    if table in ("country", "sim_country") and (g in ("region", "area_type") or {"region", "area_type"} & set(filters)):
        return _err(f"{m} is a country-level measure.", "Group or filter by country-level fields only.")
    rows = [r for r in _raw()[table] if all(_match_filter(r, k, v) for k, v in filters.items())]
    groups: dict = {}
    for r in rows:
        val = r.get(m)
        if val is None:
            continue
        groups.setdefault(_group_key(r, g), []).append(val)
    if not groups:
        return _err("No rows match those filters.", "Check the filter values (e.g. phase=Acute Pandemic, year=2024).")
    out = [{"group": k, "value": _agg(vals, how), "rows": len(vals)} for k, vals in groups.items()]
    if order == "key":
        out.sort(key=lambda x: str(x["group"]))
    else:
        out.sort(key=lambda x: (-x["value"] if order != "asc" else x["value"]))
    total = len(out)
    out = [{**x, "value": rnd(x["value"], 0 if how == "count" else nd)} for x in out[:n]]
    if how == "sum" and table in ("performance", "workforce", "sim_workforce"):
        notes.append("Sum adds up rows (region-quarters or region-years); usually mean is what you want.")
    grain = {"performance": "region-quarter", "workforce": "region-year (annual staff survey, Q4)",
             "region": "region", "country": "country", "sim_workforce": "region-year",
             "sim_country": "country"}[table]
    res = {"values": {"measure": m, "description": desc, "unit": unit, "agg": how, "group_by": g,
                      "filters": filters, "row_grain": grain, "groups_total": total, "rows": out},
           "source": f"data/{'simulated' if table.startswith('sim') else 'official'} {table} table"}
    if notes:
        res["caveat"] = " ".join(notes)
    if table.startswith("sim"):
        res["provenance"] = SIMULATED
        res["caveat"] = (res.get("caveat", "") + " Simulated assumption made by the team, not official data.").strip()
    return res


@_safe
def correlate(measure_x: str, measure_y: str, where: str = "", within_country: bool = False,
              lag_years: int = 0) -> dict:
    """Pearson correlation between two measures across region-years (quarterly measures are
    averaged to the year first), optionally filtered, within countries, or with measure_y taken
    lag_years later. Describes association only, never cause.

    Args:
        measure_x: First measure (same names as query_data), e.g. vacancy_rate_pct.
        measure_y: Second measure, e.g. icu_occupancy_pct or burnout_index.
        where: Optional filters as in query_data, e.g. "income_group=High income".
        within_country: If true, remove each country's own average first (within-country association).
        lag_years: 0 (same year, default) or 1 (measure_y the following year).

    Returns:
        r, the number of region-years, and a plain-language strength label.
    """
    mx, e = _measure(measure_x)
    if e:
        return e
    my, e = _measure(measure_y)
    if e:
        return e
    filters, e = _parse_where(where)
    if e:
        return e
    try:
        lag = int(lag_years)
    except (TypeError, ValueError):
        lag = 0
    if lag not in (0, 1):
        return _err("lag_years must be 0 or 1.", "Use 0 for the same year, 1 for the following year.")

    def yearly(m):
        table = MEASURES[m][0]
        acc: dict = {}
        for r in _raw()[table]:
            if r.get(m) is None:
                continue
            if not all(_match_filter(r, k, v) for k, v in filters.items() if k not in ("year",)):
                continue
            if table in ("country", "sim_country"):
                key = ("C", r["iso3"])
            elif table == "region":
                key = ("R", r["region"])
            else:
                key = (r["region"], r["year"])
            acc.setdefault(key, [r["iso3"], []])[1].append(r[m])
        return {k: (v[0], sum(v[1]) / len(v[1])) for k, v in acc.items()}, table

    xs, tx = yearly(mx)
    ys, ty = yearly(my)
    years_ok = None
    if "year" in filters:
        years_ok = {int(float(x)) for x in re.split(r"[,|]", filters["year"]) if x.strip()}
    pairs = []
    for (reg, yr), (iso, xv) in xs.items():
        if tx in ("region", "country", "sim_country"):
            break
        if years_ok and yr not in years_ok:
            continue
        key = (reg, yr + lag)
        if ty in ("country", "sim_country"):
            yv = ys.get(("C", iso))
        elif ty == "region":
            yv = ys.get(("R", reg))
        else:
            yv = ys.get(key)
        if yv is not None:
            pairs.append((iso, xv, yv[1]))
    if tx in ("region", "country", "sim_country"):
        return _err(f"{mx} does not vary over time; put the time-varying measure first.",
                    "Swap measure_x and measure_y, or use query_data grouped by country.")
    if len(pairs) < 10:
        return _err("Too few matching region-years to correlate.", "Loosen the filters.")
    if str(within_country).strip().lower() in ("true", "1", "yes"):
        by: dict = {}
        for iso, a, b in pairs:
            by.setdefault(iso, []).append((a, b))
        means = {iso: (sum(a for a, _ in v) / len(v), sum(b for _, b in v) / len(v)) for iso, v in by.items()}
        pairs = [(iso, a - means[iso][0], b - means[iso][1]) for iso, a, b in pairs]
    xa = [p[1] for p in pairs]
    ya = [p[2] for p in pairs]
    mx_, my_ = sum(xa) / len(xa), sum(ya) / len(ya)
    sxy = sum((a - mx_) * (b - my_) for a, b in zip(xa, ya))
    sxx = sum((a - mx_) ** 2 for a in xa)
    syy = sum((b - my_) ** 2 for b in ya)
    if not sxx or not syy:
        return _err("One measure does not vary in this selection.", "Loosen the filters or turn off within_country.")
    r = sxy / math.sqrt(sxx * syy)
    a = abs(r)
    strength = ("very weak or none" if a < 0.1 else "weak" if a < 0.3 else "moderate" if a < 0.5
                else "strong" if a < 0.7 else "very strong")
    res = {"values": {"measure_x": mx, "measure_y": my, "r": rnd(r, 2), "region_years": len(pairs),
                      "direction": "move together" if r > 0 else "move in opposite directions",
                      "strength": strength, "within_country": str(within_country).lower() in ("true", "1", "yes"),
                      "lag_years": lag, "filters": filters},
           "source": "data/official (and simulated, if used) tables, region-year means",
           "caveat": "Correlation in synthetic data: an association, not a cause."}
    if MEASURES[mx][0].startswith("sim") or MEASURES[my][0].startswith("sim"):
        res["provenance"] = SIMULATED
        res["caveat"] += " Uses a simulated assumption made by the team."
    return res


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FREE_CONSTANTS = {100.0, 1000.0, 100000.0}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError("Only numbers, + - * / and brackets are allowed.")


@_safe
def calculate(expression: str) -> dict:
    """Do arithmetic on figures that earlier tools returned in this conversation: differences,
    ratios, percentage changes, totals (e.g. "(70.3 - 81.1) / 81.1 * 100"). Every number in the
    expression must come from an earlier tool result (or be 100, 1000, or a count up to 10).
    Use this instead of doing maths in your head.

    Args:
        expression: Arithmetic with numbers, + - * / and brackets only.

    Returns:
        The result rounded to 2 decimals (and to 1 and 0 decimals).
    """
    expr = str(expression or "").replace("−", "-").replace(",", "")
    if not expr.strip() or len(expr) > 200:
        return _err("Empty or too long expression.", "Pass a short expression such as (63.7 - 58.1).")
    tree = ast.parse(expr, mode="eval")
    from guard import _supported, allowed_values  # local import keeps tools.py usable on its own
    trace = TRACE.get()
    if trace is not None:
        allowed = allowed_values(trace)
        bad = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                val = abs(float(node.value))
                if val in _FREE_CONSTANTS:
                    continue
                if not _supported(Decimal(repr(val)).normalize(), allowed):
                    bad.append(repr(node.value))
        if bad:
            return _err(f"These numbers did not come from an earlier tool result: {', '.join(bad)}.",
                        "Look the figures up first, then calculate with the values the tools returned.")
    result = _eval(tree)
    if math.isinf(result) or math.isnan(result):
        return _err("The calculation has no finite result.", "Check for division by zero.")
    return {"values": {"expression": expression, "result": rnd(result, 2), "result_1dp": rnd(result, 1),
                       "result_0dp": rnd(result, 0)},
            "source": "calculate (arithmetic on earlier tool values)"}


TOOL_FUNCTIONS = [find_place, get_country, get_region, get_trend, rank, simulate_vacancy_cut, recruitment_check,
                  explain_prediction, model_facts, lookup_headline, query_data, correlate, calculate]


# ------------------------------------------------------------- display helpers

def summarize(result: dict, limit: int = 4) -> str:
    """Short 'key values · source' line for the "How I got this" trace."""
    if not isinstance(result, dict):
        return str(result)[:120]
    if "error" in result:
        return f"error: {result['error']}"
    v = result.get("values")
    parts = []
    if isinstance(v, list):
        for item in v[:3]:
            if isinstance(item, dict):
                label = item.get("name") or item.get("metric") or item.get("country") or ""
                val = item.get("value", item.get("code", item.get("iso3", "")))
                parts.append(f"{label} {val}".strip())
    elif isinstance(v, dict):
        lst = next((v[k] for k in ("rows", "by_year") if isinstance(v.get(k), list)), None)
        if lst is not None:
            for r in lst[:3]:
                label = r.get("name") or r.get("group") or r.get("year")
                parts.append(f"{label} {r.get('value')}")
        else:
            for key, val in v.items():
                if isinstance(val, bool) or isinstance(val, (int, float)) or (isinstance(val, str) and len(val) <= 40):
                    parts.append(f"{key.replace('_', ' ')}: {val}")
                elif isinstance(val, list) and val and all(isinstance(x, (int, float)) for x in val):
                    parts.append(f"{key.replace('_', ' ')}: {val[0]} to {val[-1]}")
                if len(parts) >= limit:
                    break
    return " · ".join(p for p in [", ".join(str(x) for x in parts), result.get("source", "")] if p)


def flatten(result: dict, prefix: str = "") -> list:
    """(field, value) pairs of the scalar values in a tool result, for the blocked-answer table."""
    out = []
    v = result.get("values") if isinstance(result, dict) and not prefix else result

    def walk(obj, path):
        if isinstance(obj, dict):
            for k, x in obj.items():
                if k in ("country_id", "system_id"):
                    continue
                walk(x, f"{path}.{k}" if path else k)
        elif isinstance(obj, list):
            for i, x in enumerate(obj[:8]):
                walk(x, f"{path}[{i}]")
        elif isinstance(obj, (int, float, bool)) or (isinstance(obj, str) and len(obj) <= 60):
            out.append((path, obj))
    walk(v, prefix)
    return out
