"""Pin docs/PROTOCOL_NOTES.md's reader bring-up claims to the vendored EXEs.

The "Reader-side bring-up recovered from the vendored reader EXEs" subsection
of docs/PROTOCOL_NOTES.md cites virtual addresses inside the five reader
binaries under vendor/guzzidiag/tools/. Those are claims about bytes in files:
they must fail loudly when the zips are replaced, when an address stops
holding the instruction the prose describes, or when the doc stops citing an
address the test still pins.

The tests deliberately assert nothing about protocol semantics — no frame is
decoded here. They only prove that the doc, the provenance record, and the
binaries still agree with each other.

If a test fails:
- provenance hash mismatch -> the zip changed; re-run the evidence pipeline
  (reports/marelli-security) before touching the pins.
- byte mismatch at an address -> the binary changed or the VA was wrong;
  re-disassemble and rewrite BOTH the doc sentence and the pin together.
- doc citation missing -> the address was dropped from PROTOCOL_NOTES.md;
  restore the sentence or drop the pin deliberately, never silently.
"""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "vendor" / "guzzidiag" / "tools"
PROVENANCE = ROOT / "reports" / "marelli-security" / "expanded-provenance.json"
PROTOCOL_NOTES = ROOT / "docs" / "PROTOCOL_NOTES.md"

