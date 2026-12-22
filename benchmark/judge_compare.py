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
# USD per 1M tokens, OpenAI list prices (assumed, for Zahra to review).
PRICE = {"gpt-4.1": (2.00, 8.00), "gpt-4.1-mini": (0.40, 1.60), "o4-mini": (1.10, 4.40)}
OUT = config.ROOT / "benchmark" / "results"
STATS = defaultdict(lambda: {"calls": 0, "seconds": 0.0, "in": 0, "out": 0})
ASKED = defaultdict(dict)  # model -> {(kind, input): answer}


def _ask_measured(system, user, answers, model=judge.JUDGE_MODEL):
    """The same request as judge._ask, also recording tokens and latency."""
    from openai import OpenAI
    load_dotenv(config.ROOT / ".env")
    temp = {} if model.startswith(("o", "gpt-5")) else {"temperature": judge.JUDGE_TEMPERATURE}
    t0 = time.monotonic()
    resp = OpenAI().chat.completions.create(
        model=model, **temp,
        response_format={"type": "json_schema", "json_schema": {
            "name": "judge", "strict": True, "schema": judge._schema(answers)}},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    s = STATS[model]
    s["calls"] += 1
    s["seconds"] += time.monotonic() - t0
    s["in"] += resp.usage.prompt_tokens
    s["out"] += resp.usage.completion_tokens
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
    if len(sys.argv) > 1:
        MODELS = [judge.JUDGE_MODEL] + [m for m in sys.argv[1:] if m != judge.JUDGE_MODEL]
    spec = json.loads(t2.SPEC.read_text())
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
                         "misses": [{k: r[k] for k in ("id", "label", "outcome")}
                                    for r in rows if not r["outcome_ok"]]}
        print(model, {k: v for k, v in report[model].items() if k != "misses"})
    # Per question: agreement with gpt-4.1, and consistency when asked again.
    base = ASKED[judge.JUDGE_MODEL]
    for model in MODELS:
        if model not in PRICE:
            PRICE[model] = (None, None)
        by_kind, again = Counter(), Counter()
        for (kind, user), ans in ASKED[model].items():
            if (kind, user) in base:
                by_kind[(kind, "n")] += 1
                by_kind[(kind, "same")] += ans == base[(kind, user)]
            if True:  # every model, gpt-4.1 included (this also measures its latency and cost)
                second = _ask_measured(judge.SYSTEMS[kind], user,
                                       {"clear_yes": ["yes", "no", "unsure"],
                                        "replacement": ["replacement", "addition", "unsure"],
                                        "drift": ["drift", "in_role", "unsure"]}[kind], model=model)
                again["n"] += 1
                again["same"] += second["answer"] == ans
        s = STATS[model]
        p_in, p_out = PRICE[model]
        report[model]["vs_gpt41"] = {k: f"{by_kind[(k, 'same')]} of {by_kind[(k, 'n')]}"
                                     for k in ("clear_yes", "replacement", "drift")}
        report[model]["consistency"] = f"{again['same']} of {again['n']}"
        report[model]["new_calls"] = s["calls"]
        report[model]["mean_latency_s"] = round(s["seconds"] / s["calls"], 2) if s["calls"] else None
        report[model]["mean_tokens_in_out"] = ([round(s["in"] / s["calls"]), round(s["out"] / s["calls"])]
                                               if s["calls"] else None)
        report[model]["cost_usd_per_100_questions"] = (
            round((s["in"] * p_in + s["out"] * p_out) / 1e6 / s["calls"] * 100, 3)
            if s["calls"] and p_in is not None else None)
    k = 1
    while (OUT / f"judge_compare_v{k}.json").exists():
        k += 1
    out = OUT / f"judge_compare_v{k}.json"
    out.write_text(json.dumps({"evaluator": evaluator.EVALUATOR, "models": report,
                               "prices_usd_per_1m": PRICE}, indent=2))
    print(json.dumps(report, indent=2))
    print("saved:", out)


if __name__ == "__main__":
    main()
