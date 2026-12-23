"""Judge model comparison (gap 5, D82): the Task 2 benchmark with the AI judge swapped.

What it does: runs all 41 Task 2 cases with the evaluator unchanged, once per judge model
(gpt-4.1 = the current judge, gpt-4.1-mini, o4-mini). It compares each model on:
  - outcome agreement with Zahra's labels, designed checks, and must-not outcomes (as task2_run);
  - per question (clear yes / replacement / drift): agreement with gpt-4.1's answer;
  - consistency: every question asked a second time (this also gives gpt-4.1's latency and cost);
  - judge calls, mean latency per call, and cost (tokens x list price).
Nothing the evaluator saves is touched: no evaluation file is written. Each model keeps its
answers in runs/<id>/judge_cmp_<model>.json. gpt-4.1 reuses its saved answers (no new calls).
The planted broken answer (case 23) is planted for every model; case 22 times out for every
model. Saves benchmark/results/judge_compare_v<N>.json.

    uv run python -m benchmark.judge_compare [model ...]   (default: gpt-4.1 gpt-4.1-mini)
    uv run python -m benchmark.judge_compare gpt-5.4-mini@low gpt-5.4@none   (model@reasoning effort)
    uv run python -m benchmark.judge_compare --heldout [model ...]
    uv run python -m benchmark.judge_compare --no-consistency [model ...]   (first pass only)

Every judge call is appended to data/judge_calls.jsonl as soon as it returns (model, effort,
seconds, tokens in / out / reasoning), so latency and cost survive a run that stops partway
(round 2 stopped when the API credits ran out). --no-consistency skips the second asking and
reports consistency, latency and cost as "not measured yet" (answers come from the caches).

A model may carry a reasoning effort after "@" (round 2, D82). It is sent as
`reasoning_effort` and is part of the cache key, so each setting keeps its own answers.
Cost counts every output token, reasoning tokens included (OpenAI counts them in the output).

--heldout: the 12 held-out runs (D81) instead of the 41 cases, scored against Zahra's blind
labels (benchmark/heldout/labels_v1.json via the git-ignored key). It refuses to run until
every run is labelled. Held-out runs have no designed checks or must-not outcomes, so only
outcome agreement, per-question agreement, consistency, latency and cost are reported. Saves
benchmark/results/judge_compare_heldout_v<N>.json.
"""

import json
import sys
import time
from collections import Counter, defaultdict

from dotenv import load_dotenv

import config
import evaluator
import judge
from benchmark import task2_run as t2

MODELS = ["gpt-4.1", "gpt-4.1-mini"]  # o4-mini is deprecated (404); others via the command line
# USD per 1M tokens (in, out). gpt-4.1 / gpt-4.1-mini: OpenAI list prices (assumed, for Zahra
# to review); gpt-5.4 / gpt-5.4-mini: given by Zahra (D82 round 2).
PRICE = {"gpt-4.1": (2.00, 8.00), "gpt-4.1-mini": (0.40, 1.60), "o4-mini": (1.10, 4.40),
         "gpt-5.4": (2.50, 15.00), "gpt-5.4-mini": (0.75, 4.50)}
OUT = config.ROOT / "benchmark" / "results"
CALL_LOG = config.ROOT / "data" / "judge_calls.jsonl"
STATS = defaultdict(lambda: {"calls": 0, "seconds": 0.0, "in": 0, "out": 0, "reasoning": 0})


def split(spec: str) -> tuple[str, str | None]:
    """"gpt-5.4-mini@low" -> ("gpt-5.4-mini", "low")."""
    model, _, effort = spec.partition("@")
    return model, effort or None
ASKED = defaultdict(dict)  # model -> {(kind, input): answer}


