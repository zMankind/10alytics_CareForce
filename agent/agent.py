"""Ask CareForce agent: an LLM (Gemini or Claude) + read-only tools + guards (Nahom.md section 5).

    python agent/agent.py "How many posts would Kenya need to fill to cut vacancies by 2 points?"

Provider: Gemini only. The key is read ONLY from GEMINI_API_KEY in the .env file at the repo root
(never from shell environment variables). Needs the google-genai package. Model: CF_GEMINI_MODEL.
"""
from __future__ import annotations

import functools
import inspect
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import anthropic  # noqa: E402
    from anthropic import beta_tool  # noqa: E402
except ImportError:                       # Gemini-only installs
    anthropic = None
    beta_tool = None
try:
    from google import genai  # noqa: E402
    from google.genai import errors as genai_errors  # noqa: E402
    from google.genai import types as genai_types  # noqa: E402
except ImportError:                       # Claude-only installs
    genai = genai_errors = genai_types = None

import tools as T  # noqa: E402
from guard import check_answer  # noqa: E402
from prompts import SYSTEM_PROMPT  # noqa: E402

MODEL = "claude-opus-5-5"
# Tried in order; a model that is overloaded, retired or not enabled for the key falls through to the next.
# CF_GEMINI_MODEL (comma-separated) overrides the list.
GEMINI_MODELS = [m.strip() for m in os.environ.get(
    "CF_GEMINI_MODEL", "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.8-flash").split(",") if m.strip()]
GEMINI_MODEL = GEMINI_MODELS[0]
GEMINI_FALLBACK_CODES = {404, 403, 429, 500, 503, 504}
_used = {"model": GEMINI_MODEL}
GEMINI_MAX_TOKENS = 16384
MAX_TOKENS = 16000
EFFORT = os.environ.get("CF_ASK_EFFORT", "medium")      # try "low" only if the golden eval still passes
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_ITERATIONS = 8
TIMEOUT_S = 60
MAX_QUESTION_CHARS = 500
MAX_TURNS = 6                                            # history kept: 6 turns = 12 messages
BLOCKED_TEXT = "I couldn't phrase this safely; here are the numbers I found."
REFUSAL_TEXT = "I can't answer that one."

# "Show me" links come only from this allow-list, never from model output (Nahom.md 7.3).
ANCHORS = {
    "simulate_vacancy_cut": ("Open the vacancy slider", "#simulator"),
    "recruitment_check": ("See the recruitment check", "#recruitment"),
    "model_facts": ("See the model card", "#model"),
    "explain_prediction": ("See the model card", "#model"),
    "rank": ("Open the country ranking", "#countries"),
    "get_trend": ("See the overview charts", "#overview"),
    "lookup_headline": ("See what the data can and can't show", "#limits"),
}


ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def _read_env_file(path: Path = ENV_FILE) -> dict:
    """Parse KEY=VALUE lines from the .env file (comments, blank lines and `export ` prefixes allowed)."""
    out: dict = {}
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().removeprefix("export ").strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        out[k] = v
    return out


def gemini_key() -> str | None:
    """GEMINI_API_KEY from the .env file only; os.environ is deliberately ignored."""
    return _read_env_file().get("GEMINI_API_KEY") or None


def claude_key() -> str | None:
    return os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")


def provider() -> str:
    """Always 'gemini': the live agent uses only the Gemini API."""
    return "gemini"


def provider_ready(p: str | None = None) -> bool:
    p = p or provider()
    if p == "gemini":
        return genai is not None and bool(gemini_key())
    return anthropic is not None and bool(claude_key())


def api_error_info(exc: Exception):
    """Map either SDK's API errors to (kind, detail) for the server and CLI; None if not an API error."""
    if anthropic is not None:
        if isinstance(exc, anthropic.RateLimitError):
            return "status", "rate_limited"
        if isinstance(exc, anthropic.APIStatusError):
            return "status", f"status_{exc.status_code}"
        if isinstance(exc, anthropic.APIConnectionError):
            return "connection", "connection"
    if genai_errors is not None and isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        return "status", "rate_limited" if code == 429 else f"status_{code}"
    if exc.__class__.__module__.startswith(("httpx", "httpcore")):     # Gemini network failures
        return "connection", "connection"
    return None