# archive -> {virtual address: exact bytes at that address}
CLAIMS: dict[str, dict[int, str]] = {
    "IAW15xReader_V0.68.zip": {
        0x401E76: "68004B0000",          # push $0x4b00  (19200 open)
        0x402059: "C744240832000000",    # movl $0x32    (50 ms timeout)
        0x402061: "C6042480",            # movb $0x80    (handshake byte)
        0x4020A5: "B880000000",          # mov $0x80     (accept echo)
        0x4020B2: "B855000000",          # mov $0x55     (require reply)
        0x402047: "810424204E0000",      # addl $0x4e20  (deadline +20 s)
        0x402123: "B855000000",          # mov $0x55     (re-check after echo)
    },
    "IAW5xReader_V0.28.zip": {
        0x403EDB: "68A0280000",          # push $0x28a0  (10400 open)
        0x404010: "837D5100",            # cmpl $0x0,0x51(%ebp)  (init selector)
        0x40366E: "682C010000",          # push $0x12c   (Sleep 300)
        0x4036AF: "6801000000",          # push $0x1     (break assert, code 3)
        0x4036DE: "83FB19",              # cmp $0x19     (25 ms hold)
        0x4036F2: "6800000000",          # push $0x0     (break release)
        0x403721: "83FB32",              # cmp $0x32     (50 ms wait)
        0x40375F: "C6450C81",            # movb $0x81    (StartCommunication)
        0x4037B1: "83FB02",              # cmp $0x2      (key-byte length)
        0x4037E1: "C6450C10",            # movb $0x10    (session builder)
        0x4020D0: "81FBE8030000",        # cmp $0x3e8    (Slow init 1000 ms)
        0x404004: "C74424080A000000",    # movl $0xa     (10 pulse retries)
        0x404065: "6820030000",          # push $0x320   (retry delay input)
        0x421083: b"Fast init".hex(),    # UI label for the 25/50 ms routine
        0x42138B: b"Slow init".hex(),    # UI label for the 1000 ms routine
        0x402D74: "C74424040A000000",    # movl $0xa     (security seed retries)
        0x402D81: "B801000000",          # mov $0x1      (27 01 seed subfn)
        0x402D8B: "E885210000",          # call 0x404f15 (27 01 builder)
        0x403052: "B802000000",          # mov $0x2      (27 02 key subfn)
        0x40305C: "E852ECFFFF",          # call 0x401cb3 (27 02 builder)
        0x40403F: "E81DF6FFFF",          # call 0x403661 (StartCommunication)
        0x4040E8: "6832000000",          # push $0x32    (Sleep 50 pre-session)
        0x4040F2: "B885000000",          # mov $0x85     (session sid)
        0x4040FC: "E8890D0000",          # call 0x404e8a (10 85 builder)
        0x404E9C: "C6450C10",            # movb $0x10    (parameterised 10)
        0x404EA0: "0FB6442414",          # movzbl 0x14(%esp)  (sid from arg)
        0x404EBB: "6802000000",          # push $0x2     (2-byte send)
        0x401FD3: "C6450C10",            # movb $0x10    (hardcoded 10 84 04)
        0x401FD9: "C6450D84",            # movb $0x84
        0x401FDF: "C6450E04",            # movb $0x04
        0x402009: "68D0070000",          # push $0x7d0   (receive timeout 2000)
        0x402B09: "E8B2F4FFFF",          # call 0x401fc0 (10 84 04 call site)
        0x404521: "6864000000",          # push $0x64    (Sleep 100 before 10 0c)
        0x40452B: "6800000000",          # push $0x0     (first 10 0c argument)
        0x404534: "E896F2FFFF",          # call 0x4037cf (10 0c 0c 09, arg 0)
        0x404551: "6864000000",          # push $0x64    (Sleep 100 before retry)
        0x40455B: "6801000000",          # push $0x1     (second 10 0c argument)
        0x404564: "E866F2FFFF",          # call 0x4037cf (10 0c 0c 09, arg 1)
    },
    "IAWMIUG3Reader_V0.05.zip": {
        0x402B61: "68A0280000",          # push $0x28a0  (10400 open)
        0x4040DC: "682C010000",          # push $0x12c   (Sleep 300)
        0x40414C: "83FB19",              # cmp $0x19     (25 ms hold)
        0x40418F: "83FB32",              # cmp $0x32     (50 ms wait)
        0x4041CD: "C6450C81",            # movb $0x81    (StartCommunication)
        0x40421F: "83FB02",              # cmp $0x2      (key-byte length)
        0x404224: "683C000000",          # push $0x3c    (Sleep 60 after keys)
        0x404259: "C6450C10",            # movb $0x10    (parameterised session)
        0x402D1A: "6881000000",          # push $0x81    (session sid 0x81)
        0x402D23: "E81F150000",          # call 0x404247 (10 81 builder)
        0x401B01: "C6450C10",            # movb $0x10    (hardcoded 10 84 04)
        0x401B07: "C6450D84",            # movb $0x84
        0x401B0D: "C6450E04",            # movb $0x04
        0x401B20: "6803000000",          # push $0x3     (3-byte send)
        0x403DA0: "B809000000",          # mov $0x9      (27 09 seed subfn)
        0x403DAA: "E8B2EBFFFF",          # call 0x402961 (27 09 builder)
        0x404062: "6864000000",          # push $0x64    (Sleep 100 before key)
        0x404071: "B80A000000",          # mov $0xa      (27 0a key subfn)
        0x40407B: "E838E0FFFF",          # call 0x4020b8 (27 0a builder)
    },
    "IAWMBC1Reader_V0.01.zip": {
        0x403360: "68A0280000",          # push $0x28a0  (10400 open)
        0x401FBA: "682C010000",          # push $0x12c   (Sleep 300)
        0x4020B1: "68B80B0000",          # push $0xbb8   (3000 ms greeting wait)
        0x4020D0: "B855000000",          # mov $0x55     (greeting byte)
        0x402177: "C6450C81",            # movb $0x81    (StartCommunication)
        0x4021C9: "83FB02",              # cmp $0x2      (key-byte length)
        0x4021D6: "6864000000",          # push $0x64    (Sleep 100 after keys)
        0x40264D: "C74424040A000000",    # movl $0xa     (security seed retries)
        0x40265A: "B809000000",          # mov $0x9      (27 09 seed subfn)
        0x402664: "E851220000",          # call 0x4048ba (27 09 builder)
        0x40291C: "6864000000",          # push $0x64    (Sleep 100 before key)
        0x40292B: "B80A000000",          # mov $0xa      (27 0a key subfn)
        0x402935: "E8BEF1FFFF",          # call 0x401af8 (27 0a builder)
        0x402947: "68DC050000",          # push $0x5dc   (1500 ms retry wait)
        0x40350F: "6864000000",          # push $0x64    (Sleep 100 pre-session)
        0x403519: "6881000000",          # push $0x81    (session sid)
        0x403522: "E8B3140000",          # call 0x4049da (10 81 builder)
        0x4049EC: "C6450C10",            # movb $0x10    (parameterised 10)
        0x4049F0: "0FB6442414",          # movzbl 0x14(%esp)  (sid from arg)
        0x404A0B: "6802000000",          # push $0x2     (2-byte send)
        0x404A22: "68E8030000",          # push $0x3e8   (receive timeout 1000)
        0x401E39: "C6450C10",            # movb $0x10    (hardcoded 10 84 04)
        0x401E3F: "C6450D84",            # movb $0x84
        0x401E45: "C6450E04",            # movb $0x04
        0x401E6F: "68D0070000",          # push $0x7d0   (receive timeout 2000)
        0x403944: "E8DDE4FFFF",          # call 0x401e26 (10 84 04 call site)
    },
    "IAW7SMReader_V0.03.zip": {
        0x40236C: "68A0280000",          # push $0x28a0  (10400 open)
        0x4028A3: "6800960000",          # push $0x9600  (38400 re-open)
        0x4018A2: "682C010000",          # push $0x12c   (Sleep 300)
        0x401912: "81FBC8000000",        # cmp $0xc8     (200 ms low)
        0x40199E: "81FB08070000",        # cmp $0x708    (1800 ms low)
        0x401A57: "B855000000",          # mov $0x55     (greeting byte)
        0x401A7E: "E8C7130000",          # call 0x402e4a (100 ms follow-up)
        0x401AD5: "F7D3",                # not %ebx      (complement ack)
        0x401AEA: "E888460000",          # call 0x406177 (one-byte send)
        0x401AFD: "E83C460000",          # call 0x40613e (follow-up helper)
        0x401B0B: "E83A130000",          # call 0x402e4a (100 ms receive)
        0x401B29: "6864000000",          # push $0x64    (flag Sleep 100)
        0x4024C2: "E8CEF3FFFF",          # call 0x401895 (wake call site)
        0x4042A3: "C6450C21",            # movb $0x21    (21 b0 builder)
        0x4042A9: "C6450DB0",            # movb $0xb0
        0x404301: "83FB43",              # cmp $0x43     (reply >= 0x43 bytes)
        0x40434C: "C6450C10",            # movb $0x10    (10 builder)
        0x40438B: "6803000000",          # push $0x3     (3-byte send: 10 85 07)
        0x402840: "6864000000",          # push $0x64    (Sleep 100 pre-session)
        0x40284A: "B807000000",          # mov $0x7      (session third byte)
        0x402850: "B885000000",          # mov $0x85     (session sid)
        0x402872: "6864000000",          # push $0x64    (Sleep 100 post-session)
        0x402880: "E87B370000",          # call 0x406000 (close before re-baud)
        0x4028B7: "E8F4380000",          # call 0x4061b0 (38400 open)
        0x403583: "C6450C83",            # movb $0x83    (timing builder)
        0x403589: "C6450D03",            # movb $0x03
        0x4035F1: "6807000000",          # push $0x7     (7-byte timing frame)
        0x403666: "C6450C27",            # movb $0x27    (generic 27 builder)
        0x4037A7: "B801000000",          # mov $0x1      (seed subfn 01)
        0x4037B1: "E895FEFFFF",          # call 0x40364b (27 01 builder)
        0x401C95: "C6450C27",            # movb $0x27    (key builder)
        0x401C9B: "C6450D02",            # movb $0x02    (key subfn 02)
        0x403A69: "6864000000",          # push $0x64    (Sleep 100 before key)
        0x403A7C: "E8FAE1FFFF",          # call 0x401c7b (27 02 builder)
        0x402188: "C6450C35",            # movb $0x35    (35 read builder)
        0x4041CE: "C6450C36",            # movb $0x36    (36 read builder)
        0x40422C: "6806000000",          # push $0x6     (6-byte read frame)
        0x402957: "E8F30D0000",          # call 0x40374f (security block)
        0x4029B9: "E882050000",          # call 0x402f40 (read block)
    },
}


