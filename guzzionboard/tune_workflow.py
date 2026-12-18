"""The guided offline tuning workflow, one step at a time.

:mod:`guzzionboard.tune_readiness` answers *what can be tuned*.  This module is
the other half: the ordered steps an operator actually walks to turn a dump into
a reviewed tune file, with the state carried between steps so the next one cannot
silently start from different bytes.

The order is the point.  A definition is chosen before an image is opened, an
image is hashed before its tables are rendered, edits are applied against the
hashes the operator reviewed, and the checksum provider is bound to the family
the readiness view reported - so a definition from the wrong ECU family cannot be
applied to an image that merely happens to be the right size.

Edits can start from a log instead of from intuition: :meth:`TuneWorkflow.suggest_edits`
runs the offline log analysis against one rendered table and stages nothing.  Its
review-only proposals become edits only when the operator names the cells and
says which proposal rows they accept, and the resulting plan is the ordinary
plan - same hashes, same preview, same gate.

Nothing here writes to an ECU.  ``finalize`` produces a local tune image plus the
ordinary tuning manifest through :func:`guzzionboard.tuning.build_tune`, which
keeps its own liability acknowledgement, evidence requirement and non-base-source
opt-in.  The session never turns those off.
"""
from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import tune_readiness, tune_review
from .checksums import ChecksumProvider
from .firmware import FirmwareImage
from .maps import XdfError, XdfFile, fitment, read_xdf_bytes
from .tuning import (
    TUNING_ACKNOWLEDGEMENT,
    TuningError,
    build_tune,
    preview_tune,
)

SCHEMA = "guzzionboard.tune-workflow/v1"

STEPS = ("definition", "source", "edits", "review", "finalize")

#: How long a session may sit between steps before it must be started again.
#: Long enough for a real editing pass, short enough that an abandoned session
#: does not linger in memory with a loaded image and a passed acknowledgement.
SESSION_TTL_SECONDS = 4 * 60 * 60


