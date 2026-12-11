"""An encrypted TunerPro definition must not be a dead end.

The format (signature ``05 22 97``, ``0x108``-byte header, RC4 under an MD5 key)
was recovered by ``NetworkDir/XDFDecrypt``; this module reproduces only its
built-in seed and refuses everything else.  The vector below is the real thing:
the two Yamaha Aerox definitions that blocked several earlier sessions are
encrypted XDFs which *are* readable with that seed, so the test asserts both the
decryption and the fact that the result is a definition our own parser accepts.
"""
from __future__ import annotations

import hashlib

import pytest

from guzzionboard import maps, xdf_decrypt

#: The built-in seed the upstream tool ships, and which opens the files below.
SEED = bytes.fromhex("24394164302421232a29315171506f775e")


def _encrypt(xml: bytes, seed: bytes = SEED, header: bytes = b"") -> bytes:
    """Wrap plain XML the way TunerPro does, using the same primitives.

    RC4 is symmetric, so encrypting is the decryptor run backwards - which is
    the point: nothing here re-implements the cipher a second way.
    """
    payload = xdf_decrypt._rc4(xdf_decrypt._md5(seed), xml)
    head = header or b"\x00" * xdf_decrypt.HEADER_SIZE
    return xdf_decrypt.SIGNATURE + head[len(xdf_decrypt.SIGNATURE):] + payload


SAMPLE = (
    b'<XDFFORMAT version="1.70"><XDFHEADER><flags>0x1</flags>'
    b'<BASEOFFSET offset="0" subtract="0" /></XDFHEADER></XDFFORMAT>'
)


def test_a_plain_definition_is_returned_untouched():
    got = xdf_decrypt.decrypt(SAMPLE)
    assert got.data == SAMPLE
    assert got.method == "plain-xml"


def test_a_definition_with_a_byte_order_mark_counts_as_plain():
    got = xdf_decrypt.decrypt(b"\xef\xbb\xbf" + SAMPLE)
    assert got.method == "plain-xml"


def test_an_empty_vector_is_refused_rather_than_guessed_at():
    with pytest.raises(xdf_decrypt.DecryptError):
        xdf_decrypt.decrypt(b"")


def test_an_encrypted_definition_opens_with_the_published_seed():
    wrapped = _encrypt(SAMPLE)
    assert xdf_decrypt.is_encrypted(wrapped) and not xdf_decrypt.is_plain_xdf(wrapped)

    got = xdf_decrypt.decrypt(wrapped)
    assert got.data == SAMPLE
    assert got.method == "built-in-seed"
    assert got.source_bytes == len(wrapped)
    # The record is what a caller keeps as provenance for the recovered file.
    assert got.as_dict()["sha256"] == hashlib.sha256(SAMPLE).hexdigest()


def test_a_definition_encrypted_under_another_password_is_refused():
    """No dictionary, no brute force: an unopenable file is reported, not cracked."""
    other = _encrypt(SAMPLE, seed=b"not-the-built-in-seed")
    with pytest.raises(xdf_decrypt.DecryptError) as excinfo:
        xdf_decrypt.decrypt(other)
    assert "does not open" in str(excinfo.value)

    # ...but the caller who knows the password can still get in.
    got = xdf_decrypt.decrypt(other, password="not-the-built-in-seed")
    assert got.data == SAMPLE
    assert got.method == "supplied-password"


def test_a_truncated_encrypted_file_is_reported_as_missing_its_payload():
    with pytest.raises(xdf_decrypt.DecryptError, match="no payload"):
        xdf_decrypt.decrypt(xdf_decrypt.SIGNATURE + b"\x00" * 8)


def test_describe_classifies_without_decrypting():
    assert xdf_decrypt.describe(SAMPLE)["kind"] == "plain-xml"
    assert xdf_decrypt.describe(_encrypt(SAMPLE))["kind"] == "encrypted"
    assert xdf_decrypt.describe(b"not an xdf at all")["readable"] is False


# ---------------------------------------------------------------------------
# The real files: two encrypted Yamaha Aerox definitions.
# ---------------------------------------------------------------------------

#: The exact commit whose two definitions this test reasons about, so a later
#: push upstream cannot silently change what was verified here.
AEROX_COMMIT = "e2a30fc3b9a166c59c922d68b55e3ea8a3b5198d"
AEROX_REPO = "AutotronicCommunity/YAMAHA-AEROX-XDF--BIN"

#: path -> (git blob sha, bytes, sha256 of what the seed recovers)
AEROX_FILES = {
    "AEROX  BBP-H594A-01.xdf": (
        "6506d13fc534d3420f423e029c47f6f8ad1fa63d", 75632,
        "1a1971bf5c06ab41cd88baed8ed5dfcfb8715d87c2aad1edf2bb63f7483d182a",
    ),
    "AEROX  BBP-H594A-11.xdf": (
        "4d2a5553b2fa95f2824db2765b1258d94f8098d0", 75632,
        "eed133753fe00a09bb4265decf6d4d7b1f951f5ede2aa72727829502fbf294f9",
    ),
}


