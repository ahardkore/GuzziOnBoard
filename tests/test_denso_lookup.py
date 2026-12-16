"""Denso map-lookup reading: what a dump's own descriptor table actually says.

The Denso SuperH/M32R descriptor shape is a published reverse-engineering result,
corroborated against the public ``tientuk3/DensoToXDF`` generator, and it is the
one place a Denso calibration states its own table boundaries.  These tests pin
both halves of that claim: that the reader reproduces the published finding on a
real dump, and that it refuses - rather than guesses - everywhere the published
tool happily kept going.

The dump these tests use is Suzuki-addressed (``32920-41G00``).  That is the
point: the descriptor layout is Denso's, not Kawasaki's, so the reader is proven
on a file outside Kawasaki's catalog entirely rather than on anything this
project could have shaped to fit.  The Kawasaki mapping of Denso part numbers is
recorded in ``docs/KAWASAKI_ECU_FAMILIES.md`` and is a separate, weaker claim.
"""
from __future__ import annotations

import hashlib
import json
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import definition_authoring, denso_lookup, maps
from guzzionboard.firmware import FirmwareImage

#: A real 256 KiB Denso calibration with a map lookup table at 0x2C000.
#: Fetched at test time and never vendored or committed: it is a third-party ECU
#: image, not this project's to redistribute.  The contents API is used because
#: it returns the bytes base64-encoded at a pinned commit, so the fixture is the
#: same file every run and the digest below proves it.
DENSO_REFERENCE_REPO = "tientuk3/DensoToXDF"
DENSO_REFERENCE_PATH = "test/32920-41G00.bin"
DENSO_REFERENCE_COMMIT = "15fdf85a8c1042c928a9e65ab5a68e354887226a"
DENSO_REFERENCE_SHA256 = "266a52a9896cf7344a3c413cf157294d5b240e8ee6380967f090cf2fd1a2480a"
DENSO_REFERENCE_BYTES = 262144


def _entry(kind: int, cols: int, rows: int, x_addr: int, z_addr: int,
           y_addr: int | None = None) -> bytes:
    """One descriptor, byte-for-byte in the published layout."""
    if kind > 0xF:
        return struct.pack(">BBBxIIIxxxx", kind, cols, rows, x_addr, y_addr or 0, z_addr)
    return struct.pack(">BBxxIIxxxx", kind, cols, x_addr, z_addr)


def synthetic_dump(entries: list[bytes], *, size: int = 0x4000,
                   table_at: int = 0x1000) -> bytes:
    """A dump whose only structure is the descriptors at ``table_at``."""
    data = bytearray(size)
    for index, entry in enumerate(entries):
        start = table_at + sum(len(e) for e in entries[:index])
        data[start:start + len(entry)] = entry
    return bytes(data)


def _fetch_reference(target: Path) -> None:
    """Download the pinned dump through the GitHub contents API.

    ``gh`` is used when present (it is authenticated in this project's own
    workflow), with a plain token-authenticated request as the fallback.  A dump
    that does not match the pinned digest is refused, not adjusted for.
    """
    import base64
    import os
    import shutil
    import subprocess
    import urllib.request

    api = (f"https://api.github.com/repos/{DENSO_REFERENCE_REPO}/contents/"
           f"{DENSO_REFERENCE_PATH}?ref={DENSO_REFERENCE_COMMIT}")
    if shutil.which("gh"):
        out = subprocess.run(["gh", "api", api, "--jq", ".content"],
                             capture_output=True, text=True, timeout=120)
        if out.returncode == 0:
            target.write_bytes(base64.b64decode(out.stdout))
            return
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(api, headers=headers)
    with urllib.request.urlopen(request, timeout=120) as response:
        document = json.loads(response.read())
    target.write_bytes(base64.b64decode(document["content"]))


@pytest.fixture(scope="module")
def reference_dump(tmp_path_factory):
    """The public Denso dump, fetched once - or the test skips, never faked."""
    target = tmp_path_factory.mktemp("denso") / "32920-41G00.bin"
    if not target.exists():
        try:
            _fetch_reference(target)
        except Exception as exc:  # pragma: no cover - network
            pytest.skip(f"the public Denso reference dump is not reachable: {exc}")
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    assert digest == DENSO_REFERENCE_SHA256, "the reference dump is not the pinned file"
    return target


# -- the published layout, reproduced on a real dump ------------------------

def test_the_reader_finds_the_published_lookup_table_offset(reference_dump):
    data = reference_dump.read_bytes()
    assert len(data) == DENSO_REFERENCE_BYTES
    report = denso_lookup.describe(data)
    # 0x2C000 is the offset the published generator finds and prints for this file.
    assert report["lookup_table_offset"] == 0x2C000
    assert report["descriptors"] > 100


