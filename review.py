"""Reviewer actions on a test. Every change adds a new test version (D33); nothing is overwritten.

    uv run python review.py show 1                 latest version (or --version N)
    uv run python review.py history 1              all versions
    uv run python review.py confirm 1 goal persona confirm fields as they are
    uv run python review.py confirm 1 --all        confirm every required field
    uv run python review.py set 1 fact.name '{"value": "Sara", "accept": ["sara", "sarah"]}'
    uv run python review.py set 1 mock_today '"2027-01-06"'
    uv run python review.py set-policy 1 confirm_before_booking   (policies: config.POLICIES)
    uv run python review.py approve-variant 1 var1 var3
    uv run python review.py mark-ready 1           only when every readiness check passes (D46)
    uv run python review.py export 1 --out tests/from_run.json   (ready tests only, unless
                                                                   --allow-draft)
"""

import argparse
import copy
import json
from pathlib import Path

import config
import convert
import db


class ReviewError(ValueError):
    """A reviewer action that isn't allowed; nothing was saved."""


def _new_version(conn, test_id: int, fields: dict, note: str, ready: bool = False) -> dict:
    """Save a new version. It is a draft unless the reviewer marks it ready (D46)."""
    checks_pass, checks = convert.assess(fields)
    checks["can_mark_ready"] = checks_pass == "ready"
    status = "ready" if ready else "draft"
    v = db.add_version(conn, test_id, fields, status, checks, created_by="reviewer", note=note)
    return {"version": v, "status": status, "checks": checks}


def _latest_fields(conn, test_id):
    latest = db.latest_version(conn, test_id)
    return latest, copy.deepcopy(latest["fields"])


def confirm(conn, test_id: int, names: list[str] | None = None) -> dict:
    """Confirm fields as they are; names=None confirms every required field but the policy."""
    latest, fields = _latest_fields(conn, test_id)
    policy_fields = {"policy", "expected_behaviour"}  # picked with set_policy, not confirmed
    if names is None:
        names = convert.REQUIRED + (["observed_tool_calls"] if "observed_tool_calls" in fields else [])
        names = [n for n in names if n not in policy_fields]
    unknown = [n for n in names if n not in fields]
    if unknown:
        raise ReviewError(f"unknown fields: {unknown}")
    blocked = [n for n in names if n in policy_fields or fields[n]["label"] == convert.NOT_SET]
    if blocked:
        raise ReviewError(f"{blocked} can't be confirmed: pick a policy first")
    for n in names:
        fields[n]["label"] = convert.REVIEWER_CONFIRMED
    return _new_version(conn, test_id, fields, f"confirmed {names}")


def set_field(conn, test_id: int, field: str, value, note: str | None = None) -> dict:
    latest, fields = _latest_fields(conn, test_id)
    if field not in fields:
        raise ReviewError(f"unknown field: {field}")
    if field.startswith("fact.") and isinstance(value, dict) and "value" in value:
        # fill what code needs (e.g. a phone's digits) from the edited value; keep the rest
        try:
            value = {**convert.fact_spec(field[5:], value["value"]), **value}
        except (ValueError, TypeError) as e:
            raise ReviewError(f"{field}: {e}")
    fields[field] = {"value": value, "label": convert.REVIEWER_CONFIRMED,
                     "source": "edited by reviewer", "previous": fields[field]}
    return _new_version(conn, test_id, fields, note or f"edited {field}")


def set_policy(conn, test_id: int, policy_id: str, judge=None) -> dict:
    if policy_id not in config.POLICIES:
        raise ReviewError(f"unknown policy: {policy_id}")
    latest, fields = _latest_fields(conn, test_id)
    source = db.get_source(conn, db.get_test(conn, test_id)["source_conversation_id"])
    fields = convert.apply_policy(fields, policy_id, source["transcript"], judge=judge)
    return _new_version(conn, test_id, fields, f"picked policy {policy_id}")


def approve_variants(conn, test_id: int, variant_ids: list[str]) -> dict:
    latest, fields = _latest_fields(conn, test_id)
    by_id = {v["id"]: v for v in fields.get("trigger_variants", {}).get("value", [])}
    missing = [i for i in variant_ids if i not in by_id]
    if missing:
        raise ReviewError(f"unknown variants: {missing}")
    checks = {c["id"]: c for c in latest["checks"]["variants"]}
    for i in variant_ids:
        if not checks[i]["ok"]:
            raise ReviewError(f"{i} fails its checks {checks[i]['problems']}; can't approve")
        by_id[i]["approved"] = True
    return _new_version(conn, test_id, fields, f"approved variants {variant_ids}")


