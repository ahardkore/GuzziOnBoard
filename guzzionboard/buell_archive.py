"""Local JSON archive for imported Buell DDFI reads: an offline round-trip.

A Buell read arrives as a binary ``.epr`` or an EcmSpy ``Reihe:`` text dump, and
:mod:`guzzionboard.buell_epr` turns either into one flat image. This module keeps
such an import as a *local* JSON archive and restores it later, verifying the
image and its declared page geometry on the way back in.

Closes the research gap recorded in ``docs/TUNING_BUELL_ARCHIVE_READBACK.md``:
the reference implementation had no archive publication or restoration path in
the application. It is deliberately small and local:

* bounded input size, strict key sets, duplicate-key and non-finite rejection;
* the image's SHA-256 and page geometry are checked against the bundled source
  layout, so a tampered or mislabelled archive is refused;
* an archive is historical bytes plus their declaration. It is **not** a fresh
  acquisition, does not authenticate the ECM's identity, and cannot authorize
  programming: every summary says so.

Nothing here opens a serial port, contacts an ECU or writes an image.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

from . import buell_ddfi, buell_epr, resources

PROFILE = "buell_eeprom_archive"
KIND = "guzzionboard-buell-eeprom-archive"
SCHEMA_VERSION = 1
#: A restored archive is a JSON document; the largest Buell image is < 4 KiB,
#: and hex doubles it. The ceiling is about the document, not the ECU.
MAX_ARCHIVE_BYTES = 64 * 1024
MAX_NOTE = 200

_DECLARED = ("schema_version", "kind", "note", "archived_at_utc", "read", "claims")
_READ = ("ecm_id", "kind", "header", "date", "identification", "pages",
         "size", "sha256", "data_hex")
_CLAIMS = ("fresh_acquisition", "identity_authenticated", "programming_authorized",
           "archive_consistency_only")
_NOTE_CONTROL = {chr(code) for code in range(32)} - {"\t"}
_ECM_ID = re.compile(r"^[A-Z0-9]{5}$")


class ArchiveError(ValueError):
    """An archive could not be written or did not survive its own check."""


@dataclass(frozen=True)
class ArchivedRead:
    """One restored archive: historical bytes and the declaration beside them."""

    read: buell_epr.ImportedRead
    archive_sha256: str
    archived_at: str = ""
    note: str = ""

    def summary(self) -> dict:
        return {
            "profile": PROFILE,
            "status": "offline-archive-consistency-only",
            "ecm_id": self.read.ecm_id,
            "kind": self.read.kind,
            "identification": self.read.identification,
            "header": self.read.header,
            "date": self.read.date,
            "pages": [{"page": page, "size": size} for page, size in self.read.pages],
            "page_zero_present": self.read.page_zero_present,
            "size": len(self.read.data),
            "sha256": self.read.sha256,
            "archive_sha256": self.archive_sha256,
            "archived_at_utc": self.archived_at,
            "note": self.note,
            "fresh_acquisition": False,
            "identity_authenticated": False,
            "repeat_acquisitions_verified": False,
            "programming_authorized": False,
            "warnings": [
                "An archive is historical third-party data, not a fresh read: "
                "reopening it proves the bytes did not change, not that they "
                "came from this ECM.",
                "Identity, fitment, checksum and calibration integrity remain "
                "unverified; nothing here authorizes a write.",
            ],
        }


def _layout_pages(ecm_id: str, length: int) -> tuple[tuple[int, int], ...]:
    """Page geometry the bundled source layout permits for exactly this length."""
    layout = buell_ddfi.IMAGE_LAYOUTS.get(ecm_id)
    if not layout:
        raise ArchiveError(f"No bundled source layout for ECM id {ecm_id!r}.")
    normal = tuple((page, size) for page, size in layout if page)
    full = tuple((page, size) for page, size in layout)
    for candidate in (normal, full):
        total = sum(size for _, size in candidate)
        if total == length:
            # Normal pages ascending, page zero last: the XPR order this
            # project reads and writes (see buell_epr._assemble).
            return tuple(sorted(candidate, key=lambda row: (row[0] == 0, row[0])))
    lengths = sorted({sum(size for _, size in normal), sum(size for _, size in full)})
    raise ArchiveError(
        f"{length} bytes does not match any declared page geometry for {ecm_id} "
        f"(expected {' or '.join(str(value) for value in lengths)})."
    )


def _check_note(note: str) -> str:
    if not isinstance(note, str) or len(note) > MAX_NOTE:
        raise ArchiveError(f"A note must be text of at most {MAX_NOTE} characters.")
    if any(char in _NOTE_CONTROL for char in note):
        raise ArchiveError("A note must not contain control characters.")
    return note


def encode(read: buell_epr.ImportedRead, *, note: str = "") -> bytes:
    """Serialise one imported read into the bounded local archive document."""
    if not isinstance(read, buell_epr.ImportedRead):
        raise ArchiveError("Only a parsed Buell import can be archived.")
    if read.ecm_id not in buell_ddfi.IMAGE_LAYOUTS:
        raise ArchiveError(f"No bundled source layout for ECM id {read.ecm_id!r}.")
    pages = _layout_pages(read.ecm_id, len(read.data))
    if read.pages and set(read.pages) != set(pages):
        raise ArchiveError("The import's page list does not match the source layout.")
    document = {
        "schema_version": SCHEMA_VERSION,
        "kind": KIND,
        "note": _check_note(note),
        "archived_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "read": {
            "ecm_id": read.ecm_id,
            "kind": read.kind,
            "header": read.header,
            "date": read.date,
            "identification": read.identification,
            "pages": [{"page": page, "size": size} for page, size in pages],
            "size": len(read.data),
            "sha256": read.sha256,
            "data_hex": read.data.hex(),
        },
        "claims": {
            "fresh_acquisition": False,
            "identity_authenticated": False,
            "programming_authorized": False,
            "archive_consistency_only": True,
        },
    }
    data = (json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ArchiveError("The archive exceeds the local document size limit.")
    return data


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ArchiveError(f"Duplicate archive key: {key}")
        result[key] = value
    return result


def _nonfinite(value):
    raise ArchiveError("An archive must not contain non-finite numbers.")


def _fields(value, expected, what):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ArchiveError(f"An archive {what} has an unexpected shape.")
    return value


def decode(data: bytes) -> ArchivedRead:
    """Restore one archive, verifying the image and its declared geometry."""
    if not isinstance(data, bytes):
        raise ArchiveError("Archive input must be complete bytes.")
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ArchiveError("The archive exceeds the local document size limit.")
    try:
        document = json.loads(data.decode("utf-8"), object_pairs_hook=_strict_object,
                              parse_constant=_nonfinite)
    except ArchiveError:
        raise
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ArchiveError("The archive is not valid UTF-8 JSON.") from exc
    _fields(document, _DECLARED, "document")
    if document["schema_version"] != SCHEMA_VERSION or isinstance(document["schema_version"], bool):
        raise ArchiveError(f"Unsupported archive schema: {document['schema_version']!r}")
    if document["kind"] != KIND:
        raise ArchiveError(f"Not a {KIND} document.")
    note = _check_note(document["note"])
    archived_at = document["archived_at_utc"]
    if not isinstance(archived_at, str) or len(archived_at) > 40:
        raise ArchiveError("The archive timestamp is not bounded text.")
    read = _fields(document["read"], _READ, "read")
    _fields(document["claims"], _CLAIMS, "claims")
    if document["claims"] != {"fresh_acquisition": False, "identity_authenticated": False,
                              "programming_authorized": False,
                              "archive_consistency_only": True}:
        raise ArchiveError("An archive may not claim a fresh acquisition, authenticated "
                           "identity or programming authority.")
    ecm_id, kind = read["ecm_id"], read["kind"]
    if not isinstance(ecm_id, str) or not _ECM_ID.match(ecm_id):
        raise ArchiveError("The archive's ECM id is not a five-character Buell id.")
    if kind not in ("epr-binary", "hex-dump"):
        raise ArchiveError(f"Unknown read kind {kind!r}.")
    if read["identification"] not in ("explicit", "header", "filename", "size-only"):
        raise ArchiveError(f"Unknown identification {read['identification']!r}.")
    for name, limit in (("header", 200), ("date", 40)):
        if not isinstance(read[name], str) or len(read[name]) > limit:
            raise ArchiveError(f"The archive's {name} is not bounded text.")
    if not isinstance(read["data_hex"], str) or not isinstance(read["size"], int):
        raise ArchiveError("The archive image fields have the wrong type.")
    if read["size"] <= 0 or read["size"] > buell_epr.MAX_READ_BYTES:
        raise ArchiveError("The archive image size is outside the import limit.")
    if len(read["data_hex"]) != read["size"] * 2:
        raise ArchiveError("The archive image text does not match its declared size.")
    try:
        image = bytes.fromhex(read["data_hex"])
    except ValueError as exc:
        raise ArchiveError("The archive image is not hexadecimal.") from exc
    digest = hashlib.sha256(image).hexdigest()
    if not isinstance(read["sha256"], str) or not secrets.compare_digest(digest, read["sha256"]):
        raise ArchiveError("The archived image does not match its recorded SHA-256.")
    pages = _layout_pages(ecm_id, len(image))
    declared = [(row["page"], row["size"]) for row in _fields_each(read["pages"], "page set")]
    if tuple(declared) != pages:
        raise ArchiveError("The archive's page list does not match the source layout.")
    imported = buell_epr.ImportedRead(
        data=image, ecm_id=ecm_id, kind=kind,
        header=read["header"], date=read["date"],
        identification=read["identification"], pages=pages,
    )
    return ArchivedRead(read=imported, archive_sha256=hashlib.sha256(data).hexdigest(),
                        archived_at=archived_at, note=note)


def _fields_each(rows, what):
    if not isinstance(rows, list) or not rows:
        raise ArchiveError(f"The archive {what} is empty or not a list.")
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"page", "size"}:
            raise ArchiveError(f"The archive {what} has an unexpected shape.")
        if type(row["page"]) is not int or type(row["size"]) is not int:
            raise ArchiveError(f"The archive {what} must hold integer page sizes.")
        if row["page"] < 0 or row["size"] <= 0:
            raise ArchiveError(f"The archive {what} holds an impossible page.")
    return rows


def publish(read: buell_epr.ImportedRead, *, folder: str | Path | None = None,
            note: str = "") -> str:
    """Write the archive to a new local file and return its path.

    The file is created exclusively with mode 0600 in a caller-owned directory
    and fsynced before the name appears, so a failed write leaves no partial
    archive behind.
    """
    data = encode(read, note=note)
    target = Path(folder) if folder is not None else resources.data_root() / "buell-archives"
    target = target.expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    name = f"{read.ecm_id}-archive-{int(time.time())}-{secrets.token_hex(8)}.json"
    path = target / name
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return str(path)


def restore(path: str | Path) -> ArchivedRead:
    """Read one archive from disk with the size ceiling applied before parsing."""
    if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
        raise ArchiveError("An archive path is required.")
    source = Path(path).expanduser()
    with source.open("rb") as handle:
        data = handle.read(MAX_ARCHIVE_BYTES + 1)
    return decode(data)


def describe(archived: ArchivedRead, *, saved_path: str | None = None) -> dict:
    report = archived.summary()
    if saved_path is not None:
        report["saved_path"] = saved_path
    return report


def main(argv: list[str] | None = None) -> int:
    """``python -m guzzionboard.buell_archive publish|restore``."""
    import argparse

    parser = argparse.ArgumentParser(description="Local Buell EEPROM read archives.")
    parser.add_argument("action", choices=("publish", "restore"))
    parser.add_argument("path", help="read file to archive, or archive to restore")
    parser.add_argument("--ecm-id", help="explicit ECM id for a binary .epr")
    parser.add_argument("--folder", help="archive directory (publish)")
    parser.add_argument("--note", default="", help="bounded operator note (publish)")
    args = parser.parse_args(argv)
    try:
        if args.action == "publish":
            read = buell_epr.load_read(args.path, args.ecm_id)
            saved = publish(read, folder=args.folder, note=args.note)
            print(json.dumps(describe(restore(saved), saved_path=saved), indent=2))
            return 0
        print(json.dumps(describe(restore(args.path)), indent=2))
        return 0
    except (ArchiveError, buell_epr.BuellImportError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