def _fetch(name: str) -> bytes:
    """One pinned file from the Aerox repository, or a skip - never a fake.

    Not vendored: third-party calibration files stay out of this tree.  The
    synthetic tests above cover the cipher; this covers the claim the work
    started from.  It follows the same fetch-or-skip convention as
    ``test_denso_lookup``.
    """
    import base64
    import json
    import os
    import urllib.parse
    import urllib.request

    api = (f"https://api.github.com/repos/{AEROX_REPO}/contents/"
           f"{urllib.parse.quote(name)}?ref={AEROX_COMMIT}")
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(api, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        document = json.loads(response.read())
    return base64.b64decode(document["content"])


@pytest.fixture(scope="module")
def aerox_layouts():
    """Decrypt both definitions once and hand back their parsed layouts."""
    import shutil
    import subprocess

    if not shutil.which("gh") and not (__import__("os").environ.get("GITHUB_TOKEN")
                                      or __import__("os").environ.get("GH_TOKEN")):
        # The unauthenticated contents API is rate-limited; the developer box
        # that runs this has `gh`, so require one of the two rather than flake.
        pytest.skip("needs `gh` or a GITHUB_TOKEN to fetch the pinned files")

    layouts = []
    for name, (blob_sha, size, plaintext_sha) in AEROX_FILES.items():
        try:
            raw = _fetch(name)
        except Exception as exc:                     # pragma: no cover - network
            pytest.skip(f"cannot fetch {name!r}: {exc}")

        # Pin the bytes before reasoning about them: the commit is fixed, and
        # this catches a wrong or truncated download instead of asserting on it.
        assert len(raw) == size, (name, len(raw))
        assert hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest() == blob_sha

        assert xdf_decrypt.is_encrypted(raw)
        got = xdf_decrypt.decrypt(raw)
        assert got.method == "built-in-seed"
        assert hashlib.sha256(got.data).hexdigest() == plaintext_sha

        parsed = maps.XdfFile.from_string(got.data.decode("ISO-8859-1"))
        layouts.append(sorted(
            (table.title, table.embedded.address,
             -(-table.embedded.span_bits // 8))
            for table in parsed.tables
        ))
    return layouts


def test_the_blocked_yamaha_aerox_definitions_are_readable(aerox_layouts):
    """The files that were "encrypted, unusable" resolve to 36 named tables each."""
    first, second = aerox_layouts
    assert len(first) == 36
    # Identical addresses and titles: the vendor shipped one layout for two
    # calibrations, which is worth knowing before trusting either.
    assert first == second

    titles = [title for title, _, _ in first]
    assert any("Fuel" in title for title in titles)
    assert any("Ignition" in title for title in titles)


def test_the_recovered_layout_lands_inside_the_shipped_images(aerox_layouts):
    """Every table's last byte falls within the 1 MiB images the same repo ships.

    Sizes are not identities, so the anchor is only the image *length*: this test
    proves the definition is not addressing past the end of the file, nothing
    more.  It does not claim any table holds a calibration value.
    """
    image_size = 1048576
    for layout in aerox_layouts:
        for title, address, span in layout:
            assert 0 <= address < image_size, (title, hex(address))
            assert address + span <= image_size, (title, hex(address), span)


# ---------------------------------------------------------------------------
# The reader itself: an encrypted file is a readable definition.
# ---------------------------------------------------------------------------

def test_the_definition_reader_opens_an_encrypted_file(tmp_path):
    """`from_file` unwraps the file and records how, keeping the disk digest."""
    xml = (
        b'<XDFFORMAT version="1.70"><XDFHEADER><flags>0x1</flags>'
        b'<BASEOFFSET offset="0" subtract="0" /></XDFHEADER>'
        b'<XDFTABLE uniqueid="0x1" flags="0x30"><title>Fuel</title>'
        b'<XDFAXIS id="x"><EMBEDDEDDATA mmedtypeflags="0x2" '
        b'mmedelementsizebits="16"/><indexcount>2</indexcount></XDFAXIS>'
        b'<XDFAXIS id="y"><EMBEDDEDDATA mmedelementsizebits="8" '
        b'mmedmajorstridebits="-32"/><indexcount>2</indexcount></XDFAXIS>'
        b'<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x2" '
        b'mmedaddress="4096" mmedelementsizebits="16" mmedrowcount="2" '
        b'mmedcolcount="2"/></XDFAXIS></XDFTABLE></XDFFORMAT>'
    )
    raw = _encrypt(xml)
    path = tmp_path / "encrypted.xdf"
    path.write_bytes(raw)

    parsed = maps.XdfFile.from_file(path)
    assert parsed.decryption == "built-in-seed"
    # The digest is still the digest of the file on disk, not of the plaintext.
    assert parsed.file_sha256 == hashlib.sha256(raw).hexdigest()
    assert [table.title for table in parsed.tables] == ["Fuel"]


def test_the_definition_reader_reports_an_unopenable_file_as_an_xdf_error(tmp_path):
    path = tmp_path / "locked.xdf"
    path.write_bytes(_encrypt(b"<XDFFORMAT/>", seed=b"another-password"))
    with pytest.raises(maps.XdfError, match="locked.xdf"):
        maps.XdfFile.from_file(path)


def test_a_plain_definition_reports_no_decryption(tmp_path):
    path = tmp_path / "plain.xdf"
    path.write_bytes(SAMPLE.replace(b"</XDFHEADER>", b"</XDFHEADER>" + _TABLE))
    assert maps.XdfFile.from_file(path).decryption is None


_TABLE = (
    b'<XDFTABLE uniqueid="0x9" flags="0x30"><title>Plain</title>'
    b'<XDFAXIS id="x"><EMBEDDEDDATA mmedelementsizebits="16"/>'
    b'<indexcount>2</indexcount></XDFAXIS>'
    b'<XDFAXIS id="y"><EMBEDDEDDATA mmedelementsizebits="8" '
    b'mmedmajorstridebits="-32"/><indexcount>2</indexcount></XDFAXIS>'
    b'<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x2" mmedaddress="4096" '
    b'mmedelementsizebits="16" mmedrowcount="2" mmedcolcount="2"/></XDFAXIS>'
    b'</XDFTABLE>'
)
