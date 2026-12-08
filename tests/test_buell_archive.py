"""The local Buell read archive round-trips and refuses everything else."""
from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from guzzionboard import buell_archive, buell_ddfi, buell_epr
from guzzionboard.server import Api
from guzzionboard.workstation import Workstation

ECM = "BUEIB"
LAYOUT = tuple(buell_ddfi.IMAGE_LAYOUTS[ECM])


def ordered_pages() -> tuple[tuple[int, int], ...]:
    return tuple(sorted(LAYOUT, key=lambda row: (row[0] == 0, row[0])))


def imported_read(fill: int = 0x11) -> buell_epr.ImportedRead:
    data = bytes([fill]) * sum(size for _, size in LAYOUT)
    return buell_epr.ImportedRead(data=data, ecm_id=ECM, kind="epr-binary",
                                  identification="explicit", pages=ordered_pages())


def document(**changes) -> dict:
    body = json.loads(buell_archive.encode(imported_read(), note="unit"))
    body.update(changes)
    return body


def as_bytes(body: dict) -> bytes:
    return (json.dumps(body) + "\n").encode("utf-8")


def test_round_trip_restores_the_exact_image_and_geometry():
    read = imported_read()
    restored = buell_archive.decode(buell_archive.encode(read, note="round trip"))
    assert restored.read.data == read.data
    assert restored.read.ecm_id == ECM
    assert restored.read.pages == ordered_pages()
    assert restored.note == "round trip"
    summary = restored.summary()
    assert summary["status"] == "offline-archive-consistency-only"
    assert summary["sha256"] == read.sha256


def test_an_archive_never_claims_an_acquisition_or_a_write(tmp_path):
    path = buell_archive.publish(imported_read(), folder=tmp_path, note="local")
    assert path.endswith(".json")
    assert stat.S_IMODE(Path(path).stat().st_mode) == 0o600
    summary = buell_archive.restore(path).summary()
    assert summary["fresh_acquisition"] is False
    assert summary["identity_authenticated"] is False
    assert summary["programming_authorized"] is False
    assert summary["repeat_acquisitions_verified"] is False
    assert "not a fresh read" in summary["warnings"][0]


@pytest.mark.parametrize("payload", [
    b"", b"{", b"[]", b'{"schema_version": 1}', b"null",
    b'{"schema_version": 1, "schema_version": 1}',
    b'{"schema_version": NaN}',
])
def test_malformed_archives_are_refused(payload):
    with pytest.raises(buell_archive.ArchiveError):
        buell_archive.decode(payload)


def test_foreign_kind_schema_and_extra_keys_are_refused():
    for changed in ({"kind": "something-else"}, {"schema_version": 2},
                    {"extra": True}, {"note": None},
                    {"archived_at_utc": 5}):
        with pytest.raises(buell_archive.ArchiveError):
            buell_archive.decode(as_bytes(document(**changed)))
    for changed in ({"eco": True}, {"fresh_acquisition": True},
                    {"identity_authenticated": True}, {"programming_authorized": True}):
        body = document()
        body["claims"] = {**body["claims"], **changed}
        with pytest.raises(buell_archive.ArchiveError):
            buell_archive.decode(as_bytes(body))


def test_tampered_image_is_refused_by_its_own_digest():
    body = document()
    image = bytearray(bytes.fromhex(body["read"]["data_hex"]))
    image[7] ^= 0xFF
    body["read"]["data_hex"] = bytes(image).hex()
    with pytest.raises(buell_archive.ArchiveError, match="SHA-256"):
        buell_archive.decode(as_bytes(body))


def test_geometry_must_match_the_bundled_layout():
    body = document()
    body["read"]["pages"] = [{"page": 1, "size": 4}]
    with pytest.raises(buell_archive.ArchiveError, match="page list"):
        buell_archive.decode(as_bytes(body))
    body = document()
    body["read"]["size"] = 1
    with pytest.raises(buell_archive.ArchiveError):
        buell_archive.decode(as_bytes(body))
    body = document()
    body["read"]["ecm_id"] = "ZZZZZ"
    with pytest.raises(buell_archive.ArchiveError, match="page list|layout"):
        buell_archive.decode(as_bytes(body))


def test_truncated_and_oversized_documents_are_refused(tmp_path):
    with pytest.raises(buell_archive.ArchiveError):
        buell_archive.decode(b"x" * (buell_archive.MAX_ARCHIVE_BYTES + 1))
    path = tmp_path / "big.json"
    path.write_bytes(b"x" * (buell_archive.MAX_ARCHIVE_BYTES + 1))
    with pytest.raises(buell_archive.ArchiveError):
        buell_archive.restore(path)
    with pytest.raises(buell_archive.ArchiveError):
        buell_archive.encode(b"not an import")


def test_notes_are_bounded_text():
    with pytest.raises(buell_archive.ArchiveError):
        buell_archive.encode(imported_read(), note="x" * (buell_archive.MAX_NOTE + 1))
    with pytest.raises(buell_archive.ArchiveError):
        buell_archive.encode(imported_read(), note="bell\x07")


def test_api_archive_actions_are_offline_round_trip(tmp_path):
    api = Api(Workstation(record=False))
    source = tmp_path / f"{ECM}-epr.bin"
    source.write_bytes(imported_read().data)
    status, report = api.post_tools_buell_ddfi({"action": "archive-publish",
                                                "path": str(source), "ecm_id": ECM})
    assert status == 200, report
    assert report["profile"] == "buell_eeprom_archive"
    assert report["programming_authorized"] is False
    saved = report["saved_path"]
    status, restored = api.post_tools_buell_ddfi({"action": "archive-restore", "path": saved})
    assert status == 200, restored
    assert restored["sha256"] == report["sha256"]
    assert api.post_tools_buell_ddfi({"action": "archive-restore", "path": str(tmp_path)})[0] == 400
    assert api.post_tools_buell_ddfi({"action": "archive-restore"})[0] == 400


def test_cli_publishes_and_restores(tmp_path, capsys):
    source = tmp_path / f"{ECM}-epr.bin"
    source.write_bytes(imported_read().data)
    assert buell_archive.main(["publish", str(source), "--ecm-id", ECM,
                               "--folder", str(tmp_path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["sha256"] == imported_read().sha256
    assert buell_archive.main(["restore", report["saved_path"]]) == 0
    restored = json.loads(capsys.readouterr().out)
    assert restored["sha256"] == report["sha256"]
    assert buell_archive.main(["restore", str(tmp_path / "missing.json")]) == 1