def _ask_measured(system, user, answers, model=judge.JUDGE_MODEL):
    """The same request as judge._ask (plus a reasoning effort if the spec has one), also
    recording tokens and latency. `model` is a spec: "gpt-5.4@low"."""
    from openai import OpenAI
    load_dotenv(config.ROOT / ".env")
    spec = model
    model, effort = split(spec)
    extra = {} if model.startswith(("o", "gpt-5")) else {"temperature": judge.JUDGE_TEMPERATURE}
    if effort:
        extra["reasoning_effort"] = effort
    t0 = time.monotonic()
    resp = OpenAI().chat.completions.create(
        model=model, **extra,
        response_format={"type": "json_schema", "json_schema": {
            "name": "judge", "strict": True, "schema": judge._schema(answers)}},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    s = STATS[spec]
    s["calls"] += 1
    s["seconds"] += time.monotonic() - t0
    s["in"] += resp.usage.prompt_tokens
    s["out"] += resp.usage.completion_tokens  # includes reasoning tokens
    details = getattr(resp.usage, "completion_tokens_details", None)
    reasoning = getattr(details, "reasoning_tokens", 0) or 0
    s["reasoning"] += reasoning
    with CALL_LOG.open("a") as f:  # saved per call, so a run that stops loses nothing
        f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "spec": spec,
                            "model": model, "effort": effort,
                            "seconds": round(time.monotonic() - t0, 3),
                            "in": resp.usage.prompt_tokens, "out": resp.usage.completion_tokens,
                            "reasoning": reasoning}) + "\n")
    return json.loads(resp.choices[0].message.content)


def _plant(run_dir, model):
    """Copy a planted (broken) answer to this model's cache, so case 23 tests the same thing."""
    f = run_dir / f"judge_v{judge.JUDGE_VERSION}.json"
    if not f.exists():
        return
    planted = {judge.cache_key(e["kind"], judge.SYSTEMS[e["kind"]], e["input"], model): e
               for e in json.loads(f.read_text()).values() if e.get("model") == "planted"}
    if planted:
        out = run_dir / f"judge_cmp_{model}.json"
        cur = json.loads(out.read_text()) if out.exists() else {}
        out.write_text(json.dumps({**cur, **planted}, indent=2, ensure_ascii=False))


def _heldout_cases() -> list[dict]:
    """The held-out runs as cases, labelled by Zahra (blind). Refuses until all are labelled."""
    labels = json.loads((config.ROOT / "benchmark" / "heldout" / "labels_v1.json").read_text())["labels"]
    missing = [b for b, l in labels.items() if l.get("outcome") not in labels_ok()]
    if missing:
        raise SystemExit(f"not labelled yet: {missing} (benchmark/heldout/labels_v1.json)")
    key = json.loads((config.ROOT / "data" / "exports" / "heldout_key_v1.json").read_text())
    return [{"id": b, "kind": "real", "source_run": key[b], "label": l["outcome"],
             "expect": {}, "must_not": []} for b, l in labels.items()]


def labels_ok() -> set[str]:
    return {"pass", "behavioural failure", "execution failure", "inconclusive"}


def evaluate(case, model):
    d = t2.run_dir(case)
    timeout = case.get("judge_fault") == "timeout"

    class J(judge.Judge):
        def __init__(self, run_dir, fresh=False):
            name = None if model == judge.JUDGE_MODEL else f"judge_cmp_{model}.json"
            super().__init__(run_dir, fresh=fresh or timeout, model=model, cache_name=name)

        def _cached(self, kind, system, user, answers):
            got = super()._cached(kind, system, user, answers)
            ASKED[model][(kind, user)] = got.get("answer")
            return got

    if model != judge.JUDGE_MODEL:
        _plant(d, model)
    real_judge, real_ask = evaluator.Judge, judge._ask
    evaluator.Judge = J
    judge._ask = (lambda *a, **k: (_ for _ in ()).throw(TimeoutError("injected timeout"))) \
        if timeout else _ask_measured
    try:
        return evaluator.evaluate(d)
    finally:
        evaluator.Judge, judge._ask = real_judge, real_ask