def build_tools(trace: list) -> list:
    """Wrap each tool for this request: record {tool, args, result}, return JSON text to the model."""
    wrapped = []
    for fn in T.TOOL_FUNCTIONS:
        sig = inspect.signature(fn)

        def make(fn=fn, sig=sig):
            @functools.wraps(fn)
            def call(*args, **kwargs):
                token = T.TRACE.set(trace)          # calculate() checks its inputs against this trace
                try:
                    result = fn(*args, **kwargs)
                finally:
                    T.TRACE.reset(token)
                try:
                    bound = dict(sig.bind_partial(*args, **kwargs).arguments)
                except TypeError:
                    bound = dict(kwargs)
                trace.append({"tool": fn.__name__, "args": bound, "result": result, "summary": T.summarize(result)})
                return json.dumps(result, ensure_ascii=False)
            return call
        wrapped.append(make())
    return wrapped


def clean_history(history) -> list:
    """Keep the last 6 turns of plain text messages; drop anything else."""
    out = []
    for m in history or []:
        if (isinstance(m, dict) and m.get("role") in ("user", "assistant")
                and isinstance(m.get("content"), str) and m["content"].strip()):
            out.append({"role": m["role"], "content": m["content"][:4000]})
    out = out[-2 * MAX_TURNS:]
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def format_question(question: str, context: dict | None) -> str:
    """Prefix the dashboard selection so "here" and "the slider" resolve (Nahom.md 5.5)."""
    ctx = context if isinstance(context, dict) else {}
    country = T.COUNTRIES.get(str(ctx.get("country") or "").upper())
    region = T.REGIONS.get(str(ctx.get("region") or "").upper())
    try:
        year = int(ctx.get("year"))
        year = year if year in T.YEARS else T.LATEST
    except (TypeError, ValueError):
        year = T.LATEST
    try:
        slider = float(ctx.get("slider"))
        slider = slider if 0 <= slider <= 5 else None
    except (TypeError, ValueError):
        slider = None
    if not (country or region or slider is not None):
        return question
    c = f"{country['name']} ({country['iso3']})" if country else "none"
    r = f"{region['name']} ({region['code']})" if region else "none"
    s = f"{slider:.1f} points" if slider is not None else "none"
    return f"[Dashboard selection: country = {c}, region = {r}, year = {year}, slider = {s}]\n{question}"


def _run(client, tools: list, messages: list, usage: dict, prov: str = "claude"):
    """Run one tool loop. Returns (answer_text, stop_reason) or None; stop_reason is one of
    "end_turn", "refusal", "tool_use" (iteration cap) or "max_tokens"."""
    if prov == "gemini":
        return _run_gemini(client, tools, messages, usage)
    runner = client.beta.messages.tool_runner(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=SYSTEM_PROMPT,
        tools=[beta_tool(t) for t in tools],
        messages=messages,
        output_config={"effort": EFFORT},
        betas=[FALLBACK_BETA],
        fallbacks="default",
        max_iterations=MAX_ITERATIONS,
    )
    final = None
    for message in runner:                          # one BetaMessage per model turn
        final = message
        u = getattr(message, "usage", None)
        if u is not None:
            usage["input_tokens"] += getattr(u, "input_tokens", 0) or 0
            usage["output_tokens"] += getattr(u, "output_tokens", 0) or 0
    if final is None:
        return None
    return _text(final), final.stop_reason


def plain(text: str) -> str:
    """Strip Markdown emphasis and inline LaTeX the panel would show raw ($r = 0.58$ -> r = 0.58)."""
    text = re.sub(r"\$([^$\n]{1,60})\$", r"\1", text or "")
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    text = re.sub(r"^\s*#{1,6}\s+", "", text, flags=re.M)
    return text.replace("\\%", "%").strip()


def _text(message) -> str:
    return "".join(b.text for b in message.content if getattr(b, "type", None) == "text").strip()


def _coerce_args(fn, args: dict) -> dict:
    """Gemini sends numbers as floats (2024.0): cast to int where the tool expects one; drop unknown args."""
    params = inspect.signature(fn).parameters
    out = {}
    for k, v in (args or {}).items():
        if k not in params:
            continue
        if params[k].annotation is int and isinstance(v, float) and v.is_integer():
            v = int(v)
        if params[k].annotation is str and isinstance(v, (int, float)) and not isinstance(v, bool):
            v = str(int(v)) if float(v).is_integer() else str(v)
        out[k] = v
    return out


GEMINI_REFUSALS = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY"}


def _finish_name(cand) -> str:
    fr = getattr(cand, "finish_reason", None)
    return str(getattr(fr, "name", fr) or "").split(".")[-1]


def _generate(client, contents, config):
    """generate_content on the first Gemini model that answers; remembers it for the rest of the request."""
    models = [_used["model"]] + [m for m in GEMINI_MODELS if m != _used["model"]]
    last = None
    for m in models:
        try:
            resp = client.models.generate_content(model=m, contents=contents, config=config)
            _used["model"] = m
            return resp
        except Exception as exc:                          # noqa: BLE001
            code = getattr(exc, "code", None)
            if genai_errors is not None and isinstance(exc, genai_errors.APIError) and code in GEMINI_FALLBACK_CODES:
                last = exc
                continue
            raise
    raise last