def test_the_reader_reproduces_the_published_titles(reference_dump):
    """Same descriptors, same shapes, same addresses as the published generator.

    The published tool names each map "2D map xN at 0xADDR" / "3D map xNyM at
    0xADDR".  If this reader disagreed on any address it would be reading a
    different structure, so the agreement is the evidence.
    """
    data = reference_dump.read_bytes()
    entries = list(denso_lookup.iter_entries(data))
    expected_start = ["2D map x17 at 0x2CC52", "2D map x40 at 0x2CCB4",
                      "2D map x15 at 0x2CCFA"]
    outright = [entry.table.split(" (")[0] for entry in entries]
    assert outright[:3] == expected_start
    assert sum(1 for e in entries if e.is_3d) == 67
    assert sum(1 for e in entries if not e.is_3d) == 78


def test_the_reader_stops_where_the_published_generator_walked_into_garbage(reference_dump):
    """145 descriptors here; the published tool emits 171, including impossible ones.

    Its 146th entry is "2D map x3 at 0xffff8e12" - an address past the end of a
    256 KiB image.  Reading on regardless is how a definition ends up pointing at
    a byte that is not there, so this reader stops and says why.
    """
    data = reference_dump.read_bytes()
    entries = list(denso_lookup.iter_entries(data))
    assert len(entries) == 145
    assert all(e.z_address < len(data) for e in entries)
    after = entries[-1].offset + (denso_lookup.SIZE_3D if entries[-1].is_3d
                                 else denso_lookup.SIZE_2D)
    assert data[after] == 0x05, "the next descriptor is the truncated one"
    with pytest.raises(denso_lookup.DensoLayoutError, match="outside the image"):
        denso_lookup.read_entry(data, after)


def test_an_implausible_descriptor_is_refused_and_names_why(reference_dump):
    data = reference_dump.read_bytes()
    with pytest.raises(denso_lookup.DensoLayoutError):
        denso_lookup.read_entry(data, 0)
    with pytest.raises(denso_lookup.DensoLayoutError, match="run off the end"):
        denso_lookup.read_entry(data, len(data) - 4)


def test_zero_length_and_oversized_descriptors_are_refused():
    """A descriptor is a claim about a file's own bytes, so bounds are checked."""
    data = bytearray(0x2000)
    struct.pack_into(">BBxxIIxxxx", data, 0x100, 0x09, 0, 0x400, 0x500)
    with pytest.raises(denso_lookup.DensoLayoutError, match="zero-length axis"):
        denso_lookup.read_entry(bytes(data), 0x100)

    struct.pack_into(">BBBxIIIxxxx", data, 0x200, 0x19, 0xFF, 0xFF, 0x400, 0x500, 0x600)
    with pytest.raises(denso_lookup.DensoLayoutError, match="above the"):
        denso_lookup.read_entry(bytes(data), 0x200)

    struct.pack_into(">BBxxIIxxxx", data, 0x300, 0x09, 8, 0x400, 0xFFFFFFFF)
    with pytest.raises(denso_lookup.DensoLayoutError, match="z axis is outside"):
        denso_lookup.read_entry(bytes(data), 0x300)


def test_the_axis_order_check_passes_once_asymmetric_widths_are_decoded(reference_dump):
    """All 145 descriptors on this real dump have ordered breakpoints.

    Earlier code swapped the x/y 2-bit width fields in the kind byte (reading
    bit 4 for x and bit 2 for y instead of ``[3:2]=x, [5:4]=y, [1:0]=z``),
    which made 30 valid 8-bit-axis descriptors (``0x05``, ``0x06``, ``0x25``)
    look unordered.
    """
    data = reference_dump.read_bytes()
    report = denso_lookup.describe(data)
    assert report["unordered_axes"] == 0
    assert report["data_regions_overlap"] is False

    # Pin asymmetric kind widths directly on real descriptors in 32920-41G00.bin.
    e_05 = denso_lookup.read_entry(data, 0x2C0B0)
    assert (e_05.kind, e_05.x_bits, e_05.y_bits, e_05.z_bits) == (0x05, 8, None, 8)
    assert denso_lookup.read_axis(data, e_05, "x")[:4] == [0.0, 8.0, 16.0, 24.0]
    e_25 = denso_lookup.read_entry(data, 0x2C3F0)
    assert (e_25.kind, e_25.x_bits, e_25.y_bits, e_25.z_bits) == (0x25, 8, 16, 8)
    assert denso_lookup.read_axis(data, e_25, "y") == [2048.0, 3072.0, 4096.0]