class WorkflowError(ValueError):
    """A workflow step was attempted out of order or against changed bytes."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class TuneSession:
    """One guided tuning pass, from definition choice to a built tune file."""

    make: str
    profile: str
    session_id: str = field(default_factory=lambda: secrets.token_hex(12))
    created_at: float = field(default_factory=time.time)
    definition: str = ""
    definition_sha256: str = ""
    source_path: str = ""
    source_sha256: str = ""
    source_bytes: int = 0
    address_base: int | None = None
    image: FirmwareImage | None = None
    xdf: XdfFile | None = None
    changes: list[dict] = field(default_factory=list)
    review: dict | None = None
    built: dict | None = None
    history: list[dict] = field(default_factory=list)

    # -- bookkeeping ------------------------------------------------------
    def _record(self, step: str, **detail: Any) -> None:
        self.history.append({"at": time.time(), "step": step, **detail})

    def expired(self, now: float | None = None) -> bool:
        return ((now or time.time()) - self.created_at) > SESSION_TTL_SECONDS

    @property
    def completed(self) -> tuple[str, ...]:
        done = []
        if self.definition and self.definition_sha256:
            done.append("definition")
        if self.source_sha256:
            done.append("source")
        if self.changes:
            done.append("edits")
        if self.review:
            done.append("review")
        if self.built:
            done.append("finalize")
        return tuple(done)

    @property
    def next_step(self) -> str | None:
        done = set(self.completed)
        return next((step for step in STEPS if step not in done), None)

    def status(self) -> dict:
        """What the browser needs to render the stepper - and nothing more."""
        return {
            "session_id": self.session_id,
            "make": self.make,
            "profile": self.profile,
            "steps": list(STEPS),
            "completed": list(self.completed),
            "next_step": self.next_step,
            "definition": (
                {
                    "filename": self.definition,
                    "sha256": self.definition_sha256,
                    "title": self.xdf.title if self.xdf else "",
                    "tables": len(self.xdf.tables) if self.xdf else 0,
                } if self.definition else None
            ),
            "source": (
                {
                    "path": self.source_path,
                    "sha256": self.source_sha256,
                    "bytes": self.source_bytes,
                    "address_base": self.address_base,
                } if self.source_sha256 else None
            ),
            "changes": len(self.changes),
            "review": self.review,
            "built": (
                {
                    "path": self.built["path"],
                    "review_open": (self.built.get("checklist") or {}).get(
                        "summary", {}).get("open"),
                    "output_sha256": self.built["manifest"]["output_sha256"],
                    "plan_sha256": self.built["manifest"]["plan_sha256"],
                } if self.built else None
            ),
            "history": list(self.history),
            "research_only": True,
            "flash_ready": False,
            "writes_ecu": False,
        }


class TuneWorkflow:
    """Sessions keyed by id, with the readiness check in front of step one."""

    def __init__(self) -> None:
        self._sessions: dict[str, TuneSession] = {}

    # -- lifecycle --------------------------------------------------------
    def _prune(self) -> None:
        now = time.time()
        for key in [k for k, s in self._sessions.items() if s.expired(now)]:
            del self._sessions[key]

    def session(self, session_id: str) -> TuneSession:
        self._prune()
        found = self._sessions.get(str(session_id or ""))
        if found is None:
            raise WorkflowError(
                "no such tuning session; start one and work through its steps"
            )
        return found

    def start(self, make: str, profile: str) -> TuneSession:
        """Open a session, refusing a pairing the readiness view does not offer."""
        report = tune_readiness.readiness_report()
        entry = next((m for m in report["makes"] if m["make"] == make), None)
        if entry is None:
            raise WorkflowError(f"{make!r} is not a make this catalog maps")
        offered = [p["profile"] for p in entry["profiles"]]
        if profile not in offered:
            raise WorkflowError(
                f"{profile!r} is not a profile this build routes {make!r} to "
                f"(offered: {', '.join(offered) or 'none'})"
            )
        ready = tune_readiness.profile_readiness(profile)
        # An authored definition is a weaker thing than a shipped one, but it is
        # the answer this build's own completeness message asks the operator to
        # produce, so refusing it would make that advice a loop.
        if not ready["definitions"] and not ready["authored_definitions"]:
            raise WorkflowError(
                f"{ready['family']} has no calibration definition in this build: "
                f"{ready['first_blocker']['reason']}"
            )
        session = TuneSession(make=make, profile=profile)
        session._record("start", make=make, profile=profile,
                        definitions=len(ready["definitions"]))
        self._sessions[session.session_id] = session
        return session

    # -- step 1: definition ----------------------------------------------
    def choose_definition(self, session: TuneSession, reference: str) -> dict:
        """Pin one bundled definition by filename and hash its exact bytes."""
        candidates = tune_readiness.definitions_for_profile(session.profile, session.make)
        by_name = {row["xdf_filename"]: row for row in candidates}
        # Authored files are offered by filename like any other, and stay marked
        # so the session can say which kind of definition it pinned.
        authored = {
            row["xdf_filename"]: row
            for row in tune_readiness.authored_definitions(session.profile)
        }
        by_name.update(authored)
        if reference not in by_name:
            raise WorkflowError(
                f"{reference!r} is not a definition this build ships for "
                f"{session.profile} (available: {', '.join(sorted(by_name)) or 'none'})"
            )
        from . import maps as maps_module

        # Recovered files live outside the reviewed library. Pin the exact
        # reported file rather than a same-named local override.
        if by_name[reference].get("recovered"):
            path = by_name[reference]["path"]
        else:
            path = next(
                (x.path for x in maps_module.available_xdfs()
                 if x.path and Path(x.path).name == reference), None,
            )
        if not path:
            raise WorkflowError(f"{reference!r} is catalogued but not readable on disk")
        raw = read_xdf_bytes(path)
        digest = _sha256(raw)
        # Parse the same bytes that were hashed: a file edited between two reads
        # must not leave a session whose hash describes a different definition.
        xdf = XdfFile.from_string(raw.decode("ISO-8859-1"))
        xdf.path = str(path)
        session.definition = reference
        session.definition_sha256 = digest
        session.xdf = xdf
        session.changes = []
        session.review = None
        session.built = None
        session._record("definition", filename=reference, sha256=digest)
        return {
            "definition": {
                "filename": reference,
                "sha256": digest,
                "title": xdf.title,
                "version": xdf.version,
                "tables": len(xdf.tables),
                "constants": len(xdf.constants),
                "research_only": bool(by_name[reference].get("research_only")),
                "authored": bool(by_name[reference].get("authored")),
                "review_status": str(by_name[reference].get("review_status") or ""),
                "fitment": fitment(path),
            },
            "status": session.status(),
        }

    # -- step 2: source image --------------------------------------------
    def choose_source(self, session: TuneSession, path: str,
                      *, address_base: int | None = None) -> dict:
        """Load and hash an image, reporting what fitment the size implies."""
        if not session.definition_sha256 or session.xdf is None:
            raise WorkflowError("choose a calibration definition first")
        image = FirmwareImage.from_file(path)
        if not 0 < image.size <= 16 * 1024 * 1024:
            raise WorkflowError("research images must be between 1 byte and 16 MiB")
        effective = (
            session.xdf.suggest_address_base(image.size)
            if address_base is None else address_base
        )
        session.image = image
        session.source_path = image.path
        session.source_sha256 = image.sha256
        session.source_bytes = image.size
        session.address_base = effective
        session.changes = []
        session.review = None
        session.built = None
        session._record("source", path=image.path, sha256=image.sha256,
                        bytes=image.size, address_base=effective)
        return {
            "source": {
                "path": image.path,
                "sha256": image.sha256,
                "bytes": image.size,
                "address_base": effective,
                "region_size": session.xdf.region_size,
            },
            "definition_matches_size": session.xdf.region_size in (0, image.size),
            "status": session.status(),
        }

    # -- step 3: edits ----------------------------------------------------
    def set_edits(self, session: TuneSession, changes: list[dict]) -> dict:
        """Validate edits against the loaded image without writing anything."""
        if session.image is None or session.xdf is None:
            raise WorkflowError("load a source image before editing")
        if not isinstance(changes, list) or not changes:
            raise WorkflowError("at least one change is required")
        preview = preview_tune(
            session.image, session.xdf, changes,
            source_is_base_map=False,
            address_base=session.address_base,
            # Reviewing a declared-checksum definition has to plan with the
            # provider, or the very next step is the only one that would notice.
            checksum_provider=_provider_for_declared(session.xdf),
        )
        session.changes = changes
        session.review = preview
        session.built = None
        session._record("edits", count=len(changes),
                        plan_sha256=preview["plan_sha256"])
        return {"review": preview, "status": session.status()}

    # -- step 3a: log-derived edits ---------------------------------------
    def suggest_edits(self, session: TuneSession, table_ref: str,
                      rows: list[dict], **analysis: Any) -> dict:
        """Bin an offline log against one rendered table.  Stages nothing.

        A wideband log proposes a bounded fuel change per cell; accepting all of
        them is exactly how a tune goes wrong, so this returns the report and a
        *candidate* edit list that ``set_edits`` would accept, with the table
        and its plan left alone.  The operator has to pick cells (``include``)
        and pass them back as ordinary edits.
        """
        from .map_analysis import LogAnalysisError, analyze_fuel_log

        if session.image is None or session.xdf is None:
            raise WorkflowError("load a definition and a source image before analysing a log")
        rendered = session.xdf.render(session.image, address_base=session.address_base)
        matches = [t for t in rendered["tables"]
                   if t.get("id") == table_ref or t.get("title") == table_ref]
        if len(matches) != 1:
            raise WorkflowError(
                f"no unique rendered table matches {table_ref!r} in this definition"
            )
        table = matches[0]
        raw_target_tbl = analysis.pop("target_afr_table", None)
        if raw_target_tbl is not None:
            if isinstance(raw_target_tbl, str) and raw_target_tbl.strip():
                t_ref = raw_target_tbl.strip()
                t_matches = [t for t in rendered["tables"]
                             if t.get("id") == t_ref or t.get("title") == t_ref]
                if len(t_matches) != 1:
                    raise WorkflowError(
                        f"no unique rendered target AFR table matches {t_ref!r} in this definition"
                    )
                analysis["target_afr_table"] = t_matches[0]
            elif isinstance(raw_target_tbl, dict):
                analysis["target_afr_table"] = raw_target_tbl
        try:
            report = analyze_fuel_log(table, rows, **analysis)
        except LogAnalysisError as exc:
            raise WorkflowError(str(exc)) from exc
        # A corrected value finer than one raw step cannot become a change: the
        # build would either round to the value already stored (and be refused
        # as "unchanged") or land somewhere the reviewer was not shown.  The
        # proposal is still reported as a cell, with the reason it is not
        # offered as a candidate.
        quantum = _raw_quantum(session.xdf, table["id"])
        cells = []
        for proposal in report["cells"]:
            resulting = proposal.get("proposed_value")
            offered = resulting is not None and quantum is not None and (
                abs(resulting - proposal["before"]) >= quantum / 2
            )
            cells.append({
                **proposal,
                "raw_step": quantum,
                "offerable": bool(offered),
                "offer_note": (
                    "" if offered else
                    "the corrected value is inside one raw step, so no edit can "
                    "represent it; measure this cell with more operating-point "
                    "separation (or leave it as it is)"
                ),
            })
        candidates = [
            {
                "kind": "table",
                "id": proposal["id"],
                "row": proposal["row"],
                "col": proposal["col"],
                "expected_raw": proposal["expected_raw"],
                "value": round(proposal["proposed_value"], 6),
                "_cell": f"{proposal['row']}:{proposal['col']}",
                "_x": proposal["x"],
                "_y": proposal["y"],
                "_correction_percent": proposal["correction_percent"],
                "_samples": proposal["samples"],
            }
            for proposal in report["proposals"]
            if abs(proposal["proposed_value"] - proposal["before"]) >= (quantum or 0) / 2
        ]
        session._record("log_analysis", table=table_ref,
                        rows=len(rows), candidates=len(candidates))
        return {
            "table": report["table"],
            "analysis_contract": report["analysis_contract"],
            "rows_received": report["rows_received"],
            "rows_used": report["rows_used"],
            "skipped": report["skipped"],
            "time_alignment": report["time_alignment"],
            "cells": cells,
            "candidates": candidates,
            "not_representable": len(report["proposals"]) - len(candidates),
            "accepted": 0,
            "warnings": list(report.get("warnings", [])),
            **({k: report[k] for k in ("afr_unit", "stoich_afr", "binning_mode") if k in report}),
            "review_only": True,
            "writes_file": False,
            "note": (
                "These are log-derived proposals, not edits. Name the cells you "
                "accept and send them to /api/tune/edits with this table id; the "
                "plan you then review is the ordinary one."
            ),
            "status": session.status(),
        }

    # -- step 4/5: finalize ----------------------------------------------
    def finalize(self, session: TuneSession, *, acknowledgement: str,
                 recommendation: dict, expected_plan_sha256: str,
                 accept_non_base_source: bool = True,
                 output_dir: str | None = None,
                 apply_checksum_repair: bool = False,
                 measured: bool = False,
                 reviewed_diff: bool = True,
                 source_identity: dict | None = None,
                 definition_fitment: dict | None = None) -> dict:
        """Build the tune file through the ordinary gate, then check its checksum.

        Two routes reach the checksum, and which one applies is a fact about the
        definition, not a preference:

        * the definition **declares** the calibration checksum, so the ordinary
          build gate demands a provider and the shipped implementation fills the
          provider slot - the supported path, unchanged; or
        * it declares nothing (every bundled XDF here does), yet the family stores
          a checksum in the image.  The provider slot stays empty, because
          selecting one for an undeclared checksum is exactly the "unscoped plugin
          write" the gate refuses.  The built file is then *verified*, and only an
          explicit ``apply_checksum_repair`` writes the repaired bytes as a
          separate recorded output.
        """
        if session.review is None or session.xdf is None:
            raise WorkflowError("review the edits before building")
        if expected_plan_sha256 != session.review["plan_sha256"]:
            raise WorkflowError(
                "the reviewed plan changed; re-review the edits before building"
            )
        families = _implemented_families(session.profile)
        declared = {str(name) for name in (session.xdf.checksums or ())}
        provider = _provider_for_declared(session.xdf)
        if session.image is None:
            raise WorkflowError("load a source image before building")
        kwargs: dict[str, Any] = {}
        if output_dir:
            kwargs["output_dir"] = output_dir
        built = build_tune(
            session.image, session.xdf, session.changes,
            recommendation=recommendation,
            acknowledgement=acknowledgement,
            source_is_base_map=False,
            accept_non_base_source=accept_non_base_source,
            address_base=session.address_base,
            checksum_provider=provider,
            expected_plan_sha256=expected_plan_sha256,
            **kwargs,
        )
        session.built = built
        session._record("finalize", path=built["path"],
                        output_sha256=built["manifest"]["output_sha256"])

        checksum = _verify_output(built["path"], families)
        # A hash-scoped provider certifies its own output on the pinned context
        # (`ChecksumProvider.apply` runs it twice and verifies in between), so the
        # in-image verifier table is the wrong authority for those families: it
        # does not carry the Honda Keihin algorithms at all.
        if checksum["status"] == "unavailable" and provider is not None:
            checksum = {
                "status": "verified",
                "route": "provider",
                "provider": provider.provider_id,
                "families": sorted(declared),
                "note": (
                    f"Verified by the shipped provider {provider.provider_id} on "
                    "the pinned definition and source SHA-256. A matching checksum "
                    "is not an ECU's acceptance, a signature, or a flash "
                    "authorization."
                ),
            }
        elif checksum["status"] == "verified" and provider is not None:
            checksum["route"] = "provider"
            checksum["provider"] = provider.provider_id
        repaired = None
        if checksum["status"] == "mismatch" and families:
            checksum["repair_available"] = True
            if apply_checksum_repair:
                repaired = _write_repaired(built, families)
                checksum = _verify_output(repaired["path"], families)
                checksum["repair_available"] = False
                checksum["repaired_output_sha256"] = repaired["sha256"]
                session._record("checksum_repair", path=repaired["path"],
                                sha256=repaired["sha256"])
        # The manifest proves the arithmetic; the checklist says what is still
        # unfinished. It is written next to the package, never inside it, so it
        # can be regenerated without touching the tune it describes.
        recommendation_record = (built["manifest"] or {}).get("recommendation") or {}
        # "Inspectable" is not "present": a title with no URL, no hash and no
        # authored rationale is a label, not something a reviewer can open.
        inspects = bool(
            recommendation_record.get("title")
            and (recommendation_record.get("url")
                 or recommendation_record.get("sha256")
                 or recommendation_record.get("mode") in {"operator", "dyno", "afr-log"})
        )
        checksum_ok = {
            "ok": checksum["status"] == "verified",
            "note": (
                "Verified on the repaired copy."
                if repaired and checksum["status"] == "verified" else
                "Verified on the built file."
                if checksum["status"] == "verified" else
                f"Checksum status is {checksum['status']}."
            ),
        }
        checklist = tune_review.build_checklist({
            "manifest": built["manifest"],
            "checksum": checksum,
            "repaired": repaired,
            "checksum_ok": checksum_ok,
            # The readiness view is the authority on the last two: it reads the
            # catalog's own write gate, so the checklist cannot claim a flash
            # path the rest of the application refuses.
            "programming_path": {
                "ok": False,
                "note": _write_gate_note(session.profile),
            },
            "recovery": {
                "ok": False,
                "note": "no recovery sequence, bench-confirmed admission or "
                        "power-loss test is recorded for this family",
            },
            "source_identity": source_identity,
            "definition_fitment": definition_fitment,
            "reviewed_diff": reviewed_diff,
            "evidence_traceable": inspects,
            # The operator saying "I measured this" is a statement about their
            # own work. It is recorded as theirs, never as evidence this build
            # produced, and the checklist item says which it is.
            "measured": (
                {"ok": True,
                 "note": "The operator states this change was measured on the machine; "
                         "no measurement file is attached to the build."}
                if measured else None
            ),
        })
        files = tune_review.write_checklist(
            Path(built["path"]).parent, checklist,
            prefix=Path(built["path"]).stem,
        )
        # The status carries the summary so the page can say "4 of 8 open"
        # without re-reading the file it just wrote.
        session.built = {**built, "checklist": checklist, "checklist_files": files}
        session._record("review_checklist", **files)
        return {
            "path": built["path"],
            "manifest": built["manifest"],
            "changes": built["changes"],
            "acknowledgement_required": TUNING_ACKNOWLEDGEMENT,
            "checksum_provider": provider.as_dict() if provider is not None else None,
            "checksum": checksum,
            "repaired": repaired,
            "checklist": checklist,
            "checklist_files": files,
            "status": session.status(),
        }


def _write_gate_note(profile: str) -> str:
    """The catalog's own reason the flash gate is closed, quoted."""
    try:
        stages = tune_readiness.profile_readiness(profile)["stages"]
    except (KeyError, ValueError):
        # An unknown profile is refused by `start` long before this; the
        # checklist still has to render, so say what is known rather than raise.
        stages = []
    flash = next((s for s in stages if s["stage"] == "flash"), None)
    if flash is None or flash.get("status") == "open":
        return "the catalog reports no closed write gate for this family"
    return flash.get("reason") or "the catalog's write gate is closed for this family"


