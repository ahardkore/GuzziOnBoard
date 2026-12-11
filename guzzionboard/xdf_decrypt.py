"""Open a TunerPro XDF that has been wrapped in TunerPro's own encryption.

TunerPro can save a definition encrypted.  The file then starts with the three
bytes ``05 22 97`` and carries an ``0x108``-byte header followed by an RC4
ciphertext rather than XML, so a reader that expects ``<XDFFORMAT>`` refuses it.
For this project that turned a definition into a dead end: an encrypted XDF is a
definition someone published, and refusing it loses every table inside.

The format, as recovered by ``NetworkDir/XDFDecrypt`` (see
``docs/EXTERNAL_MOTORCYCLE_RESEARCH.md`` for the evaluation and its licence
position):

* signature ``05 22 97`` at offset 0;
* payload begins at ``0x108``;
* key = MD5 of a password, RC4 applied to the payload;
* the plaintext is XML, so decryption is self-checking - a wrong key produces
  bytes without ``<XDFFORMAT``.

``NetworkDir`` publishes a built-in seed that its own tool tries before any
password.  That seed is reproduced here because it is what makes an encrypted
definition readable *without* knowing a password, which is the only case this
project can act on at all.  It is a constant from that published source, not a
value derived here.

What this module deliberately does not do:

* crack a password.  There is no dictionary, no brute force, no rockyou.  A file
  the built-in seed does not open is reported as unreadable, full stop.
* strip ``<modifypassword>``.  That element protects an author's edit lock, and
  removing it is a different act from reading a file - not this project's call.
* claim the decrypted definition is correct.  It is XML that names tables; the
  same provenance and fitment rules apply to it as to any other definition.

The output goes to the caller as bytes.  Nothing here writes into the bundled
library, and an authored definition must still pass the ordinary provenance gate.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

SCHEMA = "guzzionboard.xdf-decrypt/v1"

#: First three bytes of an encrypted TunerPro definition.
SIGNATURE = b"\x05\x22\x97"

#: Where the ciphertext starts; the header in between carries no key material.
HEADER_SIZE = 0x108

#: The published built-in seed, as the hex string the upstream source holds.
_SEED_HEX = "24394164302421232a29315171506f775e"

#: Enough plaintext to recognise the XML marker without decrypting the whole file.
PROBE_BYTES = 400

_XML_MARKER = b"<XDFFORMAT"


class DecryptError(Exception):
    """An encrypted definition could not be opened."""


@dataclass(frozen=True)
class Decrypted:
    """A definition recovered from an encrypted file."""

    data: bytes
    method: str
    source_bytes: int

    def as_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "method": self.method,
            "plaintext_bytes": len(self.data),
            "source_bytes": self.source_bytes,
            "sha256": hashlib.sha256(self.data).hexdigest(),
        }


def is_encrypted(raw: bytes) -> bool:
    """Whether these bytes are an encrypted definition rather than plain XML."""
    return len(raw) >= len(SIGNATURE) and bytes(raw[: len(SIGNATURE)]) == SIGNATURE


def is_plain_xdf(raw: bytes) -> bool:
    """Whether these bytes already begin with XDF XML.

    A leading byte-order mark is tolerated: an editor may have added one, and
    ``maps._decode_xdf`` handles the same case for the files it reads.
    """
    head = bytes(raw[:PROBE_BYTES])
    if head.startswith(b"\xef\xbb\xbf"):
        head = head[3:]
    return _XML_MARKER.lower() in head.lower()


def _md5(data: bytes) -> bytes:
    return hashlib.md5(data).digest()  # noqa: S324 - the format's own KDF, not a security choice


def _rc4(key: bytes, data: bytes) -> bytes:
    """RC4, exactly as the format uses it (KSA + PRGA, no discard)."""
    if not key:
        raise DecryptError("empty RC4 key")
    state = list(range(256))
    j = 0
    for i in range(256):
        j = (j + state[i] + key[i % len(key)]) & 0xFF
        state[i], state[j] = state[j], state[i]
    out = bytearray(len(data))
    i = j = 0
    for n, byte in enumerate(data):
        i = (i + 1) & 0xFF
        j = (j + state[i]) & 0xFF
        state[i], state[j] = state[j], state[i]
        out[n] = byte ^ state[(state[i] + state[j]) & 0xFF]
    return bytes(out)


def _try_seed(seed: bytes, payload: bytes) -> bytes | None:
    """The plaintext if this seed is the key, else ``None``.

    Only the probe is decrypted first: an RC4 keystream is positional, so the
    first 400 plaintext bytes are the same bytes a full decryption would produce.
    """
    key = _md5(seed)
    if not is_plain_xdf(_rc4(key, payload[:PROBE_BYTES])):
        return None
    return _rc4(key, payload)


def decrypt(raw: bytes, *, password: str | None = None) -> Decrypted:
    """Recover the XML from an encrypted definition.

    Tries the published built-in seed first, then ``password`` when one is
    supplied.  Raises :class:`DecryptError` otherwise - there is no dictionary
    search here and no fallback that guesses.
    """
    raw = bytes(raw)
    if is_plain_xdf(raw):
        return Decrypted(data=raw, method="plain-xml", source_bytes=len(raw))
    if not is_encrypted(raw):
        raise DecryptError(
            "not an encrypted TunerPro definition: expected %s at offset 0 "
            "or an <XDFFORMAT> marker" % SIGNATURE.hex(" ")
        )
    if len(raw) <= HEADER_SIZE:
        raise DecryptError("encrypted definition has no payload after the header")
    payload = raw[HEADER_SIZE:]

    builtin = _try_seed(bytes.fromhex(_SEED_HEX), payload)
    if builtin is not None:
        return Decrypted(data=builtin, method="built-in-seed", source_bytes=len(raw))

    if password:
        supplied = _try_seed(password.encode("latin-1", "replace"), payload)
        if supplied is not None:
            return Decrypted(data=supplied, method="supplied-password", source_bytes=len(raw))

    raise DecryptError(
        "the built-in seed does not open this definition and no working password "
        "was supplied; this module does not guess passwords"
    )


def describe(raw: bytes) -> dict:
    """Classify a definition file without decrypting it."""
    kind = ("encrypted" if is_encrypted(raw)
            else "plain-xml" if is_plain_xdf(raw)
            else "unrecognised")
    return {
        "schema": SCHEMA,
        "kind": kind,
        "bytes": len(raw),
        "readable": kind != "unrecognised",
    }
