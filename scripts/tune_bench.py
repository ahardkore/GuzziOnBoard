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

    # for a make with no definition at all: what a dump could even support,
    # then an authored (unreviewed) definition for one specific profile
    python3 scripts/tune_bench.py screen --image dump.bin [--json]
    python3 scripts/tune_bench.py author --payload authored.json [--yes]

    # judge a definition from elsewhere before editing anything with it
    python3 scripts/tune_bench.py audit --xdf downloaded.xdf [--image dump.bin]

    # for a Denso SuperH/M32R dump, the ECU's own map lookup table states the
    # axes and data addresses; read it, then author the ordered ones
    python3 scripts/tune_bench.py denso --image dump.bin [--position 0x2C000]
    python3 scripts/tune_bench.py define --image dump.bin --family 21175-xxxx \
        --title "..." --provenance "..." --source "..." [--yes]

    # log-derived, review-only proposals for one table
    python3 scripts/tune_bench.py suggest --plan plan.json --table "Fuel Main" \\
        --log run.csv --x rpm --y tps --measured wideband --target target \\
        --out suggestions.json

    # build only the cells a reviewer accepted from that log
    python3 scripts/tune_bench.py build --plan plan.json \\
        --from-suggestions suggestions.json --accept 3:5,4:6 --yes

Every build also writes a review checklist beside the tune - what the build
proves, and every claim still open - as matching .json and .md files.

Exit codes: 0 on success, 1 when a step refused (the reason is printed), 2 on a
usage or input error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from guzzionboard import (changed_sites, definition_authoring, denso_draft,
                          denso_lookup, in_image_checksum, maps, tune_readiness,
                          tune_workflow, xdf_audit)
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
          f"{summary['startable']} startable (definition without a checksum path), "
          f"{summary['flash_open']} flash-open")
    print(f"  {summary['models_routed_to_an_editable_family']} models are routed to an "
          f"editable family; {summary['models_named_by_a_definition']} of them are named "
          "by a shipped definition (that is the number with a table to open)")
    authored_only = summary.get("editable_on_authored_only") or []
    if authored_only:
        print(f"  of the editable ones, {len(authored_only)} depend on an unreviewed "
              f"authored or recovered definition: {', '.join(authored_only)}")
    print()
    for make in report["makes"]:
        if not make["startable"]:
            verdict = "no definition"
        elif not make["tunable_now"]:
            # A definition ships and the edit stage still refuses it. Naming the
            # family is the difference between "nothing to edit" and "not
            # editable yet", and only one of those means author a definition.
            verdict = "edit blocked: " + ", ".join(
                f"{blocked['family']} ({blocked['stage']})"
                for blocked in make["blocked_families"]
            )
        else:
            verdict = ", ".join(make["editable_families"])
        named = make["model_count_named_by_a_definition"]
        fits = len(make.get("models_covered_by_applicability") or ())
        extra = f", {fits:>2} applicable only" if fits else ""
        print(f"{make['make']:<16} {make['model_count']:>4} models "
              f"({named:>3} named by a definition{extra})  {verdict}")
        if not args.verbose:
            continue
        for profile in make["profiles"]:
            blocker = profile["first_blocker"] or {}
            print(f"    {profile['profile']:<34} {profile['family']:<32} "
                  f"{(blocker.get('stage') or 'ready'):<11} {blocker.get('reason', '')[:70]}")
    for orphan in summary["orphan_definitions"]:
        print(f"\nunmapped: {orphan['label']} - {orphan['definitions']} definitions, "
              "no vehicle mapping")
    container_editors = report.get("container_editors") or []
    if container_editors:
        print("\nDedicated offline editors (separate from flat-binary XDF sessions):")
        for ed in container_editors:
            scope = ed.get("scope_summary") or f"{ed['editable_map_ids']} map IDs"
            makes = "/".join(ed["makes"]) if ed.get("makes") else ed["make"]
            print(
                f"  {makes:<22} {ed['label']} — {scope} "
                f"(checksum: {ed['checksum_family']}, CLI: {ed['cli']}, "
                f"hardware_tested={ed['hardware_tested']})"
            )
    source_profiles = summary.get("source_authorizable_profiles") or []
    if source_profiles:
        print("\nDocumented-source session authorization available: " + ", ".join(source_profiles))
        print("  Local bench testing is not a prerequisite. The default catalog gate stays closed;")
        print("  engine-off, compatible image, backup and per-write gates still apply.")
        print("  Default physical 5AM readback is incomplete, not verified success.")
    print("\nThis static inventory does not enable a connected-session ECU write.")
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