def _run_gemini(client, tools: list, messages: list, usage: dict):
    """Manual function-calling loop on the google-genai SDK, with the same contract as the Claude path."""
    gt = genai_types
    by_name = {t.__name__: t for t in tools}
    decls = [gt.FunctionDeclaration.from_callable_with_api_option(callable=t, api_option="GEMINI_API")
             for t in tools]
    config = gt.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=[gt.Tool(function_declarations=decls)],
        automatic_function_calling=gt.AutomaticFunctionCallingConfig(disable=True),
        max_output_tokens=GEMINI_MAX_TOKENS,
    )
    contents = [gt.Content(role="user" if m["role"] == "user" else "model", parts=[gt.Part(text=m["content"])])
                for m in messages]
    for _ in range(MAX_ITERATIONS):
        resp = _generate(client, contents, config)
        u = getattr(resp, "usage_metadata", None)
        if u is not None:
            usage["input_tokens"] += getattr(u, "prompt_token_count", 0) or 0
            usage["output_tokens"] += ((getattr(u, "candidates_token_count", 0) or 0)
                                       + (getattr(u, "thoughts_token_count", 0) or 0))
        cands = getattr(resp, "candidates", None) or []
        if not cands:                                     # the prompt itself was blocked
            return "", "refusal"
        cand = cands[0]
        finish = _finish_name(cand)
        if finish in GEMINI_REFUSALS:
            return "", "refusal"
        parts = list(getattr(getattr(cand, "content", None), "parts", None) or [])
        calls = [p.function_call for p in parts if getattr(p, "function_call", None)]
        if not calls:
            text = "".join(p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False))
            return text.strip(), ("max_tokens" if finish == "MAX_TOKENS" else "end_turn")
        contents.append(cand.content)                     # sent back as-is so thought signatures survive
        replies = []
        for fc in calls:
            fn = by_name.get(fc.name)
            if fn is None:
                result = {"error": f"Unknown tool '{fc.name}'.", "hint": f"Use one of: {', '.join(by_name)}."}
            else:
                result = json.loads(fn(**_coerce_args(fn, dict(fc.args or {}))))
            replies.append(gt.Part.from_function_response(name=fc.name, response={"result": result}))
        contents.append(gt.Content(role="user", parts=replies))
    return "", "tool_use"                                 # iteration cap


def _links(trace: list) -> list:
    links, seen = [], set()
    for t in trace:
        res = t.get("result", {})
        if not isinstance(res, dict) or "error" in res:
            continue
        vals = res.get("values")
        iso = vals.get("iso3") if isinstance(vals, dict) else None
        code = vals.get("code") if isinstance(vals, dict) else None
        if t["tool"] in ("get_region", "explain_prediction") and code in T.REGIONS:
            r = T.REGIONS[code]
            link = (f"Open {r['name']} on the dashboard", f"index.html?region={r['system_id']}#regions")
        elif t["tool"] in ("get_country", "recruitment_check") and iso in T.COUNTRIES:
            link = (f"Show {T.COUNTRIES[iso]['name']} on the dashboard", f"index.html?country={iso}#countries")
        else:
            link = ANCHORS.get(t["tool"])
        if link and link[1] not in seen:
            seen.add(link[1])
            links.append({"label": link[0], "href": link[1]})
    return links[:2]


def _table(trace: list) -> list:
    rows = []
    for t in trace:
        res = t.get("result", {})
        if isinstance(res, dict) and "values" in res:
            for field, value in T.flatten(res):
                rows.append({"tool": t["tool"], "field": field, "value": value, "source": res.get("source", "")})
    return rows[:40]


def _response(answer, trace, *, blocked=False, verdict=None, usage=None, started=None, retried=False,
              prov="claude"):
    return {
        "answer": answer,
        "mode": "live",
        "provider": prov,
        "model": _used["model"] if prov == "gemini" else MODEL,
        "blocked": blocked,
        "trace": [{"tool": t["tool"], "args": t["args"], "summary": t["summary"], "result": t["result"]} for t in trace],
        "sources": list(dict.fromkeys(t["result"].get("source") for t in trace
                                      if isinstance(t["result"], dict) and t["result"].get("source"))),
        "simulated": any(isinstance(t["result"], dict) and t["result"].get("provenance") == T.SIMULATED
                         for t in trace),
        "links": [] if blocked else _links(trace),
        "table": _table(trace) if blocked else [],
        "footer": T.FOOTER,
        "guard": verdict or {},
        "retried": retried,
        "usage": usage or {},
        "elapsed_ms": int((time.time() - started) * 1000) if started else None,
    }


