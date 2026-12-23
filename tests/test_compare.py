"""Comparing agent versions (D68, D69)."""

import json

import compare as C


def run(test, agent, outcome, i, version=1, settings=None):
    s = settings or {"agent": {"llm": "gpt-4.1", "prompt_sha256": agent}, "test_sha256": "t"}
    return {"run_id": f"{test}{agent}{i}", "test_id": test, "test_version": version,
            "agent_version": agent, "trigger_mode": "exact", "variant_id": None,
            "settings_json": json.dumps(s), "created_at": f"2026-12-22T10:{i:02d}",
            "outcome": outcome, "evaluator_version": "evaluator v7", "test_sha256": "t"}


def test_wilson_interval():
    lo, hi = C.wilson(0, 5)
    assert lo == 0 and abs(hi - 0.4345) < 1e-3
    assert C.wilson(5, 5)[0] > 0.56


def test_zero_of_n_against_n_of_n_separates_from_n_4():
    assert not C.separated(C.wilson(0, 3), C.wilson(3, 3))
    assert C.separated(C.wilson(0, 4), C.wilson(4, 4))
    assert C.runs_more(0, 1, 1, 1) == 3


def test_pass_k():
    assert C.pass_k(5, 5) == 1 and C.pass_k(4, 5) == 0.4 and C.pass_k(2, 2) is None


def test_improved_only_when_intervals_separate_and_regressions_first():
    runs = [run(7, "v1", "behavioural failure", i) for i in range(5)] + \
           [run(7, "v2", "pass", i) for i in range(5)] + \
           [run(8, "v1", "pass", 1), run(8, "v2", "behavioural failure", 1)]
    res = C.compare(runs, {}, target=7)
    assert [r["word"] for r in res["rows"]] == ["no clear difference", "improved"]
    assert res["rows"][0]["lean"] == "worse" and res["rows"][0]["more"] == 3
    assert res["release"]["word"] == "Not decided yet"  # #8 leans worse, not settled


def test_different_rates_with_overlapping_intervals_are_no_clear_difference():
    """D86: never "unchanged" when the rates differ; equal rates stay "unchanged"."""
    runs = [run(7, "v1", "pass", 1), run(7, "v1", "behavioural failure", 2),
            run(7, "v2", "pass", 3), run(7, "v2", "pass", 4)]
    row = C.compare(runs, {}, target=7)["rows"][0]
    assert row["word"] == "no clear difference" and row["lean"] == "better"
    same = [run(7, "v1", "pass", 1), run(7, "v2", "pass", 2)]
    assert C.compare(same, {}, target=7)["rows"][0]["word"] == "unchanged"


def test_release_needs_no_regression_and_a_target_improvement():
    runs = [run(7, "v1", "behavioural failure", i) for i in range(5)] + \
           [run(7, "v2", "pass", i) for i in range(5)]
    assert C.compare(runs, {}, target=7)["release"]["word"] == "Release v2"
    more_inc = runs + [run(7, "v2", "inconclusive", 9)]
    assert C.compare(more_inc, {}, target=7)["release"]["word"] == "Don't release v2"


def test_only_runs_with_the_same_settings_are_paired():
    old = {"agent": {"llm": "gpt-4o"}, "test_sha256": "t"}
    runs = [run(7, "v1", "pass", 1, settings=old), run(7, "v2", "pass", 2, settings=old),
            run(7, "v1", "behavioural failure", 3), run(7, "v2", "pass", 4)]
    row = C.compare(runs, {}, target=7)["rows"][0]
    assert row["left_out"] == 2 and row["a"]["x"] == 0 and row["b"]["x"] == 1


def test_mixed_evaluator_versions_are_not_comparable():
    runs = [run(7, "v1", "pass", 1), run(7, "v2", "pass", 2)]
    runs[1]["evaluator_version"] = "evaluator v6"
    row = C.compare(runs, {}, target=7)["rows"][0]
    assert row["word"] == "not directly comparable" and "evaluator version" in row["why"]


def test_inconclusive_rate_is_flagged_when_it_differs():
    runs = [run(7, "v1", "pass", 1), run(7, "v2", "pass", 2), run(7, "v2", "inconclusive", 3)]
    assert "more often" in C.compare(runs, {}, target=7)["inconclusive_flag"]