def test_kind_byte_two_bit_width_fields_and_invalid_kinds():
    """``[5:4]=y, [3:2]=x, [1:0]=z`` with ``01``=8-bit, ``10``=16-bit."""
    cases = [
        (0x05, 8, None, 8),
        (0x06, 8, None, 16),
        (0x09, 16, None, 8),
        (0x0A, 16, None, 16),
        (0x15, 8, 8, 8),
        (0x16, 8, 8, 16),
        (0x19, 16, 8, 8),
        (0x1A, 16, 8, 16),
        (0x25, 8, 16, 8),
        (0x26, 8, 16, 16),
        (0x29, 16, 16, 8),
        (0x2A, 16, 16, 16),
    ]
    data = bytearray(0x2000)
    for kind, xb, yb, zb in cases:
        raw = _entry(kind, 4, 3 if yb else 1, 0x400, 0x600, 0x500 if yb else None)
        data[0x100:0x100 + len(raw)] = raw
        entry = denso_lookup.read_entry(bytes(data), 0x100)
        assert (entry.x_bits, entry.y_bits, entry.z_bits) == (xb, yb, zb)

    for bad_kind in (0x00, 0x01, 0x03, 0x04, 0x07, 0x0B, 0x0F, 0x10, 0x14, 0x17, 0x20, 0x2B):
        raw = _entry(bad_kind, 4, 3 if bad_kind > 0xF else 1, 0x400, 0x600, 0x500)
        data[0x100:0x100 + len(raw)] = raw
        with pytest.raises(denso_lookup.DensoLayoutError):
            denso_lookup.read_entry(bytes(data), 0x100)


def test_a_synthetic_dump_with_a_self_inconsistent_axis_is_flagged():
    """A well-formed descriptor whose breakpoints fall is not a table either.

    The scan wants five consecutive descriptors before it believes it found a
    table, so this fixture uses five; only the first one's axis is unordered.
    """
    entries = [_entry(0x09, 4, 1, 0x800 + i * 0x10, 0x900 + i * 0x10)
               for i in range(5)]
    data = bytearray(synthetic_dump(entries, size=0x1000, table_at=0x400))
    # Breakpoints 512, 256, 768, 128: not monotonic in either direction.
    for index, value in enumerate((512, 256, 768, 128)):
        struct.pack_into(">H", data, 0x800 + index * 2, value)
    entry = next(denso_lookup.iter_entries(bytes(data)))
    assessed = denso_lookup.check_axes(bytes(data), entry)
    assert assessed["ordered"] is False
    assert assessed["axes"]["x"]["direction"] == "unordered"


# -- a definition authored from a dump -------------------------------------

def test_a_definition_from_a_dump_carries_real_breakpoints(reference_dump, tmp_path,
                                                           monkeypatch):
    """The authored XDF must point at the breakpoints, not at offset 0.

    An axis address of 0 renders placeholder labels from the image's first bytes,
    which look like data.  Every table this path writes therefore carries the
    x/y addresses read from the descriptor.
    """
    monkeypatch.setenv("GUZZIONBOARD_HOME", str(tmp_path))
    data = reference_dump.read_bytes()
    result = denso_lookup.to_definition_payload(
        data,
        family="DENSO-REFERENCE-32920-41G00",
        title="Denso reference dump",
        provenance=("Authored against a real Denso SuperH dump; every table's "
                    "boundaries come from that image's own lookup table."),
        image_sha256=hashlib.sha256(data).hexdigest(),
        source="map lookup table at 0x2C000, from the descriptor scan",
    )
    tables = result["payload"]["tables"]
    assert len(tables) == 145
    assert all(t["x_axis"]["address"] for t in tables)
    assert all(table["source"].startswith("map lookup table at 0x2C000")
               for table in tables)

    built = definition_authoring.build_definition(result["payload"])
    parsed = maps.XdfFile.from_file(built["path"])
    assert len(parsed.tables) == len(tables)
    rendered = parsed.render(FirmwareImage.from_file(reference_dump), address_base=0)
    assert rendered["errors"] == []
    first = rendered["tables"][0]
    # The breakpoints come from the image: 32768 down to 0, not 0,0,4,0,255...
    assert first["x"] == [str(value) for value in
                          range(32768, -1, -2048)][:17]
    three_d = next(entry for entry in rendered["tables"] if len(entry["values"]) > 1)
    assert three_d["y"][:6] == ["2048", "3072", "4096", "5120", "6144", "7168"]
    assert all(int(high) > int(low)
               for low, high in zip(three_d["y"], three_d["y"][1:])), "the y axis rises"