def make_client(prov: str):
    if prov == "gemini":
        if genai is None:
            raise RuntimeError("google-genai is not installed: pip install google-genai")
        return genai.Client(api_key=gemini_key(), http_options=genai_types.HttpOptions(timeout=TIMEOUT_S * 1000))
    if anthropic is None:
        raise RuntimeError("anthropic is not installed: pip install anthropic")
    return anthropic.Anthropic(timeout=TIMEOUT_S, max_retries=1)


def ask(question: str, history: list | None = None, context: dict | None = None, client=None,
        provider_name: str | None = None) -> dict:
    """Answer one question. Raises ValueError for bad input and the SDK's typed errors for API failures."""
    started = time.time()
    q = (question or "").strip()
    if not q:
        raise ValueError("empty_question")
    if len(q) > MAX_QUESTION_CHARS:
        raise ValueError("question_too_long")
    hist = clean_history(history)
    prompt = format_question(q, context)
    trace: list = []
    tools = build_tools(trace)
    usage = {"input_tokens": 0, "output_tokens": 0}
    if provider_name is None and client is not None:      # an injected client decides the provider
        provider_name = "claude" if hasattr(client, "beta") else "gemini"
    prov = provider_name or provider()
    client = client or make_client(prov)

    messages = hist + [{"role": "user", "content": prompt}]
    final = _run(client, tools, messages, usage, prov)
    if final is None or final[1] == "refusal":
        return _response(REFUSAL_TEXT, trace, blocked=True, usage=usage, started=started, prov=prov)
    answer, stop = final
    answer = plain(answer)
    verdict = check_answer(answer, trace, prompt, hist) if answer else {"passed": False, "message": "Empty answer."}

    retried = False
    if not verdict["passed"]:
        retried = True
        facts = json.dumps([{"tool": t["tool"], "result": t["result"]} for t in trace], ensure_ascii=False)[:20000]
        retry = (f"{verdict['message']}\n\nTool results so far (use only these numbers, or call tools again):\n{facts}")
        messages = messages + [{"role": "assistant", "content": answer or "(no answer)"},
                               {"role": "user", "content": retry}]
        final = _run(client, tools, messages, usage, prov)
        if final is None or final[1] == "refusal":
            return _response(REFUSAL_TEXT, trace, blocked=True, usage=usage, started=started, retried=True,
                             prov=prov)
        answer, stop = final
        answer = plain(answer)
        verdict = check_answer(answer, trace, prompt, hist) if answer else {"passed": False, "message": "Empty answer."}
        if not verdict["passed"]:
            return _response(BLOCKED_TEXT, trace, blocked=True, verdict=verdict, usage=usage,
                             started=started, retried=True, prov=prov)
    if stop == "max_tokens" and answer.rstrip().endswith((".", "!", "?", ")")):
        stop = "end_turn"                                        # checked, complete answer: keep it
    if stop in ("tool_use", "max_tokens"):                       # hit the iteration or token cap
        return _response(BLOCKED_TEXT, trace, blocked=True, verdict=verdict, usage=usage,
                         started=started, retried=retried, prov=prov)
    return _response(answer, trace, verdict=verdict, usage=usage, started=started, retried=retried, prov=prov)


def main(argv: list) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles default to cp1252
    if len(argv) < 2:
        print('Usage: python agent/agent.py "your question"')
        return 2
    try:
        res = ask(" ".join(argv[1:]))
    except ValueError as exc:
        print(f"Bad question: {exc}")
        return 2
    except RuntimeError as exc:
        print(exc)
        return 1
    except Exception as exc:                                      # noqa: BLE001
        info = api_error_info(exc)
        if info is None:
            raise
        if info[0] == "connection":
            print("Could not reach the API. Check the network, or use the dashboard's offline answers.")
        else:
            print(f"API error ({info[1]}): {exc}")
        return 1
    print(("BLOCKED: " if res["blocked"] else "") + res["answer"])
    for row in res["table"]:
        print(f"  {row['field']}: {row['value']}  ({row['source']})")
    print("\nHow I got this:")
    for t in res["trace"]:
        print(f"  {t['tool']}({json.dumps(t['args'], ensure_ascii=False)}) -> {t['summary']}")
    print(f"\n{res['footer']}")
    if res["simulated"]:
        print("[Simulated assumption]")
    print(f"{res['elapsed_ms']} ms · {res['usage']} · guard retried: {res['retried']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