def cmd_screen(args) -> int:
    """What regions of a dump could claim to be tables - and never a title."""
    try:
        result = definition_authoring.screen_image(args.image)
    except (definition_authoring.DefinitionError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    if args.json:
        _dump(result)
        return 0
    image = result["image"]
    print(f"{image['bytes']} bytes, sha256 {image['sha256'][:16]}\n")
    if not result["regions"]:
        print("No region with table-like structure was found. That is a result, "
              "not a failure: nothing here justifies inventing a table.")
    for region in result["regions"]:
        shapes = ", ".join(
            f"{s['rows']}x{s['cols']}x{s['element_bytes']}B" for s in region["shapes"]
        ) or "no shape"
        print(f"0x{region['start']:X}-0x{region['end']:X}  entropy "
              f"{region['entropy']:.2f}  {shapes}")
    print("\nThese are consistency candidates, not table identities. Screen a region, "
          "then name every table yourself and say where its layout came from.")
    return 0


def cmd_pair(args) -> int:
    """What the difference between two images of one ECU actually is."""
    try:
        stock = _read_image(args.stock)
        edited = _read_image(args.edited)
        report = denso_draft.compare_images(
            stock, edited, position=_offset(args.position))
    except (denso_lookup.DensoLayoutError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    payload = report.as_dict()
    if args.json:
        _dump(payload)
        return 0
    print(f"stock  {report.stock_digest[:16]}  ({len(stock)} bytes)")
    print(f"edited {report.edited_digest[:16]}")
    if report.differing_bytes == 0:
        print("\nThe two files are identical.")
        return 0
    print(f"\n{report.differing_bytes} bytes differ in {report.differing_ranges} "
          f"ranges:")
    print(f"  {report.inside_tables:>6} inside a table the descriptor table declares "
          f"({report.tables_changed} of {report.tables_total} tables)")
    print(f"  {report.outside_tables:>6} outside every declared table")
    if report.erased_block_used:
        print("  the edit writes into a block that the stock image leaves erased (0xFF)")
    print()
    if report.verdict == "calibration-edit":
        print("Every changed byte is in a table this ECU's own descriptor table "
              "declares, so the edit is a calibration change.")
    elif report.verdict == "outside-every-declared-table":
        print("No changed byte is in a declared calibration table. The difference is "
              "in code, pointers or something the descriptor table does not describe, "
              "so no XDF for this calibration would show it - and editing a table in "
              "that XDF would not reproduce this file.")
    else:
        print("The edit is part calibration and part something else; read the two "
              "counts above separately.")
    print("\nThis says what changed, not what it does, and nothing about checksums.")
    return 0


def cmd_checksums(args) -> int:
    """Which families were scanned for a checksum, and what the scan found."""
    verdicts = in_image_checksum.load_verdicts()
    if args.json:
        _dump({"schema": in_image_checksum.SCHEMA,
               "summary": in_image_checksum.summary(),
               "families": [v.as_dict() for v in verdicts]})
        return 0
    summary = in_image_checksum.summary()
    print(f"{summary['families']} family verdict(s); 'absent' needs at least "
          f"{summary['minimum_images_for_absent']} independent images:")
    for verdict in verdicts:
        if verdict.algorithm:
            label = f"algorithm {verdict.algorithm} shipped"
        else:
            label = ("no checksum exists" if verdict.verdict == "absent"
                     else "not implemented")
        print(f"\n  {verdict.family:<28} {verdict.verdict:<14} "
              f"({label}, {verdict.images_checked} image(s) scanned)")
        print(f"    {verdict.as_dict()['claim']}")
        if verdict.covers_sizes:
            sizes = ", ".join(f"{size:,} B" for size in verdict.covers_sizes)
            print(f"    verified on: {sizes}")
        for limit in verdict.limits:
            print(f"    limit: {limit}")
        # The part a size would otherwise hide: same make, same size, and the
        # rule still refuses it.  Reported apart from `limits` so it is not
        # mistaken for a caveat on the algorithm itself.
        for item in verdict.uncovered:
            print(f"    NOT covered: {item}")
    print("\nA family with no verdict here is neither scanned nor claimed; it "
          "reads as 'unavailable' at the checksum stage, which is the honest "
          "state of not having looked.")
    return 0


def cmd_sites(args) -> int:
    """Every changed byte between two images, located and classified."""
    try:
        stock = _read_image(args.stock)
        edited = _read_image(args.edited)
        payload = changed_sites.describe_sites(
            stock, edited, position=_offset(args.position))
    except (denso_lookup.DensoLayoutError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    if args.json:
        _dump(payload)
        return 0
    print(f"{payload['total_changed_bytes']} changed bytes in "
          f"{len(payload['sites'])} site(s), against the descriptor table at "
          f"0x{payload['lookup_table_offset']:X}:")
    print(changed_sites.summary(payload))
    shown = payload["sites"]
    if args.only:
        shown = [s for s in shown if s["kind"] == args.only]
    for site in shown[: args.limit]:
        print(f"\n  {site['offset_hex']:>10}  {site['kind']}"
              + (f" (descriptor {site['descriptor_hex']})"
                 if site["descriptor_hex"] else ""))
        print(f"    before {site['context_before_hex']} "
              f"[{site['run_before_hex']}] {site['context_after_hex']}")
        print(f"    after  {site['context_before_hex']} "
              f"[{site['run_after_hex']}] {site['context_after_hex']}")
    if len(shown) > args.limit:
        print(f"\n  ... {len(shown) - args.limit} more site(s); "
              f"use --limit or --json")
    print(f"\n{payload['note']}")
    return 0


def cmd_draft(args) -> int:
    """A descriptor table as an editable, uncommitted, openly unnamed draft."""
    try:
        image = _read_image(args.image)
        draft = denso_draft.draft_from_image(
            image, profile=args.profile, family=args.family,
            provenance=args.provenance, source=args.source,
            position=_offset(args.position), max_tables=args.max_tables)
    except (denso_lookup.DensoLayoutError, OSError, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    if args.json:
        _dump(draft.payload)
        return 0
    print(draft.describe())
    if args.out:
        text = draft.to_xdf()
        Path(args.out).write_text(text, encoding="utf-8")
        report = xdf_audit.audit_xdf(args.out)
        print(f"\nwrote {args.out} ({len(text)} bytes) as "
              f"{xdf_audit.verdict(report)}")
    else:
        print("\n(pass --out FILE to write the XDF; nothing was written)")
    print("\nEvery title is a shape and an address. A descriptor cannot say a table "
          "is fuel, and this draft does not pretend otherwise.")
    return 0


def _read_image(path: str) -> bytes:
    data = Path(path).read_bytes()
    if not data:
        raise OSError(f"{path} is empty")
    return data


def _offset(value: str | None) -> int | None:
    return int(value, 16) if value else None


def cmd_audit(args) -> int:
    """Judge a third-party definition before anyone edits a calibration with it."""
    try:
        if args.image:
            report = xdf_audit.audit_against_image(
                args.xdf, args.image,
                address_base=int(args.address_base, 16) if args.address_base else 0,
            )
        else:
            report = xdf_audit.audit_xdf(args.xdf)
    except (maps.XdfError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    report["verdict"] = xdf_audit.verdict(report)
    if args.json:
        _dump(report)
        return 0 if report["verdict"] != "refused" else 1
    print(f"{report['path']}: {report['verdict']}")
    print(f"  {report['counts']['tables']} tables, {report['counts']['constants']} "
          f"constants, {report['counts']['flags']} flags; "
          f"{report['bytes']} bytes, format {report['format_version'] or 'unstated'}, "
          f"{report['byte_order']}-endian")
    if report.get("rendered") is not None and args.image:
        print(f"  rendered {report['rendered']} tables against {report['image_bytes']} bytes")
    for finding in report["findings"]:
        print(f"  [{finding['level']}] {finding['code']}: {finding['detail']}")
        for item in finding["items"][:6]:
            print(f"      - {item}")
        if len(finding["items"]) > 6:
            print(f"      ... {len(finding['items']) - 6} more")
    if report["verdict"] == "refused":
        print("\nThis definition is refused. Do not edit a calibration with it: a "
              "definition that names an address no image has, or whose tables render "
              "as one repeated value, produces plausible numbers from bytes that "
              "mean nothing.")
        return 1
    print("\nStructurally plausible, not verified. Nothing here says a table is fuel "
          "or ignition - that needs a named source.")
    return 0


def cmd_denso(args) -> int:
    """Read a Denso dump's own map lookup table and report what it declares."""
    try:
        data = Path(args.image).read_bytes()
    except OSError as exc:
        print(f"cannot read {args.image}: {exc}", file=sys.stderr)
        return 2
    try:
        report = denso_lookup.describe(
            data, position=int(args.position, 16) if args.position else None)
    except denso_lookup.DensoLayoutError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    if args.json:
        _dump(report)
        return 0
    print(f"lookup table at 0x{report['lookup_table_offset']:X}: "
          f"{report['descriptors']} descriptors "
          f"({report['maps_3d']} 3D, {report['maps_2d']} 2D)")
    if report["unordered_axes"]:
        print(f"  {report['unordered_axes']} of them have unordered axis "
              "breakpoints - treat those as misplaced, not as tables")
    if report["data_regions_overlap"]:
        print("  warning: two descriptors claim overlapping data")
    for row in report["tables"][:args.limit]:
        axes = ", ".join(f"{k} {v['first']:g}..{v['last']:g}"
                         for k, v in row["axes"].items())
        marker = "" if row["axes_ordered"] else "  [unordered]"
        print(f"  0x{row['address']:X}  {row['table'].split(' (')[0]:24} "
              f"{row['z_bits']}b  {axes}{marker}")
    if len(report["tables"]) > args.limit:
        print(f"  ... {len(report['tables']) - args.limit} more (--limit)")
    print("\nA descriptor states an axis pair and its data; it does not name the "
          "function. These are shapes and addresses, not fuel or ignition tables. "
          "`define --yes` turns the ordered ones into an authored definition.")
    return 0


def cmd_define(args) -> int:
    """Turn a Denso dump's own descriptors into an authored definition."""
    try:
        data = Path(args.image).read_bytes()
    except OSError as exc:
        print(f"cannot read {args.image}: {exc}", file=sys.stderr)
        return 2
    if not args.source:
        print("refused: --source must say where the layout came from",
              file=sys.stderr)
        return 2
    try:
        result = denso_lookup.to_definition_payload(
            data,
            family=args.family,
            title=args.title,
            provenance=args.provenance,
            profile=args.profile,
            image_sha256=hashlib.sha256(data).hexdigest(),
            source=args.source,
            position=int(args.position, 16) if args.position else None,
            require_ordered=not args.keep_unordered,
        )
    except denso_lookup.DensoLayoutError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    if not result["payload"]["tables"]:
        print("refused: no descriptor had ordered axes, so nothing is safe to "
              "turn into a table", file=sys.stderr)
        return 1
    if not args.yes:
        _dump({
            "dry_run": True,
            "would_write": "an authored, unreviewed .xdf in the authoring directory",
            "family": args.family,
            "profile": args.profile,
            "tables": len(result["payload"]["tables"]),
            "skipped_unordered": len(result["skipped"]),
            "lookup_table_offset": hex(result["screened"]["lookup_table_offset"]),
        })
        return 0
    try:
        built = definition_authoring.build_definition(result["payload"])
    except definition_authoring.DefinitionError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    _dump({**built, "skipped_unordered": len(result["skipped"])})
    print("definition authorised for review only: its tables are shapes at "
          "offsets, not named functions, and nothing certifies a tune built "
          "from it", file=sys.stderr)
    return 0


def cmd_author(args) -> int:
    """Write an authored, unreviewed definition from a JSON payload."""
    try:
        payload = json.loads(Path(args.payload).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read {args.payload}: {exc}", file=sys.stderr)
        return 2
    if args.profile:
        payload = {**payload, "profile": args.profile}
    if not args.yes:
        _dump({
            "dry_run": True,
            "would_write": "an authored, unreviewed .xdf in the authoring directory",
            "profile": payload.get("profile"),
            "family": payload.get("family"),
            "tables": [
                {k: t.get(k) for k in ("title", "address", "rows", "cols", "element_bytes")}
                for t in payload.get("tables") or []
                if isinstance(t, dict)
            ],
            "note": (
                "Nothing is written without --yes. Every table name and address in "
                "the payload is the author's claim; this command checks that the "
                "claims are stated, not that they are true."
            ),
        })
        return 0
    try:
        result = definition_authoring.build_definition(payload)
    except definition_authoring.DefinitionError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    _dump(result)
    print(
        "\nAuthored and unreviewed. If the payload named a profile, that profile's "
        "definition stage becomes `authored-only` and the checksum stage still "
        "blocks: nothing certifies a tune built from this file.",
        file=sys.stderr,
    )
    return 0


def cmd_steps(args) -> int:
    try:
        workflow = tune_workflow.TuneWorkflow()
        workflow.start(args.make, args.profile)
    except tune_workflow.WorkflowError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    definitions = tune_readiness.definitions_for_profile(args.profile, args.make)
    readiness = tune_readiness.profile_readiness(args.profile, args.make)
    _dump({
        "make": args.make,
        "profile": args.profile,
        "steps": list(tune_workflow.STEPS),
        "definitions": [d["xdf_filename"] for d in definitions],
        # Listed apart from the archive's: authored files are not reviewed, and
        # a session that pins one has to know that before it names a table.
        "authored_definitions": [
            row["xdf_filename"] for row in readiness["authored_definitions"]
        ],
        "first_blocker": (readiness["first_blocker"] or {}).get("stage"),
        "checksum": tune_readiness._checksum_status(args.profile),
        "flash": next(s for s in tune_readiness.profile_readiness(
            args.profile, args.make)["stages"] if s["stage"] == "flash"),
        "note": "Build with `build --plan`, or walk the same steps in the UI.",
    })
    return 0


# -- a complete build -------------------------------------------------------

def _read_plan(path: str) -> dict:
    plan_path = Path(path).expanduser()
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read plan: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    for key in ("make", "profile", "definition", "image", "recommendation"):
        if not plan.get(key):
            print(f"plan is missing {key!r}", file=sys.stderr)
            raise SystemExit(2)
    return plan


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
    plan = _read_plan(args.plan)
    if args.from_suggestions:
        try:
            document = json.loads(
                Path(args.from_suggestions).expanduser().read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            print(f"cannot read suggestions: {exc}", file=sys.stderr)
            return 2
        if not args.accept:
            print("--from-suggestions also needs --accept row:col[,row:col]", file=sys.stderr)
            return 2
        try:
            plan["changes"] = _accepted_changes(document, args.accept)
        except SystemExit as exc:
            print(str(exc), file=sys.stderr)
            return 2
        plan["recommendation"] = {
            **(plan.get("recommendation") or {}),
            "mode": "afr-log",
            "title": str(plan.get("recommendation", {}).get("title") or "Offline AFR log"),
            "rationale": (
                f"{len(plan['changes'])} cell(s) accepted from the reviewed log "
                f"proposals for {document.get('table', '')} against "
                f"{document.get('image', '')}; remaining proposals were declined."
            ),
        }
    if not plan.get("changes"):
        print("plan is missing 'changes' (or pass --from-suggestions)", file=sys.stderr)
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
            measured=bool(plan.get("measured", False)),
        )
    except (tune_workflow.WorkflowError, TuningError, XdfError, OSError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    # The human summary goes to stderr so stdout stays one JSON document: this
    # command is meant to be piped into something, and a prefix of prose makes
    # that impossible.
    checklist = built["checklist"]
    summary = checklist["summary"]
    note = sys.stderr.write
    note(f"{built['path']}\n")
    note(f"  checksum   {built['checksum']['status']}\n")
    if built["repaired"]:
        note(f"  repaired   {built['repaired']['path']}\n")
    note(f"  review     {summary['verified']} of {summary['total']} verified, "
         f"{summary['open']} open\n")
    for item in checklist["items"]:
        if item["status"] != "verified":
            note(f"    [ ] {item['ask']}\n")
            note(f"        {(item.get('note') or item['why'])[:110]}\n")
    note(f"  checklist  {built['checklist_files']['markdown']}\n")
    _dump({
        "path": built["path"],
        "plan_sha256": built["manifest"]["plan_sha256"],
        "output_sha256": built["manifest"]["output_sha256"],
        "checksum": built["checksum"],
        "repaired": built["repaired"],
        "checklist": built["checklist_files"],
        "review_open": summary["open"],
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


# -- log-derived edit suggestions -------------------------------------------

def _load_log(path: str) -> list[dict]:
    """Read a JSON array or a headed CSV export; anything else is refused."""
    text = Path(path).expanduser().read_text(encoding="utf-8-sig")
    stripped = text.lstrip()
    if stripped.startswith("["):
        rows = json.loads(text)
        if not isinstance(rows, list):
            raise SystemExit("log JSON must be a list of row objects")
        return rows
    import csv
    import io

    return list(csv.DictReader(io.StringIO(text)))


def cmd_suggest(args) -> int:
    plan = _read_plan(args.plan)
    try:
        rows = _load_log(args.log)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read log: {exc}", file=sys.stderr)
        return 2
    workflow = tune_workflow.TuneWorkflow()
    try:
        session = workflow.start(plan["make"], plan["profile"])
        workflow.choose_definition(session, plan["definition"])
        workflow.choose_source(session, str(Path(plan["image"]).expanduser()))
        report = workflow.suggest_edits(
            session, args.table, rows,
            x_channel=args.x, y_channel=args.y,
            measured_afr_channel=args.measured,
            target_afr_channel=args.target or "",
            target_afr_constant=args.target_afr_constant,
            min_samples=args.min_samples,
            max_correction_percent=args.max_correction,
            max_afr_stddev=args.max_stddev,
            time_channel=args.time or "",
            timestamp_unit=args.timestamp_unit,
            wideband_delay_ms=args.wideband_delay_ms,
        )
    except (tune_workflow.WorkflowError, TuningError, XdfError, OSError, KeyError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    document = {
        "_note": (
            "Review-only proposals. Accept cells with build --from-suggestions "
            "--accept row:col[,row:col] - nothing is written by this step."
        ),
        "make": plan["make"],
        "profile": plan["profile"],
        "definition": plan["definition"],
        "image": plan["image"],
        "table": args.table,
        "summary": {
            "rows_received": report["rows_received"],
            "rows_used": report["rows_used"],
            "candidates": len(report["candidates"]),
            "skipped": report["skipped"],
        },
        "candidates": report["candidates"],
        "cells": report["cells"],
    }
    if args.out:
        Path(args.out).expanduser().write_text(
            json.dumps(document, indent=2) + "\n", encoding="utf-8"
        )
        print(f"{len(report['candidates'])} candidate cell(s) written to {args.out}")
        for candidate in report["candidates"]:
            print(f"  {candidate['_cell']:<8} x={candidate['_x']} y={candidate['_y']} "
                  f"{candidate['_correction_percent']:+.2f}% "
                  f"value {candidate['value']} ({candidate['_samples']} samples)")
        return 0
    _dump(document)
    return 0


def _accepted_changes(document: dict, accept: str) -> list[dict]:
    """The candidate edits a reviewer named explicitly, in their own order."""
    wanted = [token.strip() for token in accept.split(",") if token.strip()]
    if not wanted:
        raise SystemExit("--accept needs at least one row:col")
    by_cell = {candidate["_cell"]: candidate for candidate in document.get("candidates", [])}
    changes = []
    for cell in wanted:
        candidate = by_cell.get(cell)
        if candidate is None:
            offered = ", ".join(sorted(by_cell)) or "none"
            raise SystemExit(f"{cell!r} is not a proposed cell (offered: {offered})")
        changes.append({
            "kind": candidate["kind"],
            "id": candidate["id"],
            "row": candidate["row"],
            "col": candidate["col"],
            "expected_raw": candidate["expected_raw"],
            "value": candidate["value"],
        })
    return changes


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

    p = sub.add_parser("screen", help="regions of a dump that could be tables")
    p.add_argument("--image", required=True)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_screen)

    p = sub.add_parser("pair", help="what differs between two images of one ECU")
    p.add_argument("--stock", required=True)
    p.add_argument("--edited", required=True)
    p.add_argument("--position", help="lookup-table offset in hex, if known")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pair)

    p = sub.add_parser("checksums",
                       help="recorded in-image checksum verdicts, by family")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_checksums)

    p = sub.add_parser("sites", help="locate and classify every changed byte")
    p.add_argument("--stock", required=True)
    p.add_argument("--edited", required=True)
    p.add_argument("--position", help="lookup-table offset in hex, if known")
    p.add_argument("--only", choices=("calibration", "erased-in-stock", "program"),
                   help="show only one kind of site")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_sites)

    p = sub.add_parser("draft", help="turn a Denso descriptor table into a draft XDF")
    p.add_argument("--image", required=True)
    p.add_argument("--profile", required=True, help="catalog profile id")
    p.add_argument("--family", required=True, help="ECU family name for the header")
    p.add_argument("--provenance", required=True,
                   help="where the image and the layout came from (>=16 chars)")
    p.add_argument("--source", required=True,
                   help="what the descriptor-table offset rests on")
    p.add_argument("--position", help="lookup-table offset in hex, if known")
    p.add_argument("--max-tables", type=int, help="emit only the first N tables")
    p.add_argument("--out", help="write the XDF here instead of only reporting")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_draft)

    p = sub.add_parser("audit", help="judge a third-party definition")
    p.add_argument("--xdf", required=True)
    p.add_argument("--image", help="also check the definition against this image")
    p.add_argument("--address-base", help="image base offset in hex, e.g. 0x4000")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("denso", help="read a Denso dump's own map lookup table")
    p.add_argument("--image", required=True)
    p.add_argument("--position", help="lookup-table offset in hex, if you know it")
    p.add_argument("--limit", type=int, default=20, help="descriptors to print")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_denso)

    p = sub.add_parser("define", help="author a definition from a Denso dump")
    p.add_argument("--image", required=True)
    p.add_argument("--family", required=True, help="ECU family this dump belongs to")
    p.add_argument("--title", required=True)
    p.add_argument("--provenance", required=True,
                   help="which dump this was authored against and where the layout came from")
    p.add_argument("--source", required=True,
                   help="where the lookup-table layout came from (document, disassembly)")
    p.add_argument("--profile", help="catalog profile this file describes")
    p.add_argument("--position", help="lookup-table offset in hex, if you know it")
    p.add_argument("--keep-unordered", action="store_true",
                   help="also turn descriptors with unordered axes into tables")
    p.add_argument("--yes", action="store_true",
                   help="write; without it the result is summarised and nothing is written")
    p.set_defaults(func=cmd_define)

    p = sub.add_parser("author", help="write an authored, unreviewed definition")
    p.add_argument("--payload", required=True,
                   help="JSON with title, family, provenance and tables[]")
    p.add_argument("--profile", help="catalog profile this file describes")
    p.add_argument("--yes", action="store_true",
                   help="write; without it the payload is summarised and nothing is written")
    p.set_defaults(func=cmd_author)

    p = sub.add_parser("steps", help="the ordered steps for one make/profile")
    p.add_argument("--make", required=True)
    p.add_argument("--profile", required=True)
    p.set_defaults(func=cmd_steps)

    p = sub.add_parser("build", help="build a tune file from a JSON plan")
    p.add_argument("--plan", required=True)
    p.add_argument("--out")
    p.add_argument("--from-suggestions",
                   help="suggestions.json from `suggest`; only --accept cells are used")
    p.add_argument("--accept",
                   help="row:col[,row:col] cells to accept from the suggestions file")
    p.add_argument("--yes", action="store_true",
                   help="build; without it the reviewed plan is printed and no file is written")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("suggest", help="log-derived, review-only edit proposals")
    p.add_argument("--plan", required=True)
    p.add_argument("--table", required=True, help="table id or title in the definition")
    p.add_argument("--log", required=True, help="JSON array or headed CSV export")
    p.add_argument("--x", required=True)
    p.add_argument("--y", required=True)
    p.add_argument("--measured", required=True, help="wideband AFR channel")
    p.add_argument("--target", help="target AFR channel")
    p.add_argument("--target-afr-constant", type=float)
    p.add_argument("--time")
    p.add_argument("--timestamp-unit", default="seconds", choices=("seconds", "milliseconds"))
    p.add_argument("--wideband-delay-ms", type=float, default=0.0)
    p.add_argument("--min-samples", type=int, default=3)
    p.add_argument("--max-correction", type=float, default=10.0)
    p.add_argument("--max-stddev", type=float, default=0.5)
    p.add_argument("--out", help="write the proposals here instead of stdout")
    p.set_defaults(func=cmd_suggest)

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
