#!/usr/bin/env python3
"""Tune a motorcycle image from a terminal, or list what can be tuned.

This is the scriptable half of the guided workflow in the workstation UI: the same
:mod:`guzzionboard.tune_readiness`, :mod:`guzzionboard.tune_workflow` and
:mod:`guzzionboard.definition_authoring` code, driven from a shell so a bench run,
a review checklist or a CI job can produce a tune file without a browser.

It never opens a transport and never contacts an ECU.  Every build goes through
the workstation's own gate: liability acknowledgement, traceable recommendation
evidence, a reviewed plan hash, and a verified checksum where the family stores
one.  A tune file is a local artifact.

Usage::

    # what can be tuned, per make, and what blocks the rest
    python3 scripts/tune_bench.py readiness [--json] [--make "Moto Guzzi"]

    # which makes have no calibration definition yet
    python3 scripts/tune_bench.py gaps [--json]

    # the ordered steps for one make/profile
    python3 scripts/tune_bench.py steps --make "Moto Guzzi" --profile 7sm

    # a complete build from a JSON plan (see --example)
    python3 scripts/tune_bench.py build --plan plan.json [--out DIR]

    # a plan skeleton, hashed against the files it names
    python3 scripts/tune_bench.py example --make "Moto Guzzi" --profile 7sm \\
        --definition 7SM_MotoGuzzi_1400_EURO4_V1.04.xdf --image stock.bin

Exit codes: 0 on success, 1 when a step refused (the reason is printed), 2 on a
usage or input error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from guzzionboard import definition_authoring, tune_readiness, tune_workflow
from guzzionboard.firmware import FirmwareImage
from guzzionboard.maps import XdfError
from guzzionboard.tuning import TUNING_ACKNOWLEDGEMENT, TuningError


def _dump(value) -> None:
    print(json.dumps(value, indent=2, sort_keys=False, ensure_ascii=False))


# -- read-only commands -----------------------------------------------------

def cmd_readiness(args) -> int:
    report = tune_readiness.readiness_report()
    if args.make:
        report = {
            **report,
            "makes": [m for m in report["makes"]
                      if m["make"].lower() == args.make.lower()],
        }
        if not report["makes"]:
            print(f"no make matches {args.make!r}", file=sys.stderr)
            return 2
    if args.json:
        _dump(report)
        return 0
    summary = report["summary"]
    print(f"{summary['makes']} makes, {summary['tunable_offline']} editable offline, "
          f"{summary['flash_open']} flash-open\n")
    for make in report["makes"]:
        verdict = ", ".join(make["editable_families"]) if make["tunable_now"] else "no definition"
        print(f"{make['make']:<16} {make['model_count']:>4} models  {verdict}")
        if not args.verbose:
            continue
        for profile in make["profiles"]:
            blocker = profile["first_blocker"] or {}
            print(f"    {profile['profile']:<34} {profile['family']:<32} "
                  f"{(blocker.get('stage') or 'ready'):<11} {blocker.get('reason', '')[:70]}")
    for orphan in summary["orphan_definitions"]:
        print(f"\nunmapped: {orphan['label']} - {orphan['definitions']} definitions, "
              "no vehicle mapping")
    print("\nFlash is blocked for every family. Nothing here authorizes an ECU write.")
    return 0


def cmd_gaps(args) -> int:
    gap = definition_authoring.coverage_gap()
    if args.json:
        _dump(gap)
        return 0
    print(f"{gap['count']} makes have no calibration definition:\n")
    for entry in gap["makes_without_definitions"]:
        profiles = ", ".join(entry["profiles"]) or "none"
        print(f"{entry['make']:<16} {entry['models']:>4} models  profiles: {profiles}")
    print("\n" + gap["note"])
    return 0


def cmd_steps(args) -> int:
    try:
        workflow = tune_workflow.TuneWorkflow()
        workflow.start(args.make, args.profile)
    except tune_workflow.WorkflowError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    definitions = tune_readiness.definitions_for_profile(args.profile, args.make)
    _dump({
        "make": args.make,
        "profile": args.profile,
        "steps": list(tune_workflow.STEPS),
        "definitions": [d["xdf_filename"] for d in definitions],
        "checksum": tune_readiness._checksum_status(args.profile),
        "flash": next(s for s in tune_readiness.profile_readiness(
            args.profile, args.make)["stages"] if s["stage"] == "flash"),
        "note": "Build with `build --plan`, or walk the same steps in the UI.",
    })
    return 0


# -- a complete build -------------------------------------------------------

def _plan_change(render: dict, item_id: str, row: int, col: int, new_value: float) -> dict:
    table = next((t for t in render["tables"] if t["id"] == item_id), None)
    if table is None:
        raise SystemExit(f"no table {item_id!r} in the rendered definition")
    return {
        "kind": "table", "id": item_id, "row": row, "col": col,
        "expected_raw": table["raw_values"][row][col],
        "value": new_value,
    }


def cmd_build(args) -> int:
    plan_path = Path(args.plan).expanduser()
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read plan: {exc}", file=sys.stderr)
        return 2
    for key in ("make", "profile", "definition", "image", "changes", "recommendation"):
        if not plan.get(key):
            print(f"plan is missing {key!r}", file=sys.stderr)
            return 2
    workflow = tune_workflow.TuneWorkflow()
    try:
        session = workflow.start(plan["make"], plan["profile"])
        workflow.choose_definition(session, plan["definition"])
        workflow.choose_source(session, str(Path(plan["image"]).expanduser()))
        review = workflow.set_edits(session, plan["changes"])["review"]
    except (tune_workflow.WorkflowError, TuningError, XdfError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    if not args.yes:
        print(f"plan {review['plan_sha256'][:16]} changes {len(review['changes'])} cell(s)")
        print(f"source {review['source']['sha256'][:16]} -> output "
              f"{review['output_sha256'][:16]}")
        print(f"\nTo build, repeat exactly:\n  {TUNING_ACKNOWLEDGEMENT}\n")
        return 0
    try:
        built = workflow.finalize(
            session,
            acknowledgement=TUNING_ACKNOWLEDGEMENT,
            recommendation=plan["recommendation"],
            expected_plan_sha256=review["plan_sha256"],
            accept_non_base_source=bool(plan.get("accept_non_base_source", True)),
            output_dir=args.out,
            apply_checksum_repair=bool(plan.get("apply_checksum_repair", True)),
        )
    except (tune_workflow.WorkflowError, TuningError, XdfError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    _dump({
        "path": built["path"],
        "plan_sha256": built["manifest"]["plan_sha256"],
        "output_sha256": built["manifest"]["output_sha256"],
        "checksum": built["checksum"],
        "repaired": built["repaired"],
        "flash_ready": False,
        "writes_ecu": False,
    })
    return 0


def cmd_example(args) -> int:
    try:
        workflow = tune_workflow.TuneWorkflow()
        session = workflow.start(args.make, args.profile)
        definition = workflow.choose_definition(session, args.definition)["definition"]
        source = workflow.choose_source(session, str(Path(args.image).expanduser()))
    except (tune_workflow.WorkflowError, XdfError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    image = FirmwareImage.from_file(str(Path(args.image).expanduser()))
    render = session.xdf.render(image, address_base=session.address_base)
    table = next((t for t in render["tables"]
                  if len(t["raw_values"]) > 1 and len(t["raw_values"][0]) > 1), None)
    if table is None:
        print("no table sized for an example edit in this definition", file=sys.stderr)
        return 1
    _dump({
        "_note": (
            "Fill in the edits and the evidence, then run: "
            "tune_bench.py build --plan <this file> --yes"
        ),
        "make": args.make,
        "profile": args.profile,
        "definition": args.definition,
        "definition_sha256": definition["sha256"],
        "image": str(Path(args.image).expanduser()),
        "image_sha256": source["source"]["sha256"],
        "address_base": session.address_base,
        "apply_checksum_repair": True,
        "accept_non_base_source": True,
        "changes": [_plan_change(render, table["id"], 0, 0,
                                 float(table["values"][0][0]) + 1.0)],
        "recommendation": {
            "mode": "operator",
            "title": "Describe the run or source behind this change",
            "rationale": "Why this cell, and what measurement supports the value",
        },
    })
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Tune an image offline, or list what can be tuned.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("readiness", help="per-make tuning readiness")
    p.add_argument("--make")
    p.add_argument("--json", action="store_true")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(func=cmd_readiness)

    p = sub.add_parser("gaps", help="makes with no calibration definition")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_gaps)

    p = sub.add_parser("steps", help="the ordered steps for one make/profile")
    p.add_argument("--make", required=True)
    p.add_argument("--profile", required=True)
    p.set_defaults(func=cmd_steps)

    p = sub.add_parser("build", help="build a tune file from a JSON plan")
    p.add_argument("--plan", required=True)
    p.add_argument("--out")
    p.add_argument("--yes", action="store_true",
                   help="build; without it the reviewed plan is printed and no file is written")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("example", help="print a plan skeleton for one image")
    p.add_argument("--make", required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--definition", required=True)
    p.add_argument("--image", required=True)
    p.set_defaults(func=cmd_example)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