def test_a_definition_from_a_dump_must_say_where_the_layout_came_from(reference_dump):
    data = reference_dump.read_bytes()
    with pytest.raises(denso_lookup.DensoLayoutError, match="where the layout"):
        denso_lookup.to_definition_payload(
            data, family="X", title="X",
            provenance="Authored against a real Denso SuperH dump for this test.",
            source="  ",
        )


def test_unordered_descriptors_can_be_kept_only_on_request(tmp_path, monkeypatch):
    monkeypatch.setenv("GUZZIONBOARD_HOME", str(tmp_path))
    entries = [_entry(0x09, 4, 1, 0x800 + i * 0x10, 0x900 + i * 0x10)
               for i in range(5)]
    buf = bytearray(synthetic_dump(entries, size=0x1000, table_at=0x400))
    # First descriptor is unordered; the other four rise monotonically.
    for idx, val in enumerate((512, 256, 768, 128)):
        struct.pack_into(">H", buf, 0x800 + idx * 2, val)
    for i in range(1, 5):
        for idx, val in enumerate((100, 200, 300, 400)):
            struct.pack_into(">H", buf, 0x800 + i * 0x10 + idx * 2, val)
    data = bytes(buf)
    strict = denso_lookup.to_definition_payload(
        data, family="F", title="t", provenance="p" * 20, source="lookup table 0x400")
    loose = denso_lookup.to_definition_payload(
        data, family="F", title="t", provenance="p" * 20, source="lookup table 0x400",
        require_ordered=False)
    assert len(strict["skipped"]) == 1
    assert len(strict["payload"]["tables"]) == 4
    assert len(loose["payload"]["tables"]) == 5
    assert loose["skipped"] == []


def test_an_image_with_no_lookup_table_is_refused(tmp_path):
    noise = bytes((index * 37 + 11) & 0xFF for index in range(0x4000))
    with pytest.raises(denso_lookup.DensoLayoutError, match="no map lookup table"):
        denso_lookup.describe(noise)
    with pytest.raises(denso_lookup.DensoLayoutError, match="too small"):
        denso_lookup.describe(b"\x00" * 8)


def test_a_stated_offset_is_used_without_the_scan(reference_dump):
    data = reference_dump.read_bytes()
    report = denso_lookup.describe(data, position=0x2C000)
    assert report["lookup_table_offset"] == 0x2C000
    with pytest.raises(denso_lookup.DensoLayoutError, match="outside the image"):
        denso_lookup.describe(data, position=0x7FFFFFFF)


# -- the bench exposes the same reading -------------------------------------

def _bench():
    sys.path.insert(0, str(ROOT / "scripts"))
    import tune_bench

    return tune_bench


def test_the_bench_reads_a_denso_dump(reference_dump, capsys):
    bench = _bench()
    assert bench.main(["denso", "--image", str(reference_dump), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["lookup_table_offset"] == 0x2C000
    assert payload["unordered_axes"] == 0

    assert bench.main(["denso", "--image", str(reference_dump), "--limit", "2"]) == 0
    text = capsys.readouterr().out
    assert "0x2C000" in text and "descriptors" in text


def test_the_bench_refuses_to_define_without_a_source(reference_dump, tmp_path, capsys):
    bench = _bench()
    code = bench.main([
        "define", "--image", str(reference_dump), "--family", "F", "--title", "t",
        "--provenance", "Authored against a real Denso SuperH dump for this test.",
        "--source", "", "--yes",
    ])
    assert code == 2
    assert "--source" in capsys.readouterr().err


def test_the_bench_defines_then_the_workflow_takes_it(reference_dump, tmp_path,
                                                      capsys, monkeypatch):
    """define → the profile is editable → a session opens on the real numbers."""
    monkeypatch.setenv("GUZZIONBOARD_HOME", str(tmp_path))
    bench = _bench()
    common = [
        "--image", str(reference_dump), "--family", "DENSO-REFERENCE",
        "--title", "Denso reference", "--profile", "kawasaki_er6n_2006",
        "--provenance", ("Authored against a real Denso SuperH dump; the layout "
                         "comes from that image's own lookup table."),
        "--source", "map lookup table at 0x2C000",
    ]
    assert bench.main(["define", *common]) == 0
    dry = json.loads(capsys.readouterr().out)
    assert dry["dry_run"] is True and dry["tables"] == 145

    assert bench.main(["define", *common, "--yes"]) == 0
    streamed = capsys.readouterr()
    built = json.loads(streamed.out)
    assert built["status"] == "authored-not-reviewed"
    assert built["skipped_unordered"] == 0
    assert "nothing certifies a tune built from it" in " ".join(streamed.err.split())
    assert Path(built["path"]).is_file()