def _provenance() -> dict:
    return json.loads(PROVENANCE.read_text(encoding="utf-8"))


def _artifact(archive: str) -> dict:
    for artifact in _provenance()["artifacts"]:
        if artifact["archive"] == archive:
            return artifact
    raise AssertionError(f"{archive} missing from {PROVENANCE.name}")


def _read_member(archive: str) -> bytes:
    artifact = _artifact(archive)
    with zipfile.ZipFile(TOOLS / archive) as zf:
        return zf.read(artifact["member"])


def test_reader_archives_and_members_match_provenance():
    """The five reader zips and their EXEs are byte-identical to provenance.

    Provenance is the record the security reports cite; if this fails, every
    VA claim downstream is being checked against an untrusted binary.
    """
    for archive in CLAIMS:
        artifact = _artifact(archive)
        zip_bytes = (TOOLS / archive).read_bytes()
        assert (
            hashlib.sha256(zip_bytes).hexdigest() == artifact["archive_sha256"]
        ), f"{archive} hash drifted from provenance; re-verify the evidence set"
        member_bytes = _read_member(archive)
        assert (
            hashlib.sha256(member_bytes).hexdigest() == artifact["sha256"]
        ), f"{artifact['member']} hash drifted from provenance"


def test_claimed_bytes_still_sit_at_these_addresses():
    """Every address cited in PROTOCOL_NOTES.md still holds the claimed bytes.

    Addresses are virtual (image base 0x400000); the provenance section table
    maps them to file offsets. A failure means the binary or the doc claim
    moved — fix both together, never just one side.
    """
    for archive, claims in CLAIMS.items():
        artifact = _artifact(archive)
        data = _read_member(archive)
        sections = artifact["sections"]
        for va, expected_hex in claims.items():
            below = [s for s in sections if int(s["va"], 16) <= va]
            assert below, f"{archive}: no section below {va:#x}"
            section = max(below, key=lambda s: int(s["va"], 16))
            start = int(section["va"], 16)
            size = int(section["virtual_size"], 16)
            assert va < start + size, (
                f"{archive}: {va:#x} outside section "
                f"{section['name']} ({start:#x}..{start + size:#x})"
            )
            offset = int(section["raw_offset"], 16) + (va - start)
            got = data[offset:offset + len(expected_hex) // 2]
            assert got.hex().upper() == expected_hex.upper(), (
                f"{archive}: {va:#x} holds {got.hex()}, "
                f"PROTOCOL_NOTES claims {expected_hex}"
            )


def test_protocol_notes_cites_every_pinned_address():
    """The doc must keep citing each pinned address, so prose and pins stay tied.

    If this fails after a deliberate doc edit, drop the corresponding pin in
    CLAIMS in the same change.
    """
    text = PROTOCOL_NOTES.read_text(encoding="utf-8")
    assert "Reader-side bring-up recovered from the vendored reader EXEs" in text
    missing = [
        f"{archive} {va:#x}"
        for archive, claims in CLAIMS.items()
        for va in claims
        if f"{va:#x}" not in text and f"{va:#X}" not in text
    ]
    assert missing == [], (
        "addresses pinned in the test but absent from PROTOCOL_NOTES.md: "
        + ", ".join(missing)
    )
