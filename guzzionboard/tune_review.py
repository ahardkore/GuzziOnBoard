"""The review checklist that ships inside a tune package.

A tune file is a claim: *these bytes, from this source, with these edits, are
what I meant*. The manifest proves the arithmetic - hashes of the source, the
definition, the plan and the output. It does not say what a person still has to
do before the file may be used, and the two are easy to confuse: a build that
verifies its own checksum reads like a finished job.

This module writes the second half. Given what the build actually produced, it
emits a checklist whose items are **facts about that build**, not a generic
safety list:

* an item is only ticked when the build itself proves it (the output hash
  matches, the checksum verified, the source is a base map);
* an item that cannot be settled offline is never ticked, and says why - the
  flash gate is closed for every family, so "a verified programming path exists"
  is always open;
* a checksum that did not verify becomes an explicitly open item carrying the
  repair file's path, rather than being buried in a warning string.

The rules are data (:data:`ITEMS`), so the JSON, the Markdown and the tests all
read the same list. Nothing here decides that a tune is good; it decides what is
*unfinished*, which is the question the manifest cannot answer.
"""
from __future__ import annotations

import json
from typing import Any

from .storage import atomic_write

SCHEMA = "guzzionboard.tune-review/v1"

#: What each item asks, and how the build can settle it.
#:
#: ``settled_by`` is a key in the context the builder passes in; when the value
#: is ``None`` the question is not answerable from what this build knows and the
#: item stays open with that explanation.
ITEMS: tuple[dict[str, Any], ...] = (
    {
        "id": "source-identity",
        "ask": "Does the source image belong to the motorcycle this tune is for?",
        "why": (
            "The build proves which bytes were edited. It cannot prove those bytes "
            "came from this ECU: fitment is an identity claim about the dump."
        ),
        "settled_by": "source_identity",
    },
    {
        "id": "definition-fitment",
        "ask": "Does the calibration definition describe this exact firmware?",
        "why": (
            "A definition matches on family and size, not on the software version "
            "inside the image. A same-size image with different code gives plausible, "
            "wrong table names."
        ),
        "settled_by": "definition_fitment",
    },
    {
        "id": "reviewed-diff",
        "ask": "Has every changed cell been read against its original value?",
        "why": (
            "The plan lists each cell with before and after. Whether the change is "
            "the one intended is a reading, not a hash."
        ),
        "settled_by": "reviewed_diff",
    },
    {
        "id": "evidence",
        "ask": "Is the recommendation evidence attached to this build inspectable?",
        "why": (
            "Every build carries evidence, but traceable is not endorsed: the "
            "operator has to have actually opened it."
        ),
        "settled_by": "evidence_traceable",
    },
    {
        "id": "checksum",
        "ask": "Does the calibration checksum match the edited bytes?",
        "why": "A checksum verifies arithmetic, not fitment or safety.",
        "settled_by": "checksum_ok",
    },
    {
        "id": "measurement",
        "ask": "Was the change measured on this motorcycle (wideband, dyno, log)?",
        "why": (
            "No supplied map or algorithm is a safe tune. A correction that was not "
            "measured is a hypothesis."
        ),
        "settled_by": "measured",
    },
    {
        "id": "programming-path",
        "ask": "Is there a verified programming path that will accept this file?",
        "why": (
            "The catalog's write gate is closed for every family in this build, so no "
            "verified write, readback or recovery path exists for this file."
        ),
        "settled_by": "programming_path",
    },
    {
        "id": "recovery",
        "ask": "Is recovery after an interrupted write established for this ECU?",
        "why": (
            "No documented recovery sequence, no bench-confirmed admission and no "
            "power-loss test exist here for any family."
        ),
        "settled_by": "recovery",
    },
)


def _status_from(value: Any) -> tuple[str, str]:
    """Turn one settle-answer into ``(status, note)``."""
    if value is None:
        return "open", "not established by this build, and not claimed"
    if isinstance(value, dict):
        ok = bool(value.get("ok"))
        return ("verified" if ok else "open"), str(value.get("note") or "")
    if value is True:
        return "verified", ""
    return "open", ""


def build_checklist(context: dict[str, Any]) -> dict:
    """The checklist for one built tune, from what that build knows.

    ``context`` is assembled by :mod:`guzzionboard.tune_workflow` and carries
    the manifest, the checksum verdict, the repaired copy (if any) and the
    operator's own statements. Anything missing stays open - the default has to
    be "unfinished", because a checklist that ticks itself is worse than none.
    """
    items = []
    for definition in ITEMS:
        key = definition["settled_by"]
        raw = context.get(key) if key else None
        status, note = _status_from(raw)
        item = {
            "id": definition["id"],
            "ask": definition["ask"],
            "why": definition["why"],
            "status": status,
            "note": note,
        }
        if definition["id"] == "checksum":
            item.update(_checksum_detail(context))
        items.append(item)

    open_items = [item for item in items if item["status"] != "verified"]
    return {
        "schema": SCHEMA,
        "items": items,
        "summary": {
            "total": len(items),
            "verified": len(items) - len(open_items),
            "open": len(open_items),
            "open_ids": [item["id"] for item in open_items],
        },
        "package": _package_block(context),
        "statement": (
            "This checklist records what the build proves and what it does not. "
            "Nothing in it authorizes programming an ECU."
        ),
    }


