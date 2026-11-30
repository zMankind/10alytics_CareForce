"""Guards on every Ask CareForce answer (Nahom.md section 7).

Number guard: every figure in the answer must come from this turn's tool results (or an earlier,
already-checked turn), the user's own words, a year 2018-2025, or a small count (0-10). A figure
counts as supported if a tool value rounds to it at the precision the answer uses, so "74" and
"74.0" both match 73.9995, and "1.9 points lower" matches -1.91.

Wording guard: no causal language. Relationships are "associated with", never "causes".
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CAUSAL = re.compile(r"\b(causes?|caused|drives?|driven|leads? to|impact of|because of)\b", re.IGNORECASE)
# Disclaimers are fine: "not a cause", "rather than direct cause", "not proven causes", "cause and effect".
NEGATED = re.compile(r"\b(?:not|n't|never|no|rather than|instead of|than)\s+(?:(?:a|an|any|the|direct|proven|"
                     r"proof of|necessarily|clear|real)\s+){0,3}(?:causes?|caused|drives?|driven|leads? to)\b"
                     r"|\bcause[- ]and[- ]effect\b", re.IGNORECASE)
# A number not glued to a letter or dot on its left (so GBR-R05 and v2.0 are skipped).
# Minus: ASCII hyphen or Unicode minus, only when nothing word-like precedes it
# (so "2018-2024" reads as two years, "range -2.05" as a negative number).
_NUM = re.compile(r"(?<![\w.,])[-−]?\d[\d,]*(?:\.\d+)?")
_THOUSANDS = re.compile(r"^\d{1,3}(,\d{3})+$")
IGNORE_KEYS = {"country_id", "system_id"}


def extract_numbers(text: str) -> list[tuple[Decimal, str]]:
    """Numbers in text as (Decimal, raw). Handles 1,780  −1.91  13.6%  0.95."""
    out = []
    for m in _NUM.finditer(text or ""):
        raw = m.group(0).rstrip(",")
        sign = -1 if raw[:1] in "-−" else 1
        body = raw.lstrip("-−")
        int_part, _, frac = body.partition(".")
        pieces = [body] if "," not in int_part or _THOUSANDS.match(int_part) else int_part.split(",")
        for piece in pieces:
            piece = piece.replace(",", "")
            if not piece:
                continue
            try:
                out.append((Decimal(piece) * sign, raw))
            except InvalidOperation:
                continue
    return out


def _decimals(d: Decimal) -> int:
    return max(0, -d.as_tuple().exponent)


def _round(x: float, nd: int) -> Decimal:
    return Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP)


def _collect(obj, out: set) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k not in IGNORE_KEYS:
                _collect(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect(v, out)
    elif isinstance(obj, bool):
        return
    elif isinstance(obj, (int, float)):
        out.add(abs(float(obj)))
    elif isinstance(obj, str):
        for d, _ in extract_numbers(obj):
            out.add(abs(float(d)))


def allowed_values(trace: list, question: str = "", history: list | None = None) -> set:
    vals: set = set()
    for t in trace or []:
        _collect(t.get("result", {}), vals)
    for d, _ in extract_numbers(question):
        vals.add(abs(float(d)))
    for turn in history or []:
        content = turn.get("content", "") if isinstance(turn, dict) else ""
        if isinstance(content, str):
            for d, _ in extract_numbers(content):
                vals.add(abs(float(d)))
    return vals


def _supported(n: Decimal, vals: set) -> bool:
    a = abs(n)
    if a == a.to_integral_value() and (a <= 10 or 2018 <= a <= 2025):
        return True
    k = _decimals(a)
    return any(_round(v, k) == a for v in vals)


def causal_terms(text: str) -> list:
    """Causal wording in text, ignoring disclaimers such as "not a proven cause"."""
    return sorted({m.group(0).lower() for m in CAUSAL.finditer(NEGATED.sub(" ", text or ""))})


def check_answer(answer: str, trace: list, question: str = "", history: list | None = None) -> dict:
    """Return {"passed", "unsupported": [...], "causal": [...], "reason", "message"}."""
    vals = allowed_values(trace, question, history)
    unsupported = []
    for n, raw in extract_numbers(answer):
        if not _supported(n, vals) and raw not in unsupported:
            unsupported.append(raw)
    causal = causal_terms(answer)
    msgs = []
    if unsupported:
        msgs.append(f"These figures did not come from a tool: {', '.join(unsupported)}. "
                    "Rewrite the answer using only tool values.")
    if causal:
        msgs.append(f"Avoid causal wording ({', '.join(repr(c) for c in causal)}). "
                    "Say 'is associated with' or 'moves with' instead.")
    reason = "number" if unsupported else ("wording" if causal else None)
    return {"passed": not msgs, "reason": reason, "unsupported": unsupported, "causal": causal,
            "message": " ".join(msgs)}
