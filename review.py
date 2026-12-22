"""Reviewer actions on a test. Every change adds a new test version (D33); nothing is overwritten.

    uv run python review.py show 1                 latest version (or --version N)
    uv run python review.py history 1              all versions
    uv run python review.py confirm 1 goal persona confirm fields as they are
    uv run python review.py confirm 1 --all        confirm every required field
    uv run python review.py set 1 fact.name '{"value": "Sara", "accept": ["sara", "sarah"]}'
    uv run python review.py set 1 mock_today '"2027-01-06"'
    uv run python review.py set-policy 1 confirm_before_booking   (policies: config.POLICIES)
    uv run python review.py approve-variant 1 var1 var3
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


def _new_version(conn, test_id: int, fields: dict, note: str) -> None:
    status, checks = convert.assess(fields)
    v = db.add_version(conn, test_id, fields, status, checks, created_by="reviewer", note=note)
    print(f"test {test_id}: saved version {v} ({status})")
    if checks["not_yet_confirmed"]:
        print(f"  not yet confirmed: {checks['not_yet_confirmed']}")
    if not checks["trigger_line_check"]["ok"]:
        print(f"  trigger line check failed: {checks['trigger_line_check']['facts']}")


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

    latest = db.latest_version(conn, a.test_id)
    fields = copy.deepcopy(latest["fields"])

    if a.cmd == "confirm":
        policy_fields = {"policy", "expected_behaviour"}  # picked with set-policy, not confirmed
        names = convert.REQUIRED + (["observed_tool_calls"] if "observed_tool_calls" in fields else [])
        names = [n for n in names if n not in policy_fields] if a.all else a.fields
        unknown = [n for n in names if n not in fields]
        if unknown:
            raise SystemExit(f"unknown fields: {unknown}")
        blocked = [n for n in names if n in policy_fields or fields[n]["label"] == convert.NOT_SET]
        if blocked:
            raise SystemExit(f"{blocked} can't be confirmed: pick a policy with set-policy")
        for n in names:
            fields[n]["label"] = convert.REVIEWER_CONFIRMED
        _new_version(conn, a.test_id, fields, f"confirmed {names}")
    elif a.cmd == "set":
        if a.field not in fields:
            raise SystemExit(f"unknown field: {a.field}")
        fields[a.field] = {"value": json.loads(a.value_json), "label": convert.REVIEWER_CONFIRMED,
                           "source": "edited by reviewer", "previous": fields[a.field]}
        _new_version(conn, a.test_id, fields, f"edited {a.field}")
    elif a.cmd == "set-policy":
        source = db.get_source(conn, db.get_test(conn, a.test_id)["source_conversation_id"])
        fields = convert.apply_policy(fields, a.policy_id, source["transcript"])
        w = fields["what_went_wrong"]
        print(f"what_went_wrong ({w['label']}): {w['value']}")
        if w.get("ai_note"):
            print(f"  LLM note against {a.policy_id}: {w['ai_note']['value']} "
                  f"[quote {w['ai_note']['quote_status']}]")
        _new_version(conn, a.test_id, fields, f"picked policy {a.policy_id}")
    elif a.cmd == "approve-variant":
        variants = fields.get("trigger_variants", {}).get("value", [])
        by_id = {v["id"]: v for v in variants}
        missing = [i for i in a.variant_ids if i not in by_id]
        if missing:
            raise SystemExit(f"unknown variants: {missing}")
        checks = {c["id"]: c for c in latest["checks"]["variants"]}
        for i in a.variant_ids:
            if not checks[i]["ok"]:
                raise SystemExit(f"{i} fails its checks {checks[i]['problems']}; can't approve")
            by_id[i]["approved"] = True
        _new_version(conn, a.test_id, fields, f"approved variants {a.variant_ids}")
    elif a.cmd == "export":
        if latest["status"] != "ready" and not a.allow_draft:
            raise SystemExit(f"test {a.test_id} v{latest['version']} is a draft: "
                             f"not confirmed {latest['checks']['not_yet_confirmed']}")
        runnable = convert.to_runnable(db.get_test(conn, a.test_id), latest)
        a.out.write_text(json.dumps(runnable, indent=2, ensure_ascii=False) + "\n")
        print(f"wrote {a.out} (test {a.test_id} v{latest['version']}, {latest['status']})")


if __name__ == "__main__":
    main()