def _raw_quantum(xdf: XdfFile | None, item_id: str) -> float | None:
    """The engineering step between adjacent raw values, if it is constant.

    Only meaningful for an affine equation, which is what the bundled fuel and
    ignition tables use; anything else returns ``None`` so a proposal is never
    filtered on a quantum that does not exist.
    """
    if xdf is None:
        return None
    from .maps import eval_math

    table = next((t for t in xdf.tables if t.item_id == item_id), None)
    if table is None:
        return None
    try:
        low, high = eval_math(table.math, 0), eval_math(table.math, 1)
    except XdfError:  # an exotic equation simply has no quantum
        return None
    except (TypeError, ValueError):
        return None
    step = abs(high - low)
    return step if step > 0 else None


def _provider_for_declared(xdf: XdfFile) -> ChecksumProvider | None:
    """The shipped provider for the checksum this definition declares, if any.

    A definition that declares nothing needs no provider, and the tuning gate
    refuses one anyway ("unscoped plugin write").  A definition that declares a
    checksum cannot be reviewed or built without it, so both steps ask this one
    question: this is the only place the workflow decides what a declaration
    resolves to.
    """
    declared = sorted({str(name) for name in (xdf.checksums or ())})
    if not declared:
        return None
    provider = tune_readiness.provider_for_checksum_names(declared)
    if provider is None:
        raise WorkflowError(
            "this definition declares a calibration checksum with no shipped "
            f"implementation ({', '.join(declared)}); no tune file can be "
            "produced from it here"
        )
    return provider


