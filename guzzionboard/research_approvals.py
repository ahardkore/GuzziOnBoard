"""Synthetic-scope research approvals: what is approved, and what never is.

``catalog/synthetic_approvals.json`` records, per family, an explicit approval
that covers **only** offline paths — file import, definition decoding, checksum
preview, archive round-trip and simulator runs — on synthetic and pinned-offline
evidence. It exists because "approved" needed a place to live that is not the
physical-validation registry: a record there must name a real ECU or dyno run
(``physical_validation.validate_manifest``), and no synthetic result may pretend
to be one.

The loader is deliberately strict. A document that names another kind, that
offers something other than ``refused`` for write authorization, that lacks a
disclaimer, that lists a profile the catalog does not have, or that names a
module this package does not ship, is refused rather than shown as an approval.
Nothing here can enable an ECU write: the catalog's own ``write_supported``
flags and the physical-validation registry own that decision.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

APPROVALS_PATH = Path(__file__).resolve().parent / "catalog" / "synthetic_approvals.json"
SCHEMA = "guzzionboard.synthetic-approvals/v1"
KIND = "synthetic-offline"
STATE = "approved-synthetic-only"
WRITE_AUTHORIZATION = "refused"
_TOP_LEVEL = ("schema", "kind", "approved_at", "scope", "disclaimer",
              "write_authorization", "families")
_FAMILY = ("family", "label", "profiles", "modules", "offline_evidence",
           "treated_with", "not_tested")
_MIN_DISCLAIMER = 80


class ApprovalError(ValueError):
    """The approvals document, or a query against it, is not admissible."""


def _catalog_profile_ids() -> set[str]:
    from .catalog import ECU_DIR

    return {path.stem for path in ECU_DIR.glob("*.json")}


def _shipped_modules() -> set[str]:
    package = Path(__file__).resolve().parent
    return {path.stem for path in package.glob("*.py")} | {"catalog"}


def _text(value, name, limit=2000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ApprovalError(f"{name} must be non-empty text of at most {limit} characters.")
    return value


def _strings(value, name):
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip()
                                          for item in value):
        raise ApprovalError(f"{name} must be a list of non-empty strings.")
    return value


def validate(document: dict, *, path: Path = APPROVALS_PATH) -> dict:
    """Every check an approval has to survive before anyone may read it."""
    if not isinstance(document, dict):
        raise ApprovalError("The approvals document must be an object.")
    missing = [key for key in _TOP_LEVEL if key not in document]
    if missing:
        raise ApprovalError(f"Missing approval keys: {', '.join(missing)}")
    unexpected = sorted(set(document) - set(_TOP_LEVEL))
    if unexpected:
        raise ApprovalError(f"Unexpected approval keys: {', '.join(unexpected)}")
    if document["schema"] != SCHEMA:
        raise ApprovalError(f"schema must be {SCHEMA!r}")
    if document["kind"] != KIND:
        raise ApprovalError(f"kind must be {KIND!r}; a synthetic approval cannot name "
                            "any other scope.")
    if document["write_authorization"] != WRITE_AUTHORIZATION:
        raise ApprovalError("write_authorization must be 'refused': synthetic evidence "
                            "cannot authorize an ECU write.")
    disclaimer = _text(document["disclaimer"], "disclaimer")
    if len(disclaimer) < _MIN_DISCLAIMER or "synthe" not in disclaimer.lower():
        raise ApprovalError("The disclaimer must say, in full, that this is synthetic-only.")
    _text(document["scope"], "scope")
    approved_at = _text(document["approved_at"], "approved_at", limit=40)
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", approved_at):
        raise ApprovalError("approved_at must be an ISO date, YYYY-MM-DD.")

    catalog_ids, modules = _catalog_profile_ids(), _shipped_modules()
    families = document["families"]
    if not isinstance(families, list) or not families:
        raise ApprovalError("families must be a non-empty list.")
    seen = set()
    for row in families:
        if not isinstance(row, dict) or set(row) != set(_FAMILY):
            raise ApprovalError("A family entry has an unexpected shape.")
        name = _text(row["family"], "family name", limit=60)
        if name in seen:
            raise ApprovalError(f"Duplicate family {name!r}.")
        seen.add(name)
        _text(row["label"], f"{name}.label", limit=120)
        _strings(row["modules"], f"{name}.modules")
        unknown_modules = sorted(set(row["modules"]) - modules)
        if unknown_modules:
            raise ApprovalError(f"{name} names modules this package does not ship: "
                                f"{', '.join(unknown_modules)}")
        profiles = _strings(row["profiles"], f"{name}.profiles") if row["profiles"] else []
        unknown = sorted(set(profiles) - catalog_ids)
        if unknown:
            raise ApprovalError(f"{name} names catalog profiles that do not exist: "
                                f"{', '.join(unknown)}")
        for key in ("treated_with", "not_tested"):
            if not _strings(row[key], f"{name}.{key}"):
                raise ApprovalError(f"{name}.{key} must not be empty: an approval has to "
                                    "say what was not tested.")
        evidence = row["offline_evidence"]
        if not isinstance(evidence, dict) or "gate" not in evidence or "result" not in evidence:
            raise ApprovalError(f"{name}.offline_evidence must name the gate and its result.")
        _text(evidence["gate"], f"{name}.offline_evidence.gate", limit=300)
        _text(evidence["result"], f"{name}.offline_evidence.result", limit=300)
    return document


def load(path: Path = APPROVALS_PATH) -> dict:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ApprovalError(f"Cannot read the approvals document: {exc}") from exc
    return validate(document, path=Path(path))


def families(document: dict | None = None) -> list[dict]:
    return list((document or load())["families"])


def approval_for(profile_or_family: str, document: dict | None = None) -> dict | None:
    """The family approval covering this catalog profile id or family name."""
    wanted = (profile_or_family or "").strip().lower()
    for row in families(document):
        names = {row["family"].lower()} | {p.lower() for p in row["profiles"]} \
            | {m.lower() for m in row["modules"]}
        if wanted in names:
            return describe(row, document)
    return None


def describe(row: dict, document: dict | None = None) -> dict:
    """The operator-facing approval: state, disclaimer, and what it never covers."""
    document = document or load()
    return {
        "family": row["family"],
        "label": row["label"],
        "state": STATE,
        "kind": KIND,
        "approved_at": document["approved_at"],
        "scope": document["scope"],
        "disclaimer": document["disclaimer"],
        "write_authorization": WRITE_AUTHORIZATION,
        "profiles": list(row["profiles"]),
        "modules": list(row["modules"]),
        "offline_evidence": dict(row["offline_evidence"]),
        "treated_with": list(row["treated_with"]),
        "not_tested": list(row["not_tested"]),
    }


def summary(document: dict | None = None) -> dict:
    document = document or load()
    return {
        "schema": SCHEMA,
        "state": STATE,
        "approved_at": document["approved_at"],
        "disclaimer": document["disclaimer"],
        "write_authorization": WRITE_AUTHORIZATION,
        "families": [{"family": row["family"], "label": row["label"],
                      "profiles": len(row["profiles"]),
                      "write_authorization": WRITE_AUTHORIZATION}
                     for row in document["families"]],
    }


def main(argv: list[str] | None = None) -> int:
    """``python -m guzzionboard.research_approvals [--family NAME]``."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--family", help="catalog profile id or family name")
    args = parser.parse_args(argv)
    if not args.family:
        print(json.dumps(summary(), indent=2))
        return 0
    report = approval_for(args.family)
    if report is None:
        print(json.dumps({"error": f"No synthetic approval for {args.family!r}"}, indent=2))
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