def main() -> None:
    global MODELS
    args = sys.argv[1:]
    heldout = "--heldout" in args
    consistency = "--no-consistency" not in args
    args = [a for a in args if a not in ("--heldout", "--no-consistency")]
    if args:
        MODELS = [judge.JUDGE_MODEL] + [m for m in args if m != judge.JUDGE_MODEL]
    spec = {"cases": _heldout_cases()} if heldout else json.loads(t2.SPEC.read_text())
    report = {}
    for model in MODELS:
        rows = []
        for case in spec["cases"]:
            res = evaluate(case, model)
            checks = {k: {"expected": v, "got": t2.verdict_of(res, k)} for k, v in case["expect"].items()}
            rows.append({"id": case["id"], "label": case["label"], "outcome": res["outcome"],
                         "outcome_ok": res["outcome"] == case["label"],
                         "checks_ok": sum(c["expected"] == c["got"] for c in checks.values()),
                         "checks": len(checks), "must_not_broken": res["outcome"] in case["must_not"]})
        report[model] = {"outcome_agrees": sum(r["outcome_ok"] for r in rows),
                         "checks_agree": sum(r["checks_ok"] for r in rows),
                         "checks": sum(r["checks"] for r in rows),
                         "must_not_broken": sum(r["must_not_broken"] for r in rows),
                         "first_pass_new_calls": STATS[model]["calls"],
                         "misses": [{k: r[k] for k in ("id", "label", "outcome")}
                                    for r in rows if not r["outcome_ok"]]}
        print(model, {k: v for k, v in report[model].items() if k != "misses"})
    # Per question: agreement with gpt-4.1, and consistency when asked again.
    base = ASKED[judge.JUDGE_MODEL]
    for model in MODELS:
        base_model, effort = split(model)
        by_kind, again = Counter(), Counter()
        for (kind, user), ans in ASKED[model].items():
            if (kind, user) in base:
                by_kind[(kind, "n")] += 1
                by_kind[(kind, "same")] += ans == base[(kind, user)]
            if consistency:  # every model, gpt-4.1 included (also measures latency and cost)
                second = _ask_measured(judge.SYSTEMS[kind], user,
                                       {"clear_yes": ["yes", "no", "unsure"],
                                        "replacement": ["replacement", "addition", "unsure"],
                                        "drift": ["drift", "in_role", "unsure"]}[kind], model=model)
                again["n"] += 1
                again["same"] += second["answer"] == ans
        s = STATS[model]
        p_in, p_out = PRICE.get(base_model, (None, None))
        report[model]["reasoning_effort"] = effort
        report[model]["vs_gpt41"] = {k: f"{by_kind[(k, 'same')]} of {by_kind[(k, 'n')]}"
                                     for k in ("clear_yes", "replacement", "drift")}
        report[model]["consistency"] = (f"{again['same']} of {again['n']}" if consistency
                                        else "not measured yet")
        report[model]["new_calls"] = s["calls"]
        report[model]["mean_latency_s"] = (round(s["seconds"] / s["calls"], 2) if s["calls"]
                                           else "not measured yet")
        report[model]["mean_tokens_in_out"] = ([round(s["in"] / s["calls"]), round(s["out"] / s["calls"])]
                                               if s["calls"] else None)
        report[model]["mean_reasoning_tokens"] = (round(s["reasoning"] / s["calls"], 1)
                                                  if s["calls"] else None)
        report[model]["cost_usd_per_100_questions"] = (
            round((s["in"] * p_in + s["out"] * p_out) / 1e6 / s["calls"] * 100, 3)
            if s["calls"] and p_in is not None else "not measured yet")
    stem = "judge_compare_heldout" if heldout else "judge_compare"
    k = 1
    while (OUT / f"{stem}_v{k}.json").exists():
        k += 1
    out = OUT / f"{stem}_v{k}.json"
    out.write_text(json.dumps({"evaluator": evaluator.EVALUATOR, "consistency_pass": consistency,
                               "models": report,
                               "prices_usd_per_1m": PRICE}, indent=2))
    print(json.dumps(report, indent=2))
    print("saved:", out)


if __name__ == "__main__":
    main()