def _implemented_families(profile: str) -> list[str]:
    """Checksum algorithms this build implements that the profile's family uses."""
    from .ecu_image_checksums import REPAIRERS

    return [f for f in tune_readiness.checksum_families(profile) if f in REPAIRERS]


def _verify_output(path: str, families: list[str]) -> dict:
    """Verify the built file's in-image checksum, without changing it."""
    from .ecu_image_checksums import VERIFIERS, _records_list

    data = Path(path).read_bytes()
    results = []
    for family in families:
        records = _records_list(VERIFIERS[family](data))
        ok = bool(records) and all(rec.get("ok") for rec in records)
        results.append({"family": family, "ok": ok, "records": len(records)})
    if not families:
        return {
            "status": "unavailable",
            "families": [],
            "reason": (
                "no in-image checksum implementation is shipped for this family; "
                "if it has a checksum at all it travels in the programming frame, "
                "so there is nothing in this file to verify"
            ),
        }
    return {
        "status": "verified" if all(r["ok"] for r in results) else "mismatch",
        "families": results,
        "note": (
            "Verified against the local file only. A matching checksum is not an "
            "ECU's acceptance, a signature, or a flash authorization."
        ),
    }


def _write_repaired(built: dict, families: list[str]) -> dict:
    """Write the checksum-repaired bytes as a separate file, never in place."""
    from . import resources
    from .ecu_image_checksums import REPAIRERS, VERIFIERS, _records_list

    source = Path(built["path"])
    data = source.read_bytes()
    repaired = data
    for family in families:
        try:
            repaired = REPAIRERS[family](repaired)
        except ValueError as exc:
            raise WorkflowError(str(exc)) from exc
    records = [
        rec
        for family in families
        for rec in _records_list(VERIFIERS[family](repaired))
    ]
    if not records or not all(rec.get("ok") for rec in records):
        raise WorkflowError(
            "the checksum repair did not verify; no repaired file was written"
        )
    digest = _sha256(repaired)
    output = resources.unique_path(source.parent, f"{source.stem}-checksum-{digest[:8]}.bin")
    output.write_bytes(repaired)
    return {
        "path": str(output),
        "sha256": digest,
        "source_sha256": _sha256(data),
        "families": families,
        "note": (
            "The tune bytes are unchanged; only the checksum fields the family "
            "stores in the image were rewritten."
        ),
    }


def error_payload(exc: Exception) -> dict:
    """The one shape a step failure comes back in, so the UI has one branch."""
    if isinstance(exc, (WorkflowError, TuningError, XdfError)):
        return {"error": str(exc), "kind": "step"}
    return {"error": str(exc), "kind": "unexpected"}