def _package_block(context: dict[str, Any]) -> dict:
    """The artifact identity, so a checklist can never float free of a file."""
    manifest = context.get("manifest") or {}
    return {
        "path": manifest.get("output_path") or context.get("output_path") or "",
        "output_sha256": manifest.get("output_sha256") or "",
        "plan_sha256": manifest.get("plan_sha256") or "",
        "source_sha256": (manifest.get("source") or {}).get("sha256", ""),
        "xdf_sha256": (manifest.get("xdf") or {}).get("sha256", ""),
        "repaired_path": (context.get("repaired") or {}).get("path", ""),
        "writes_ecu": False,
        "flash_ready": False,
    }


def _checksum_detail(context: dict[str, Any]) -> dict:
    """Name the repair file when a repair happened; a path is the useful fact."""
    checksum = context.get("checksum") or {}
    detail: dict[str, Any] = {
        "checksum_status": checksum.get("status", "unknown"),
        "checksum_families": [
            {"family": family.get("family"), "ok": bool(family.get("ok"))}
            for family in checksum.get("families", [])
            if isinstance(family, dict)
        ],
    }
    # A hash-scoped provider certifies by name, not by in-image family: there is
    # no per-family record to list, so the checklist names the provider instead
    # of showing an empty family list beside a "verified" status.
    if checksum.get("provider"):
        detail["checksum_provider"] = checksum["provider"]
    if checksum.get("route"):
        detail["checksum_route"] = checksum["route"]
    repaired = context.get("repaired") or {}
    if repaired.get("path"):
        detail["repaired_path"] = repaired["path"]
        detail["repaired_note"] = (
            "The repair rewrote only the checksum fields into a separate file; "
            "the tune bytes are unchanged."
        )
    elif checksum.get("status") == "mismatch":
        detail["repaired_note"] = (
            "The stored checksum does not match the edited bytes and no repair was "
            "requested. This file is not ready to use."
        )
    elif checksum.get("status") == "unavailable":
        detail["repaired_note"] = (
            "This family stores no checksum this build can verify, so the value was "
            "neither checked nor repaired."
        )
    return detail


def render_markdown(checklist: dict) -> str:
    """The same content as a file a person can tick on paper."""
    package = checklist.get("package") or {}
    summary = checklist.get("summary") or {}
    lines = [
        "# Tune review checklist",
        "",
        checklist.get("statement", ""),
        "",
        f"- **Package:** `{package.get('path') or '(unknown)'}`",
        f"- **Output SHA-256:** `{package.get('output_sha256') or '(unknown)'}`",
        f"- **Plan SHA-256:** `{package.get('plan_sha256') or '(unknown)'}`",
        f"- **Source SHA-256:** `{package.get('source_sha256') or '(unknown)'}`",
    ]
    if package.get("repaired_path"):
        lines.append(f"- **Checksum-repaired copy:** `{package['repaired_path']}`")
    lines += [
        f"- **Verified:** {summary.get('verified', 0)} of {summary.get('total', 0)}",
        "",
        "| | Item | Status | Note |",
        "| --- | --- | --- | --- |",
    ]
    for item in checklist.get("items", []):
        mark = "x" if item["status"] == "verified" else " "
        note = (item.get("note") or "").replace("|", "/")
        lines.append(f"| [{mark}] | {item['ask']} | {item['status']} | {note} |")
    lines += [
        "",
        "## Why the open items are open",
        "",
    ]
    for item in checklist.get("items", []):
        if item["status"] == "verified":
            continue
        lines.append(f"- **{item['ask']}** — {item['why']}")
    lines.append("")
    return "\n".join(lines)


def write_checklist(directory, checklist: dict, *, prefix: str = "") -> dict:
    """Write the checklist beside the tune as ``.json`` and ``.md``.

    Both files are new artifacts next to the package, never edits of it, so a
    checklist can be re-generated without touching the tune it describes.
    """
    from pathlib import Path

    folder = Path(directory)
    stem = f"{prefix or 'tune'}-review-checklist"
    json_path = folder / f"{stem}.json"
    md_path = folder / f"{stem}.md"
    atomic_write(json_path, (json.dumps(checklist, indent=2) + "\n").encode("utf-8"))
    atomic_write(md_path, render_markdown(checklist).encode("utf-8"))
    return {"json": str(json_path), "markdown": str(md_path)}