def mark_ready(conn, test_id: int) -> dict:
    latest, fields = _latest_fields(conn, test_id)
    checks_pass, checks = convert.assess(fields)
    if checks_pass != "ready":
        raise ReviewError("not every check passes: " + "; ".join(readiness_left(checks)))
    return _new_version(conn, test_id, fields, "marked ready", ready=True)


def readiness_left(checks: dict) -> list[str]:
    """What is left before "Mark ready", in plain words (D48)."""
    left = []
    pol = [n for n in checks["not_yet_confirmed"] if n in ("policy", "expected_behaviour")]
    rest = [n for n in checks["not_yet_confirmed"] if n not in pol]
    if pol:
        left.append("pick a policy")
    if rest:
        left.append(f"{len(rest)} field(s) to confirm: {', '.join(rest)}")
    if not checks["trigger_line_check"]["ok"]:
        bad = [k for k, v in checks["trigger_line_check"]["facts"].items() if v != "yes"]
        left.append(f"trigger line check fails on: {', '.join(bad)}")
    return left


def _print(test_id: int, r: dict) -> None:
    print(f"test {test_id}: saved version {r['version']} ({r['status']})")
    for item in readiness_left(r["checks"]):
        print(f"  left before ready: {item}")


def main() -> None:
    p = argparse.ArgumentParser(description="Review a test.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show"); s.add_argument("test_id", type=int); s.add_argument("--version", type=int)
    s = sub.add_parser("history"); s.add_argument("test_id", type=int)
    s = sub.add_parser("confirm"); s.add_argument("test_id", type=int)
    s.add_argument("fields", nargs="*"); s.add_argument("--all", action="store_true")
    s = sub.add_parser("set"); s.add_argument("test_id", type=int)
    s.add_argument("field"); s.add_argument("value_json")
    s = sub.add_parser("set-policy"); s.add_argument("test_id", type=int)
    s.add_argument("policy_id", choices=sorted(config.POLICIES))
    s = sub.add_parser("approve-variant"); s.add_argument("test_id", type=int)
    s.add_argument("variant_ids", nargs="+")
    s = sub.add_parser("mark-ready"); s.add_argument("test_id", type=int)
    s = sub.add_parser("export"); s.add_argument("test_id", type=int)
    s.add_argument("--out", type=Path, required=True); s.add_argument("--allow-draft", action="store_true")
    a = p.parse_args()

    conn = db.connect()
    if a.cmd == "show":
        v = db.get_version(conn, a.test_id, a.version) if a.version else db.latest_version(conn, a.test_id)
        print(json.dumps(v, indent=2, ensure_ascii=False))
        return
    if a.cmd == "history":
        for v in db.list_versions(conn, a.test_id):
            print(f"v{v['version']}  {v['status']:<6} {v['created_at']}  {v['created_by']}: {v['note']}")
        return
    if a.cmd == "export":
        latest = db.latest_version(conn, a.test_id)
        if latest["status"] != "ready" and not a.allow_draft:
            raise SystemExit(f"test {a.test_id} v{latest['version']} is a draft: "
                             + "; ".join(readiness_left(latest["checks"]) or ["not marked ready"]))
        runnable = convert.to_runnable(db.get_test(conn, a.test_id), latest)
        a.out.write_text(json.dumps(runnable, indent=2, ensure_ascii=False) + "\n")
        print(f"wrote {a.out} (test {a.test_id} v{latest['version']}, {latest['status']})")
        return
    try:
        if a.cmd == "confirm":
            r = confirm(conn, a.test_id, None if a.all else a.fields)
        elif a.cmd == "set":
            r = set_field(conn, a.test_id, a.field, json.loads(a.value_json))
        elif a.cmd == "set-policy":
            r = set_policy(conn, a.test_id, a.policy_id)
            w = db.latest_version(conn, a.test_id)["fields"]["what_went_wrong"]
            print(f"what_went_wrong ({w['label']}): {w['value']}")
        elif a.cmd == "approve-variant":
            r = approve_variants(conn, a.test_id, a.variant_ids)
        else:
            r = mark_ready(conn, a.test_id)
    except ReviewError as e:
        raise SystemExit(str(e))
    _print(a.test_id, r)


if __name__ == "__main__":
    main()
