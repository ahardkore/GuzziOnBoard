"""Clean-room offline editor for aRacer RC X-series tune files (``.amx`` / ``.asx``).

Clean-room Python-stdlib-only implementation of the tune container, XML schema,
optional user-supplied ``ControlFile_*.xml`` / ``ScaleData.xml`` definitions,
``float32``-parity scaling, and surgical span-preserving editing documented in
``xeno-hf/XenoBrex`` (``GPL-3.0``, commit
``f843864702b39ea4dd553e210f6fa0714fb2a98f``).

Supports all 7 RC X-series ``MAP_Type`` platforms:

* ``AMX`` / ``ASX`` — RC Mini X / Super X (``S3``)
* ``AMX2`` / ``ASX2`` — RC Mini X2 / Super X2 (``X2``)
* ``A4X`` — RC Super X 4-cylinder (``CYL4``)
* ``AZR`` — RZR (``RZR``)
* ``SXS`` — SXS (``SXS``)
* ``AMG`` — SYM MGU (``MGU_SYM``)
* ``AM6`` — UMA M9 (``UMA_M9``; plaintext XML works; encrypted containers use a
  separate key outside the standard PBKDF2 scheme and are reported accordingly)

Container format (when encrypted): ``Base64(AES-128-CBC-PKCS7(utf8_xml))`` with
``dk = PBKDF2-HMAC-SHA1(key1, key2, iterations=1000, dklen=32)``, where
``aes_key = dk[:16]`` and ``iv = dk[16:]``.

**No encryption keys, ``ControlFile`` definitions, firmware, or factory tunes
are bundled.** Users supply their own plaintext or encrypted tune files,
optional ``ControlFile`` / ``ScaleData`` XML, and (for encrypted files)
``key1`` / ``key2`` credentials at invocation time. Keys are never emitted in
return payloads, error messages, logs, or manifests.

Offline only (``flash_ready = false``, ``hardware_tested = false``).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import math
import re
import struct
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from xml.sax.saxutils import escape as _xml_escape
from xml.sax.saxutils import unescape as _xml_unescape

UPSTREAM_SOURCE = (
    "xeno-hf/XenoBrex@f843864702b39ea4dd553e210f6fa0714fb2a98f (GPL-3.0; "
    "no keys, ControlFiles, firmware, or tunes bundled)"
)

MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_CELLS = 4_000_000
MAX_XML_DEPTH = 32
PBKDF2_ITERATIONS = 1000
SYMGU_ID_OFFSET = 2560

SCALE_PCT_MAX = 25.0
RAW_OFFSET_MAX_DEFAULT = 10_000

_LAST_SAVE_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_FORBIDDEN_XML_RE = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)\b|<\?\s*xml-stylesheet\b", re.IGNORECASE)
_DYNA_AXIS_RE = re.compile(r"^Dyna-(\d+)(?:-(.*))?$")

# ---------------------------------------------------------------------------
# Platform table (matching XenoBrex Platform.kt)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PlatformSpec:
    code: str
    label: str
    map_types: tuple[str, ...]
    standard_container_key: bool = True
    notes: str = ""


PLATFORMS: tuple[PlatformSpec, ...] = (
    PlatformSpec("S3", "aRacer RC Mini X / Super X", ("AMX", "ASX")),
    PlatformSpec("X2", "aRacer RC Mini X2 / Super X2", ("AMX2", "ASX2")),
    PlatformSpec("CYL4", "aRacer RC Super X 4-Cylinder", ("A4X",)),
    PlatformSpec("RZR", "aRacer RZR", ("AZR",)),
    PlatformSpec("SXS", "aRacer SXS", ("SXS",)),
    PlatformSpec("MGU_SYM", "aRacer SYM MGU", ("AMG",)),
    PlatformSpec(
        "UMA_M9",
        "UMA Racing M9",
        ("AM6",),
        standard_container_key=False,
        notes="Uses a distinct container encryption scheme; plaintext XML only.",
    ),
)

_PLATFORM_BY_MAP_TYPE: dict[str, PlatformSpec] = {
    mt: spec for spec in PLATFORMS for mt in spec.map_types
}


class AracerAmxError(ValueError):
    """Raised when an aRacer tune, definition, key, or edit request is invalid."""


# ---------------------------------------------------------------------------
# Pure-Python FIPS-197 AES-128-CBC + PKCS#7 (0 runtime dependencies)
# ---------------------------------------------------------------------------

_AES_SBOX = (
    0x63, 0x7C, 0x77, 0x7B, 0xF2, 0x6B, 0x6F, 0xC5, 0x30, 0x01, 0x67, 0x2B, 0xFE, 0xD7, 0xAB, 0x76,
    0xCA, 0x82, 0xC9, 0x7D, 0xFA, 0x59, 0x47, 0xF0, 0xAD, 0xD4, 0xA2, 0xAF, 0x9C, 0xA4, 0x72, 0xC0,
    0xB7, 0xFD, 0x93, 0x26, 0x36, 0x3F, 0xF7, 0xCC, 0x34, 0xA5, 0xE5, 0xF1, 0x71, 0xD8, 0x31, 0x15,
    0x04, 0xC7, 0x23, 0xC3, 0x18, 0x96, 0x05, 0x9A, 0x07, 0x12, 0x80, 0xE2, 0xEB, 0x27, 0xB2, 0x75,
    0x09, 0x83, 0x2C, 0x1A, 0x1B, 0x6E, 0x5A, 0xA0, 0x52, 0x3B, 0xD6, 0xB3, 0x29, 0xE3, 0x2F, 0x84,
    0x53, 0xD1, 0x00, 0xED, 0x20, 0xFC, 0xB1, 0x5B, 0x6A, 0xCB, 0xBE, 0x39, 0x4A, 0x4C, 0x58, 0xCF,
    0xD0, 0xEF, 0xAA, 0xFB, 0x43, 0x4D, 0x33, 0x85, 0x45, 0xF9, 0x02, 0x7F, 0x50, 0x3C, 0x9F, 0xA8,
    0x51, 0xA3, 0x40, 0x8F, 0x92, 0x9D, 0x38, 0xF5, 0xBC, 0xB6, 0xDA, 0x21, 0x10, 0xFF, 0xF3, 0xD2,
    0xCD, 0x0C, 0x13, 0xEC, 0x5F, 0x97, 0x44, 0x17, 0xC4, 0xA7, 0x7E, 0x3D, 0x64, 0x5D, 0x19, 0x73,
    0x60, 0x81, 0x4F, 0xDC, 0x22, 0x2A, 0x90, 0x88, 0x46, 0xEE, 0xB8, 0x14, 0xDE, 0x5E, 0x0B, 0xDB,
    0xE0, 0x32, 0x3A, 0x0A, 0x49, 0x06, 0x24, 0x5C, 0xC2, 0xD3, 0xAC, 0x62, 0x91, 0x95, 0xE4, 0x79,
    0xE7, 0xC8, 0x37, 0x6D, 0x8D, 0xD5, 0x4E, 0xA9, 0x6C, 0x56, 0xF4, 0xEA, 0x65, 0x7A, 0xAE, 0x08,
    0xBA, 0x78, 0x25, 0x2E, 0x1C, 0xA6, 0xB4, 0xC6, 0xE8, 0xDD, 0x74, 0x1F, 0x4B, 0xBD, 0x8B, 0x8A,
    0x70, 0x3E, 0xB5, 0x66, 0x48, 0x03, 0xF6, 0x0E, 0x61, 0x35, 0x57, 0xB9, 0x86, 0xC1, 0x1D, 0x9E,
    0xE1, 0xF8, 0x98, 0x11, 0x69, 0xD9, 0x8E, 0x94, 0x9B, 0x1E, 0x87, 0xE9, 0xCE, 0x55, 0x28, 0xDF,
    0x8C, 0xA1, 0x89, 0x0D, 0xBF, 0xE6, 0x42, 0x68, 0x41, 0x99, 0x2D, 0x0F, 0xB0, 0x54, 0xBB, 0x16,
)
_AES_INV_SBOX = tuple(_AES_SBOX.index(i) for i in range(256))
_AES_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)


def _xtime(a: int) -> int:
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else (a << 1) & 0xFF


def _gmul_table(c: int) -> tuple[int, ...]:
    out = []
    for a in range(256):
        p = 0
        aa = a
        bb = c
        for _ in range(8):
            if bb & 1:
                p ^= aa
            aa = _xtime(aa)
            bb >>= 1
        out.append(p)
    return tuple(out)


_GM2 = _gmul_table(2)
_GM3 = _gmul_table(3)
_GM9 = _gmul_table(9)
_GM11 = _gmul_table(11)
_GM13 = _gmul_table(13)
_GM14 = _gmul_table(14)


def _aes128_expand_key(key: bytes) -> list[list[int]]:
    if len(key) != 16:
        raise AracerAmxError("AES-128 key must be exactly 16 bytes")
    rk = list(key)
    sbox = _AES_SBOX
    for r in range(10):
        t0, t1, t2, t3 = rk[-4], rk[-3], rk[-2], rk[-1]
        t0, t1, t2, t3 = sbox[t1] ^ _AES_RCON[r], sbox[t2], sbox[t3], sbox[t0]
        base = len(rk) - 16
        rk.extend((rk[base] ^ t0, rk[base + 1] ^ t1, rk[base + 2] ^ t2, rk[base + 3] ^ t3))
        for _ in range(3):
            b = len(rk) - 16
            rk.extend((
                rk[b] ^ rk[-4],
                rk[b + 1] ^ rk[-3],
                rk[b + 2] ^ rk[-2],
                rk[b + 3] ^ rk[-1],
            ))
    return [rk[i : i + 16] for i in range(0, 176, 16)]


def _aes128_encrypt_block(block: list[int], rks: list[list[int]]) -> list[int]:
    sbox = _AES_SBOX
    gm2, gm3 = _GM2, _GM3
    k = rks[0]
    s = [block[i] ^ k[i] for i in range(16)]
    for rnd in range(1, 10):
        # SubBytes + ShiftRows
        a0, a1, a2, a3 = sbox[s[0]], sbox[s[5]], sbox[s[10]], sbox[s[15]]
        b0, b1, b2, b3 = sbox[s[4]], sbox[s[9]], sbox[s[14]], sbox[s[3]]
        c0, c1, c2, c3 = sbox[s[8]], sbox[s[13]], sbox[s[2]], sbox[s[7]]
        d0, d1, d2, d3 = sbox[s[12]], sbox[s[1]], sbox[s[6]], sbox[s[11]]
        k = rks[rnd]
        # MixColumns + AddRoundKey
        s = [
            gm2[a0] ^ gm3[a1] ^ a2 ^ a3 ^ k[0],
            a0 ^ gm2[a1] ^ gm3[a2] ^ a3 ^ k[1],
            a0 ^ a1 ^ gm2[a2] ^ gm3[a3] ^ k[2],
            gm3[a0] ^ a1 ^ a2 ^ gm2[a3] ^ k[3],
            gm2[b0] ^ gm3[b1] ^ b2 ^ b3 ^ k[4],
            b0 ^ gm2[b1] ^ gm3[b2] ^ b3 ^ k[5],
            b0 ^ b1 ^ gm2[b2] ^ gm3[b3] ^ k[6],
            gm3[b0] ^ b1 ^ b2 ^ gm2[b3] ^ k[7],
            gm2[c0] ^ gm3[c1] ^ c2 ^ c3 ^ k[8],
            c0 ^ gm2[c1] ^ gm3[c2] ^ c3 ^ k[9],
            c0 ^ c1 ^ gm2[c2] ^ gm3[c3] ^ k[10],
            gm3[c0] ^ c1 ^ c2 ^ gm2[c3] ^ k[11],
            gm2[d0] ^ gm3[d1] ^ d2 ^ d3 ^ k[12],
            d0 ^ gm2[d1] ^ gm3[d2] ^ d3 ^ k[13],
            d0 ^ d1 ^ gm2[d2] ^ gm3[d3] ^ k[14],
            gm3[d0] ^ d1 ^ d2 ^ gm2[d3] ^ k[15],
        ]
    k = rks[10]
    return [
        sbox[s[0]] ^ k[0], sbox[s[5]] ^ k[1], sbox[s[10]] ^ k[2], sbox[s[15]] ^ k[3],
        sbox[s[4]] ^ k[4], sbox[s[9]] ^ k[5], sbox[s[14]] ^ k[6], sbox[s[3]] ^ k[7],
        sbox[s[8]] ^ k[8], sbox[s[13]] ^ k[9], sbox[s[2]] ^ k[10], sbox[s[7]] ^ k[11],
        sbox[s[12]] ^ k[12], sbox[s[1]] ^ k[13], sbox[s[6]] ^ k[14], sbox[s[11]] ^ k[15],
    ]


def _aes128_decrypt_block(block: list[int], rks: list[list[int]]) -> list[int]:
    isbox = _AES_INV_SBOX
    g9, g11, g13, g14 = _GM9, _GM11, _GM13, _GM14
    k = rks[10]
    s = [block[i] ^ k[i] for i in range(16)]
    for rnd in range(9, 0, -1):
        k = rks[rnd]
        # InvShiftRows + InvSubBytes + AddRoundKey
        a0, a1, a2, a3 = isbox[s[0]] ^ k[0], isbox[s[13]] ^ k[1], isbox[s[10]] ^ k[2], isbox[s[7]] ^ k[3]
        b0, b1, b2, b3 = isbox[s[4]] ^ k[4], isbox[s[1]] ^ k[5], isbox[s[14]] ^ k[6], isbox[s[11]] ^ k[7]
        c0, c1, c2, c3 = isbox[s[8]] ^ k[8], isbox[s[5]] ^ k[9], isbox[s[2]] ^ k[10], isbox[s[15]] ^ k[11]
        d0, d1, d2, d3 = isbox[s[12]] ^ k[12], isbox[s[9]] ^ k[13], isbox[s[6]] ^ k[14], isbox[s[3]] ^ k[15]
        # InvMixColumns
        s = [
            g14[a0] ^ g11[a1] ^ g13[a2] ^ g9[a3],
            g9[a0] ^ g14[a1] ^ g11[a2] ^ g13[a3],
            g13[a0] ^ g9[a1] ^ g14[a2] ^ g11[a3],
            g11[a0] ^ g13[a1] ^ g9[a2] ^ g14[a3],
            g14[b0] ^ g11[b1] ^ g13[b2] ^ g9[b3],
            g9[b0] ^ g14[b1] ^ g11[b2] ^ g13[b3],
            g13[b0] ^ g9[b1] ^ g14[b2] ^ g11[b3],
            g11[b0] ^ g13[b1] ^ g9[b2] ^ g14[b3],
            g14[c0] ^ g11[c1] ^ g13[c2] ^ g9[c3],
            g9[c0] ^ g14[c1] ^ g11[c2] ^ g13[c3],
            g13[c0] ^ g9[c1] ^ g14[c2] ^ g11[c3],
            g11[c0] ^ g13[c1] ^ g9[c2] ^ g14[c3],
            g14[d0] ^ g11[d1] ^ g13[d2] ^ g9[d3],
            g9[d0] ^ g14[d1] ^ g11[d2] ^ g13[d3],
            g13[d0] ^ g9[d1] ^ g14[d2] ^ g11[d3],
            g11[d0] ^ g13[d1] ^ g9[d2] ^ g14[d3],
        ]
    k = rks[0]
    return [
        isbox[s[0]] ^ k[0], isbox[s[13]] ^ k[1], isbox[s[10]] ^ k[2], isbox[s[7]] ^ k[3],
        isbox[s[4]] ^ k[4], isbox[s[1]] ^ k[5], isbox[s[14]] ^ k[6], isbox[s[11]] ^ k[7],
        isbox[s[8]] ^ k[8], isbox[s[5]] ^ k[9], isbox[s[2]] ^ k[10], isbox[s[15]] ^ k[11],
        isbox[s[12]] ^ k[12], isbox[s[9]] ^ k[13], isbox[s[6]] ^ k[14], isbox[s[3]] ^ k[15],
    ]


def aes128_cbc_encrypt(key: bytes, iv: bytes, plaintext: bytes, *, padding: bool = True) -> bytes:
    """Encrypt ``plaintext`` with AES-128-CBC (optional PKCS#7 padding)."""
    if len(iv) != 16:
        raise AracerAmxError("AES-128-CBC IV must be exactly 16 bytes")
    if padding:
        pad_len = 16 - (len(plaintext) % 16)
        data = plaintext + bytes([pad_len]) * pad_len
    else:
        if len(plaintext) % 16 != 0:
            raise AracerAmxError("unpadded AES-128-CBC plaintext must be a multiple of 16 bytes")
        data = plaintext
    rks = _aes128_expand_key(key)
    prev = list(iv)
    out = bytearray(len(data))
    for off in range(0, len(data), 16):
        xored = [data[off + i] ^ prev[i] for i in range(16)]
        enc = _aes128_encrypt_block(xored, rks)
        out[off : off + 16] = enc
        prev = enc
    return bytes(out)


def aes128_cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes, *, padding: bool = True) -> bytes:
    """Decrypt ``ciphertext`` with AES-128-CBC (optional PKCS#7 unpadding)."""
    if len(iv) != 16:
        raise AracerAmxError("AES-128-CBC IV must be exactly 16 bytes")
    if not ciphertext or len(ciphertext) % 16 != 0:
        raise AracerAmxError("AES-128-CBC ciphertext length must be a positive multiple of 16 bytes")
    rks = _aes128_expand_key(key)
    prev = list(iv)
    out = bytearray(len(ciphertext))
    for off in range(0, len(ciphertext), 16):
        blk = list(ciphertext[off : off + 16])
        dec = _aes128_decrypt_block(blk, rks)
        out[off : off + 16] = [dec[i] ^ prev[i] for i in range(16)]
        prev = blk
    if not padding:
        return bytes(out)
    pad_len = out[-1]
    if pad_len < 1 or pad_len > 16 or not hmac.compare_digest(out[-pad_len:], bytes([pad_len]) * pad_len):
        raise AracerAmxError("container decryption failed (invalid padding or wrong key)")
    return bytes(out[:-pad_len])


def derive_container_key(key1: bytes | str, key2: bytes | str) -> tuple[bytes, bytes]:
    """Derive ``(aes_key_16, iv_16)`` via PBKDF2-HMAC-SHA1 (1000 iterations, 32 bytes)."""
    k1 = key1.encode("utf-8") if isinstance(key1, str) else bytes(key1)
    k2 = key2.encode("utf-8") if isinstance(key2, str) else bytes(key2)
    if not k1 or not k2:
        raise AracerAmxError("both key1 and key2 must be non-empty")
    dk = hashlib.pbkdf2_hmac("sha1", k1, k2, PBKDF2_ITERATIONS, dklen=32)
    return dk[:16], dk[16:]


def _looks_like_xml(raw: bytes) -> bool:
    stripped = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
    stripped = stripped.lstrip()
    return stripped.startswith(b"<")


def decode_container(
    raw: bytes,
    *,
    key1: bytes | str | None = None,
    key2: bytes | str | None = None,
) -> tuple[str, bool, bool]:
    """Return ``(xml_text, was_encrypted, had_bom)``.

    Never includes supplied key bytes in any exception message.
    """
    if len(raw) > MAX_FILE_BYTES:
        raise AracerAmxError(f"file exceeds {MAX_FILE_BYTES} byte safety limit")
    had_bom = raw.startswith(b"\xef\xbb\xbf")
    if _looks_like_xml(raw):
        body = raw[3:] if had_bom else raw
        if _FORBIDDEN_XML_RE.search(body):
            raise AracerAmxError("refusing XML containing DOCTYPE, ENTITY, or xml-stylesheet")
        try:
            return body.decode("utf-8"), False, had_bom
        except UnicodeDecodeError as exc:
            raise AracerAmxError("plaintext XML is not valid UTF-8") from exc

    if key1 is None or key2 is None:
        raise AracerAmxError(
            "file appears encrypted; provide user-supplied key1 and key2 (no keys are bundled)"
        )
    b64_body = raw[3:] if had_bom else raw
    b64_clean = b"".join(b64_body.split())
    try:
        ciphertext = base64.b64decode(b64_clean, validate=True)
    except ValueError as exc:
        raise AracerAmxError("encrypted container is not valid Base64") from exc
    if not ciphertext or len(ciphertext) % 16 != 0:
        raise AracerAmxError("encrypted container ciphertext is not a multiple of 16 bytes")

    aes_key, iv = derive_container_key(key1, key2)
    plain = aes128_cbc_decrypt(aes_key, iv, ciphertext, padding=True)
    plain_bom = plain.startswith(b"\xef\xbb\xbf")
    if plain_bom:
        plain = plain[3:]
    if _FORBIDDEN_XML_RE.search(plain):
        raise AracerAmxError("refusing decrypted XML containing DOCTYPE, ENTITY, or xml-stylesheet")
    try:
        text = plain.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AracerAmxError("container decryption did not yield valid UTF-8 (wrong key)") from exc
    if not text.lstrip().startswith("<"):
        raise AracerAmxError("container decryption did not yield XML (wrong key)")
    return text, True, plain_bom


def encode_container(
    xml_text: str,
    *,
    encrypt: bool,
    key1: bytes | str | None = None,
    key2: bytes | str | None = None,
    had_bom: bool = False,
) -> bytes:
    """Serialize ``xml_text`` back to plaintext UTF-8 or single-line Base64 AES-128-CBC."""
    payload = xml_text.encode("utf-8")
    if had_bom:
        payload = b"\xef\xbb\xbf" + payload
    if not encrypt:
        return payload
    if key1 is None or key2 is None:
        raise AracerAmxError("key1 and key2 are required to encrypt container output")
    aes_key, iv = derive_container_key(key1, key2)
    return base64.b64encode(aes128_cbc_encrypt(aes_key, iv, payload, padding=True))


# ---------------------------------------------------------------------------
# Minimal span-preserving strict XML parser (no external entities / DTDs)
# ---------------------------------------------------------------------------

_TAG_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.:-]*")
_ATTR_RE = re.compile(r"""\s+([A-Za-z_][A-Za-z0-9_.:-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


@dataclass
class _XmlElem:
    name: str
    attrs: dict[str, str]
    start: int
    inner_start: int
    inner_end: int
    end: int
    children: list[_XmlElem] = field(default_factory=list)

    def child(self, name: str) -> _XmlElem | None:
        for ch in self.children:
            if ch.name == name:
                return ch
        return None

    def inner_text(self, src: str) -> str:
        return src[self.inner_start : self.inner_end]


def _parse_xml_spans(src: str) -> _XmlElem:
    """Parse well-formed XML, recording exact character spans of every element."""
    if "<!DOCTYPE" in src.upper() or "<!ENTITY" in src.upper():
        raise AracerAmxError("refusing XML containing DOCTYPE or ENTITY")
    n = len(src)
    pos = 0
    stack: list[_XmlElem] = []
    root: _XmlElem | None = None

    while pos < n:
        lt = src.find("<", pos)
        if lt == -1:
            if not stack and src[pos:].strip():
                raise AracerAmxError("unexpected trailing text outside XML root element")
            break
        if not stack and src[pos:lt].strip():
            raise AracerAmxError("unexpected text before/after XML root element")

        if src.startswith("<!--", lt):
            end_c = src.find("-->", lt + 4)
            if end_c == -1:
                raise AracerAmxError("unterminated XML comment")
            pos = end_c + 3
            continue
        if src.startswith("<?", lt):
            end_pi = src.find("?>", lt + 2)
            if end_pi == -1:
                raise AracerAmxError("unterminated XML processing instruction")
            if src[lt + 2 : end_pi].lstrip().lower().startswith("xml-stylesheet"):
                raise AracerAmxError("refusing xml-stylesheet processing instruction")
            pos = end_pi + 2
            continue
        if src.startswith("<![CDATA[", lt):
            raise AracerAmxError("CDATA sections are not supported in aRacer XML")
        if src.startswith("<!", lt):
            raise AracerAmxError("unsupported XML declaration (<!...>)")

        if src.startswith("</", lt):
            m = _TAG_NAME_RE.match(src, lt + 2)
            if not m:
                raise AracerAmxError(f"malformed closing tag at offset {lt}")
            cname = m.group(0)
            gt = src.find(">", m.end())
            if gt == -1 or src[m.end() : gt].strip():
                raise AracerAmxError(f"malformed closing tag </{cname}>")
            if not stack or stack[-1].name != cname:
                raise AracerAmxError(f"mismatched closing tag </{cname}>")
            elem = stack.pop()
            elem.inner_end = lt
            elem.end = gt + 1
            pos = gt + 1
            continue

        m = _TAG_NAME_RE.match(src, lt + 1)
        if not m:
            raise AracerAmxError(f"malformed opening tag at offset {lt}")
        tname = m.group(0)
        apos = m.end()
        attrs: dict[str, str] = {}
        while True:
            am = _ATTR_RE.match(src, apos)
            if not am:
                break
            k = am.group(1)
            v = am.group(2) if am.group(2) is not None else am.group(3)
            if k in attrs:
                raise AracerAmxError(f"duplicate attribute {k!r} on <{tname}>")
            attrs[k] = _xml_unescape(v)
            apos = am.end()
        while apos < n and src[apos] in " \t\r\n":
            apos += 1
        self_closing = False
        if src.startswith("/>", apos):
            self_closing = True
            gt = apos + 1
        elif apos < n and src[apos] == ">":
            gt = apos
        else:
            raise AracerAmxError(f"malformed start tag <{tname}> at offset {lt}")

        elem = _XmlElem(tname, attrs, lt, gt + 1, gt + 1, gt + 1)
        if stack:
            if len(stack) >= MAX_XML_DEPTH:
                raise AracerAmxError("XML nesting exceeds safety limit")
            stack[-1].children.append(elem)
        else:
            if root is not None:
                raise AracerAmxError("multiple root XML elements")
            root = elem
        if not self_closing:
            stack.append(elem)
        pos = gt + 1

    if stack:
        raise AracerAmxError(f"unclosed XML element <{stack[-1].name}>")
    if root is None:
        raise AracerAmxError("empty XML document")
    return root


# ---------------------------------------------------------------------------
# float32-parity scaling (matching XenoBrex Convert.kt / .NET STX)
# ---------------------------------------------------------------------------

def _f32(val: float) -> float:
    return float(struct.unpack("<f", struct.pack("<f", float(val)))[0])


def _round_away_from_zero(val: float, decimals: int) -> float:
    if not math.isfinite(val):
        raise AracerAmxError(f"non-finite numeric value: {val!r}")
    d = Decimal(repr(val))
    quant = Decimal(10) ** (-decimals) if decimals > 0 else Decimal(1)
    return float(d.quantize(quant, rounding=ROUND_HALF_UP))


def raw_to_physical_exact(raw: int, gain: float, offset: float) -> float:
    g = _f32(gain)
    if g == 0.0:
        raise AracerAmxError("cannot scale table with gain == 0")
    return (float(raw) - _f32(offset)) / g


def raw_to_physical(
    raw: int,
    gain: float,
    offset: float,
    *,
    min_val: float,
    max_val: float,
    decimals: int,
) -> float:
    exact = raw_to_physical_exact(raw, gain, offset)
    clamped = max(min_val, min(max_val, exact))
    return _round_away_from_zero(clamped, decimals)


def physical_to_raw(
    physical: float,
    gain: float,
    offset: float,
    *,
    min_val: float,
    max_val: float,
    raw_max: int,
) -> int:
    if not math.isfinite(physical):
        raise AracerAmxError(f"non-finite physical value: {physical!r}")
    clamped = max(min_val, min(max_val, float(physical)))
    # Python's round() uses half-to-even (banker's rounding), matching Kotlin/IEEE-754.
    raw = int(round(clamped * _f32(gain) + _f32(offset)))
    return max(0, min(raw_max, raw))


def is_out_of_range(raw: int, gain: float, offset: float, min_val: float, max_val: float) -> bool:
    g = _f32(gain)
    if g == 0.0:
        return True
    exact = (float(raw) - _f32(offset)) / g
    tol = 0.5 / abs(g) + 1e-12
    return exact < (min_val - tol) or exact > (max_val + tol)


# ---------------------------------------------------------------------------
# Optional user-supplied ControlFile_*.xml and ScaleData.xml
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VersionEntry:
    status: str
    levels: dict[int, int]

    @property
    def enabled(self) -> bool:
        return self.status.lower() == "enable"


@dataclass(frozen=True)
class TableDef:
    name: str
    abs_id: int
    size_x: int
    size_y: int
    cell_bytes: int
    scope: str
    mark: str
    scale_x: str
    scale_y: str
    max_val: float
    min_val: float
    slew: float
    gain: float
    offset: float
    option_bits: str
    unit: str
    group: str
    decimals: int
    versions: dict[int, VersionEntry]

    @property
    def expected_cols(self) -> int:
        return self.size_x if self.size_x > 0 else 1

    @property
    def expected_rows(self) -> int:
        return self.size_y if self.size_y > 0 else 1

    @property
    def raw_max(self) -> int:
        if self.cell_bytes == 2:
            return 65535
        if self.cell_bytes == 4:
            return 4294967295
        return 255

    @property
    def is_eeprom(self) -> bool:
        return self.group.strip().upper() == "EEPROM" or self.scope.strip().upper() == "EEPROM"

    @property
    def is_option_switch(self) -> bool:
        if self.option_bits not in ("", "_"):
            return True
        if self.size_x == 0 and self.size_y == 0 and self.min_val == 0.0 and self.max_val == 1.0:
            return True
        return False

    @property
    def is_emissions_switch(self) -> bool:
        grp = self.group.strip().lower()
        nm = self.name.strip().lower()
        if grp in ("closed_loop_fuel", "o2_cal", "lambda_cal", "diag_cal"):
            if self.is_option_switch or "enable" in nm or "disable" in nm or "switch" in nm:
                return True
        if self.is_option_switch and any(tok in nm for tok in ("o2", "closed_loop", "lambda", "evap", "pair", "sas")):
            return True
        return False

    def level(self, c_version: int, model_id: int) -> int | None:
        ver = self.versions.get(c_version)
        if ver is None or not ver.enabled:
            return None
        return ver.levels.get(model_id)


@dataclass(frozen=True)
class Definitions:
    serial: str
    tables: dict[int, TableDef]


def parse_definitions(xml_text: str, *, id_offset: int = 0) -> Definitions:
    """Parse a decrypted ``ControlFile_*.xml`` (full or compact X2/SXS format)."""
    root = _parse_xml_spans(xml_text)
    serial_el = root.child("ControlFileSerial")
    serial = serial_el.attrs.get("sn", "") if serial_el is not None else ""
    params = root.child("Parameters")
    if params is None:
        raise AracerAmxError("ControlFile XML is missing <Parameters>")
    tables: dict[int, TableDef] = {}
    for tab in params.children:
        if tab.name != "Tab":
            continue
        name = tab.attrs.get("name") or tab.attrs.get("n")
        if not name:
            raise AracerAmxError("ControlFile <Tab> is missing name/n attribute")
        inf = tab.child("Tinf") or tab.child("D")
        if inf is None:
            raise AracerAmxError(f"ControlFile table {name!r} is missing <Tinf>/<D>")
        fields = [part.strip() for part in inf.inner_text(xml_text).split(",")]
        if len(fields) < 25:
            raise AracerAmxError(f"ControlFile table {name!r} has only {len(fields)} fields (need >=25)")
        versions: dict[int, VersionEntry] = {}
        for v in tab.children:
            if v.name == "Ver":
                cv = int(v.attrs["c_version"])
                levels: dict[int, int] = {}
                for m in v.children:
                    if m.name == "Model" and "mid" in m.attrs:
                        try:
                            levels[int(m.attrs["mid"])] = int(m.inner_text(xml_text).strip())
                        except ValueError:
                            continue
                versions[cv] = VersionEntry(v.attrs.get("status", ""), levels)
            elif v.name == "V":
                cv = int(v.attrs["c"])
                levels = {}
                for item in v.inner_text(xml_text).split(","):
                    if "-" not in item:
                        continue
                    mid_s, lv_s = item.split("-", 1)
                    try:
                        levels[int(mid_s.strip())] = int(lv_s.strip())
                    except ValueError:
                        continue
                versions[cv] = VersionEntry(v.attrs.get("st", ""), levels)
        try:
            abs_id = int(fields[0]) + id_offset
            dec_raw = fields[16]
            decimals = 0 if dec_raw in ("", "_") else max(0, min(8, int(dec_raw)))
            tdef = TableDef(
                name=name,
                abs_id=abs_id,
                size_x=int(fields[1]),
                size_y=int(fields[2]),
                cell_bytes=int(fields[3]),
                scope=fields[4],
                mark=fields[5],
                scale_x=fields[6],
                scale_y=fields[7],
                max_val=float(fields[8]),
                min_val=float(fields[9]),
                slew=float(fields[10]),
                gain=_f32(float(fields[11])),
                offset=_f32(float(fields[12])),
                option_bits=fields[13],
                unit="" if fields[14] == "_" else fields[14],
                group=fields[15],
                decimals=decimals,
                versions=versions,
            )
        except (ValueError, OverflowError) as exc:
            raise AracerAmxError(f"invalid numeric field in ControlFile table {name!r}: {exc}") from exc
        tables[abs_id] = tdef
    return Definitions(serial=serial, tables=tables)


def parse_scale_data(xml_text: str) -> dict[str, tuple[float, ...]]:
    """Parse a decrypted ``ScaleData.xml`` into ``{scale_key: (values...)}``."""
    root = _parse_xml_spans(xml_text)
    if root.name != "TableScale":
        raise AracerAmxError(f"ScaleData XML root must be <TableScale>, got <{root.name}>")
    scales: dict[str, tuple[float, ...]] = {}
    for group_el in root.children:
        if group_el.name == "Version":
            continue
        for sc in group_el.children:
            if sc.name != "scale":
                continue
            key = sc.inner_text(xml_text).strip()
            val_attr = sc.attrs.get("value", "")
            if not key or not val_attr.strip():
                continue
            try:
                vals = tuple(float(tok.strip()) for tok in val_attr.split(",") if tok.strip())
            except ValueError as exc:
                raise AracerAmxError(f"invalid scale {key!r}: {exc}") from exc
            scales[key] = vals
    return scales


# ---------------------------------------------------------------------------
# TuneFile model & span-preserving parser
# ---------------------------------------------------------------------------

@dataclass
class RawTable:
    name: str
    abs_id: int
    rows: list[list[int]]
    inner_start: int
    inner_end: int
    attached: bool
    has_trailing_comma: bool
    leading_ws: str
    trailing_ws: str

    @property
    def num_rows(self) -> int:
        return len(self.rows)

    @property
    def num_cols(self) -> int:
        return len(self.rows[0]) if self.rows else 0

    @property
    def cell_count(self) -> int:
        return sum(len(r) for r in self.rows)


@dataclass(frozen=True)
class SymguAttachment:
    c_version: int
    location: str
    visible: str
    battery_visible: str
    id_offset: int
    table_count: int


@dataclass
class TuneFile:
    source_xml: str
    line_ending: str
    was_encrypted: bool
    had_bom: bool
    map_type: str
    v_code: int
    c_code: int
    a_code: int
    table_id: str
    last_save_time: str
    last_save_span: tuple[int, int] | None
    car_note: str
    io_config: str
    tables: dict[int, RawTable]
    duplicate_ids: list[int]
    symgu: SymguAttachment | None
    camshaft: dict[str, str] | None

    @property
    def platform(self) -> PlatformSpec | None:
        return _PLATFORM_BY_MAP_TYPE.get(self.map_type)

    @property
    def _table_id_parts(self) -> list[int]:
        out: list[int] = []
        for part in self.table_id.split("_"):
            try:
                out.append(int(part.strip()))
            except ValueError:
                out.append(0)
        return out

    @property
    def model_id(self) -> int:
        parts = self._table_id_parts
        return (parts[2] if len(parts) > 2 else 0) & 0x7F

    @property
    def is_300kpa(self) -> bool:
        parts = self._table_id_parts
        return bool((parts[2] if len(parts) > 2 else 0) & 0x80)


def _detect_line_ending(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _parse_table_body(inner: str, name: str, running_cells: int) -> tuple[list[list[int]], bool, str, str]:
    rows: list[list[int]] = []
    has_trailing_comma = False
    lead_m = re.match(r"^[ \t\r\n]*", inner)
    trail_m = re.search(r"[ \t\r\n]*$", inner)
    leading_ws = lead_m.group(0) if lead_m else ""
    trailing_ws = trail_m.group(0) if trail_m else ""

    for line in inner.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.endswith(","):
            has_trailing_comma = True
            s = s[:-1]
        if not s:
            continue
        row: list[int] = []
        for tok in s.split(","):
            t = tok.strip()
            if not t:
                continue
            try:
                val = int(t, 10)
            except ValueError as exc:
                raise AracerAmxError(f"table {name!r} contains non-integer token {t!r}") from exc
            if val < 0:
                raise AracerAmxError(f"table {name!r} contains negative raw value {val}")
            row.append(val)
        running_cells += len(row)
        if running_cells > MAX_CELLS:
            raise AracerAmxError(f"tune exceeds MAX_CELLS ({MAX_CELLS}) safety limit")
        rows.append(row)
    return rows, has_trailing_comma, leading_ws, trailing_ws


def _collect_tables(
    container: _XmlElem,
    src: str,
    *,
    id_offset: int,
    attached: bool,
    tables: dict[int, RawTable],
    duplicates: list[int],
    total_cells: list[int],
) -> int:
    count = 0
    for ch in container.children:
        if ch.name != "Table":
            continue
        tname = ch.attrs.get("name", "")
        id_str = ch.attrs.get("absid")
        if id_str is None:
            raise AracerAmxError(f"<Table name={tname!r}> is missing absid attribute")
        try:
            abs_id = int(id_str) + id_offset
        except ValueError as exc:
            raise AracerAmxError(f"<Table name={tname!r}> has invalid absid {id_str!r}") from exc
        if abs_id in tables:
            duplicates.append(abs_id)
            continue
        inner = ch.inner_text(src)
        rows, trailing_comma, lead_ws, trail_ws = _parse_table_body(inner, tname or str(abs_id), total_cells[0])
        total_cells[0] += sum(len(r) for r in rows)
        tables[abs_id] = RawTable(
            name=tname,
            abs_id=abs_id,
            rows=rows,
            inner_start=ch.inner_start,
            inner_end=ch.inner_end,
            attached=attached,
            has_trailing_comma=trailing_comma,
            leading_ws=lead_ws,
            trailing_ws=trail_ws,
        )
        count += 1
    return count


def parse_tune(
    raw: bytes,
    *,
    key1: bytes | str | None = None,
    key2: bytes | str | None = None,
) -> TuneFile:
    """Decode and parse a plaintext or encrypted aRacer ``<AMC_File>`` tune."""
    xml_text, was_encrypted, had_bom = decode_container(raw, key1=key1, key2=key2)
    root = _parse_xml_spans(xml_text)
    if root.name != "AMC_File":
        raise AracerAmxError(f"not an aRacer tune file: root element is <{root.name}>")

    def req_text(tag: str) -> str:
        el = root.child(tag)
        if el is None:
            raise AracerAmxError(f"tune file is missing <{tag}>")
        return el.inner_text(xml_text).strip()

    map_type = req_text("MAP_Type")
    if map_type not in _PLATFORM_BY_MAP_TYPE:
        raise AracerAmxError(
            f"unsupported MAP_Type {map_type!r}; supported: {sorted(_PLATFORM_BY_MAP_TYPE)}"
        )
    try:
        v_code = int(req_text("V_Code"))
        c_code = int(req_text("C_Code"))
        a_code = int(req_text("A_Code"))
    except ValueError as exc:
        raise AracerAmxError(f"invalid V_Code/C_Code/A_Code header integer: {exc}") from exc

    table_id = req_text("Table_ID")
    lst_el = root.child("LastSaveTime")
    last_save_time = lst_el.inner_text(xml_text).strip() if lst_el is not None else ""
    last_save_span = (lst_el.inner_start, lst_el.inner_end) if lst_el is not None else None
    note_el = root.child("CarNote")
    car_note = _xml_unescape(note_el.inner_text(xml_text).strip()) if note_el is not None else ""
    io_el = root.child("IO_Config")
    io_config = io_el.inner_text(xml_text).strip() if io_el is not None else ""

    tv_el = root.child("TableValue")
    if tv_el is None:
        raise AracerAmxError("tune file is missing <TableValue>")

    tables: dict[int, RawTable] = {}
    duplicates: list[int] = []
    total_cells = [0]
    _collect_tables(tv_el, xml_text, id_offset=0, attached=False, tables=tables, duplicates=duplicates, total_cells=total_cells)

    symgu: SymguAttachment | None = None
    for parent_tag, loc in (("AccessoryInfo", "AccessoryInfo/SYMGU"), ("Attachment", "Attachment/SYMGU")):
        pel = root.child(parent_tag)
        sel = pel.child("SYMGU") if pel is not None else None
        if sel is not None:
            c_el = sel.child("C_Code")
            cver_str = sel.attrs.get("c_version") or sel.attrs.get("C_Code") or (
                c_el.inner_text(xml_text).strip() if c_el is not None else "1"
            )
            try:
                cver = int(cver_str)
            except ValueError:
                cver = 1
            id_off = SYMGU_ID_OFFSET if (parent_tag == "AccessoryInfo" or cver >= 2) else 0
            stv = sel.child("TableValue") or sel
            tcount = _collect_tables(
                stv, xml_text, id_offset=id_off, attached=True, tables=tables, duplicates=duplicates, total_cells=total_cells
            )
            symgu = SymguAttachment(
                c_version=cver,
                location=loc,
                visible=sel.attrs.get("visible", ""),
                battery_visible=sel.attrs.get("battery_visible", ""),
                id_offset=id_off,
                table_count=tcount,
            )
            break

    cam_el = root.child("CAMSHAFT")
    camshaft = dict(cam_el.attrs) if cam_el is not None else None

    return TuneFile(
        source_xml=xml_text,
        line_ending=_detect_line_ending(xml_text),
        was_encrypted=was_encrypted,
        had_bom=had_bom,
        map_type=map_type,
        v_code=v_code,
        c_code=c_code,
        a_code=a_code,
        table_id=table_id,
        last_save_time=last_save_time,
        last_save_span=last_save_span,
        car_note=car_note,
        io_config=io_config,
        tables=tables,
        duplicate_ids=duplicates,
        symgu=symgu,
        camshaft=camshaft,
    )


# ---------------------------------------------------------------------------
# Axis resolution & consistency checks
# ---------------------------------------------------------------------------

def _resolve_axis(
    scale_spec: str,
    expected_len: int,
    tune: TuneFile,
    defs: Definitions | None,
    scales: dict[str, tuple[float, ...]] | None,
) -> dict[str, Any] | None:
    if not scale_spec or scale_spec in ("0", "_"):
        return None
    dm = _DYNA_AXIS_RE.match(scale_spec)
    if dm:
        ref_id = int(dm.group(1))
        label = dm.group(2) or ""
        rt = tune.tables.get(ref_id)
        if rt is None:
            return {"kind": "dynamic", "spec": scale_spec, "abs_id": ref_id, "missing": True}
        flat = [v for row in rt.rows for v in row]
        tdef = defs.tables.get(ref_id) if defs else None
        vals: list[float] = []
        for raw_v in flat:
            if tdef is not None and tdef.gain != 0.0:
                pv = raw_to_physical(
                    raw_v, tdef.gain, tdef.offset,
                    min_val=tdef.min_val, max_val=tdef.max_val, decimals=tdef.decimals,
                )
            else:
                pv = float(raw_v)
            # XenoBrex Tune.kt: truncate dynamic axis before first decrease.
            if vals and pv < vals[-1]:
                break
            vals.append(pv)
        return {
            "kind": "dynamic",
            "spec": scale_spec,
            "abs_id": ref_id,
            "label": label,
            "values": vals[:expected_len] if len(vals) > expected_len else vals,
            "raw_count": len(flat),
            "truncated_monotonic": len(vals) < len(flat),
        }
    if scales is None:
        return {"kind": "fixed", "spec": scale_spec, "missing": True, "reason": "no ScaleData.xml provided"}
    vals_t = scales.get(scale_spec)
    if vals_t is None:
        return {"kind": "fixed", "spec": scale_spec, "missing": True}
    return {
        "kind": "fixed",
        "spec": scale_spec,
        "values": list(vals_t),
        "length_matches": len(vals_t) == expected_len,
    }


def verify_tune(
    raw: bytes,
    *,
    key1: bytes | str | None = None,
    key2: bytes | str | None = None,
    definitions: Definitions | None = None,
    scales: dict[str, tuple[float, ...]] | None = None,
) -> dict[str, Any]:
    """Verify structural integrity (and optional ControlFile/ScaleData consistency)."""
    sha = hashlib.sha256(raw).hexdigest()
    try:
        tune = parse_tune(raw, key1=key1, key2=key2)
    except AracerAmxError as exc:
        return {
            "ok": False,
            "editable": False,
            "size": len(raw),
            "sha256": sha,
            "encrypted": not _looks_like_xml(raw),
            "errors": [str(exc)],
            "warnings": [],
        }

    errors: list[str] = []
    warnings: list[str] = []
    if tune.duplicate_ids:
        warnings.append(f"duplicate table absids ignored (kept first): {tune.duplicate_ids[:16]}")
    if tune.platform and not tune.platform.standard_container_key and tune.was_encrypted:
        warnings.append("UMA_M9 uses a non-standard container key")

    # Check rectangularity of each table
    ragged = [t.abs_id for t in tune.tables.values() if len({len(r) for r in t.rows}) > 1]
    if ragged:
        errors.append(f"non-rectangular table rows for absids: {ragged[:16]}")

    def_check: dict[str, Any] | None = None
    if definitions is not None:
        unknown: list[int] = []
        missing: list[int] = []
        name_differs: list[dict[str, Any]] = []
        eeprom_ids: list[int] = []
        size_mismatch: list[dict[str, Any]] = []
        raw_over_cell: list[dict[str, Any]] = []
        gain_zero: list[int] = []
        axis_missing: list[dict[str, Any]] = []
        cells_checked = 0
        cells_oor = 0
        cells_non_rev = 0

        for abs_id, rt in tune.tables.items():
            td = definitions.tables.get(abs_id)
            if td is None:
                unknown.append(abs_id)
                continue
            if td.name != rt.name:
                name_differs.append({"abs_id": abs_id, "tune": rt.name, "def": td.name})
            if td.is_eeprom:
                eeprom_ids.append(abs_id)
            if rt.num_rows != td.expected_rows or rt.num_cols != td.expected_cols:
                size_mismatch.append({
                    "abs_id": abs_id,
                    "name": td.name,
                    "tune": [rt.num_rows, rt.num_cols],
                    "def": [td.expected_rows, td.expected_cols],
                })
            rmax = td.raw_max
            over = 0
            for row in rt.rows:
                for v in row:
                    cells_checked += 1
                    if v > rmax:
                        over += 1
                    if td.gain != 0.0:
                        if is_out_of_range(v, td.gain, td.offset, td.min_val, td.max_val):
                            cells_oor += 1
                        else:
                            p = raw_to_physical(
                                v, td.gain, td.offset,
                                min_val=td.min_val, max_val=td.max_val, decimals=td.decimals,
                            )
                            if physical_to_raw(
                                p, td.gain, td.offset,
                                min_val=td.min_val, max_val=td.max_val, raw_max=rmax,
                            ) != v:
                                cells_non_rev += 1
            if over:
                raw_over_cell.append({"abs_id": abs_id, "name": td.name, "count": over, "raw_max": rmax})
            if td.gain == 0.0:
                gain_zero.append(abs_id)
            for axis_label, spec_s, exp_n in (
                ("x", td.scale_x, td.expected_cols),
                ("y", td.scale_y, td.expected_rows),
            ):
                ax = _resolve_axis(spec_s, exp_n, tune, definitions, scales)
                if ax is not None and ax.get("missing") and (ax["kind"] == "dynamic" or scales is not None):
                    axis_missing.append({"abs_id": abs_id, "axis": axis_label, "spec": spec_s})

        for abs_id, td in definitions.tables.items():
            if abs_id not in tune.tables and td.level(tune.c_code, tune.model_id) is not None:
                missing.append(abs_id)

        if raw_over_cell:
            errors.append(f"{len(raw_over_cell)} table(s) contain raw values exceeding cell width")
        if size_mismatch:
            warnings.append(f"{len(size_mismatch)} table(s) differ in dimensions from ControlFile")
        def_check = {
            "control_file_serial": definitions.serial,
            "tables_checked": len(tune.tables) - len(unknown),
            "cells_checked": cells_checked,
            "unknown_tables": unknown,
            "missing_tables": missing,
            "name_differs": name_differs,
            "eeprom_tables": eeprom_ids,
            "size_mismatch": size_mismatch,
            "raw_over_cell": raw_over_cell,
            "gain_zero_tables": gain_zero,
            "axis_missing": axis_missing,
            "cells_out_of_range": cells_oor,
            "cells_not_reversible": cells_non_rev,
        }

    ok = not errors
    return {
        "ok": ok,
        "editable": ok,
        "size": len(raw),
        "sha256": sha,
        "encrypted": tune.was_encrypted,
        "map_type": tune.map_type,
        "platform": tune.platform.code if tune.platform else None,
        "platform_label": tune.platform.label if tune.platform else None,
        "v_code": tune.v_code,
        "c_code": tune.c_code,
        "a_code": tune.a_code,
        "table_id": tune.table_id,
        "model_id": tune.model_id,
        "is_300kpa": tune.is_300kpa,
        "table_count": len(tune.tables),
        "total_cells": sum(t.cell_count for t in tune.tables.values()),
        "duplicate_ids": tune.duplicate_ids,
        "has_symgu": tune.symgu is not None,
        "has_camshaft": tune.camshaft is not None,
        "definition_check": def_check,
        "errors": errors,
        "warnings": warnings,
    }


def _find_table(tune: TuneFile, selector: str | int) -> RawTable:
    if isinstance(selector, int) and not isinstance(selector, bool):
        rt = tune.tables.get(selector)
        if rt is None:
            raise AracerAmxError(f"unknown table absid {selector}")
        return rt
    if isinstance(selector, str):
        if selector.isdigit():
            rt = tune.tables.get(int(selector))
            if rt is not None:
                return rt
        matches = [t for t in tune.tables.values() if t.name == selector]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise AracerAmxError(
                f"ambiguous table name {selector!r}; select by absid {[m.abs_id for m in matches]}"
            )
    raise AracerAmxError(f"unknown table {selector!r}")


def inspect_tune(
    raw: bytes,
    path: str,
    *,
    table: str | int | None = None,
    key1: bytes | str | None = None,
    key2: bytes | str | None = None,
    definitions: Definitions | None = None,
    scales: dict[str, tuple[float, ...]] | None = None,
) -> dict[str, Any]:
    """Return read-only metadata, table inventory, and optional full grid for one table."""
    rep = verify_tune(raw, key1=key1, key2=key2, definitions=definitions, scales=scales)
    if not rep["ok"]:
        raise AracerAmxError("; ".join(rep["errors"]))
    tune = parse_tune(raw, key1=key1, key2=key2)
    selected = _find_table(tune, table) if table is not None else None

    tables_out: list[dict[str, Any]] = []
    for rt in tune.tables.values():
        flat = [v for r in rt.rows for v in r]
        td = definitions.tables.get(rt.abs_id) if definitions else None
        entry: dict[str, Any] = {
            "abs_id": rt.abs_id,
            "name": rt.name,
            "rows": rt.num_rows,
            "cols": rt.num_cols,
            "attached": rt.attached,
            "raw_range": [min(flat), max(flat)] if flat else None,
        }
        if td is not None:
            entry.update({
                "group": td.group,
                "unit": td.unit,
                "cell_bytes": td.cell_bytes,
                "min": td.min_val,
                "max": td.max_val,
                "gain": td.gain,
                "offset": td.offset,
                "decimals": td.decimals,
                "eeprom_read_only": td.is_eeprom,
                "option_switch": td.is_option_switch,
                "emissions_switch_blocked": td.is_emissions_switch,
                "visible_level": td.level(tune.c_code, tune.model_id),
            })
        if selected is not None and rt.abs_id == selected.abs_id:
            entry["raw_grid"] = [list(r) for r in rt.rows]
            if td is not None and td.gain != 0.0:
                entry["physical_grid"] = [
                    [
                        raw_to_physical(
                            v, td.gain, td.offset,
                            min_val=td.min_val, max_val=td.max_val, decimals=td.decimals,
                        )
                        for v in r
                    ]
                    for r in rt.rows
                ]
                entry["x_axis"] = _resolve_axis(td.scale_x, td.expected_cols, tune, definitions, scales)
                entry["y_axis"] = _resolve_axis(td.scale_y, td.expected_rows, tune, definitions, scales)
        tables_out.append(entry)

    return {
        "writes_file": False,
        "path": path,
        "verification": rep,
        "header": {
            "map_type": tune.map_type,
            "v_code": tune.v_code,
            "c_code": tune.c_code,
            "a_code": tune.a_code,
            "table_id": tune.table_id,
            "model_id": tune.model_id,
            "is_300kpa": tune.is_300kpa,
            "last_save_time": tune.last_save_time,
            "car_note": tune.car_note,
            "io_config": tune.io_config,
            "symgu": (
                {
                    "c_version": tune.symgu.c_version,
                    "location": tune.symgu.location,
                    "id_offset": tune.symgu.id_offset,
                    "table_count": tune.symgu.table_count,
                }
                if tune.symgu
                else None
            ),
            "camshaft": tune.camshaft,
        },
        "tables": tables_out,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
    }


def format_report(info: dict[str, Any]) -> str:
    """Format a compact human-readable summary for ``aracer-amx inspect --text``."""
    v = info["verification"]
    h = info["header"]
    enc = "encrypted AES-128-CBC" if v["encrypted"] else "plaintext XML"
    lines = [
        f"aRacer {v['platform']} ({h['map_type']}, {v['platform_label']})",
        f"  path: {info['path']}  size: {v['size']} B  format: {enc}  sha256: {v['sha256']}",
        f"  V={h['v_code']} C={h['c_code']} A={h['a_code']} Table_ID={h['table_id']} "
        f"(model={h['model_id']}, 300kPa={h['is_300kpa']})  saved={h['last_save_time']}",
        f"  tables: {v['table_count']}  cells: {v['total_cells']}  "
        f"symgu={v['has_symgu']}  camshaft={v['has_camshaft']}",
    ]
    if h["car_note"]:
        lines.append(f"  note: {h['car_note']}")
    for t in info["tables"]:
        rr = f"{t['raw_range'][0]}..{t['raw_range'][1]}" if t["raw_range"] else "empty"
        extra = ""
        if "group" in t:
            extra = f"  [{t['group']}] {t['unit']} ({t['min']}..{t['max']})"
            if t["eeprom_read_only"]:
                extra += " [EEPROM RO]"
            if t["emissions_switch_blocked"]:
                extra += " [BLOCKED SWITCH]"
        lines.append(f"  - #{t['abs_id']:<4d} {t['name']:<28s} {t['rows']}x{t['cols']:<3d} raw={rr}{extra}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Surgical span-preserving bounded editing
# ---------------------------------------------------------------------------

def _format_table_inner(rt: RawTable, rows: list[list[int]], nl: str) -> str:
    body_lines = []
    suffix = "," if rt.has_trailing_comma else ""
    for row in rows:
        body_lines.append(",".join(str(v) for v in row) + suffix)
    return rt.leading_ws + nl.join(body_lines) + rt.trailing_ws


@dataclass(frozen=True)
class EditResult:
    output_bytes: bytes
    source_sha256: str
    output_sha256: str
    map_type: str
    platform: str
    table_id: str
    encrypted: bool
    changed_tables: int
    changed_cells: int
    changed_bytes: int
    applied_edits: tuple[dict[str, Any], ...]
    byte_identical_to_source: bool

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "map_type": self.map_type,
            "platform": self.platform,
            "table_id": self.table_id,
            "encrypted": self.encrypted,
            "changed_tables": self.changed_tables,
            "changed_cells": self.changed_cells,
            "changed_bytes": self.changed_bytes,
            "applied_edits": list(self.applied_edits),
            "byte_identical_to_source": self.byte_identical_to_source,
            "flash_ready": False,
            "hardware_tested": False,
        }


def _raw_to_val(rt_raw: int, td: TableDef | None) -> float:
    if td is None or td.gain == 0.0:
        return float(rt_raw)
    return raw_to_physical_exact(rt_raw, td.gain, td.offset)


def apply_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    key1: bytes | str | None = None,
    key2: bytes | str | None = None,
    definitions: Definitions | None = None,
    last_save_time: str | None = None,
) -> EditResult:
    """Apply bounded edits to an aRacer tune, preserving all untouched XML spans."""
    if not isinstance(edits, list):
        raise AracerAmxError("edits must be a list")
    src_sha = hashlib.sha256(raw).hexdigest()
    if expected_source_sha256 is not None and src_sha != expected_source_sha256.strip().lower():
        raise AracerAmxError(
            f"source SHA-256 mismatch: expected {expected_source_sha256}, got {src_sha}"
        )
    if last_save_time is not None:
        if not isinstance(last_save_time, str) or not _LAST_SAVE_RE.match(last_save_time):
            raise AracerAmxError("last_save_time must match 'YYYY-MM-DD HH:MM:SS'")

    rep = verify_tune(raw, key1=key1, key2=key2, definitions=definitions)
    if not rep["ok"]:
        raise AracerAmxError("tune verification failed: " + "; ".join(rep["errors"]))
    tune = parse_tune(raw, key1=key1, key2=key2)
    assert tune.platform is not None

    edited_rows: dict[int, list[list[int]]] = {}
    touched_tables: set[int] = set()
    touched_cells: set[tuple[int, int, int]] = set()
    applied: list[dict[str, Any]] = []

    def get_grid(rt: RawTable) -> list[list[int]]:
        if rt.abs_id not in edited_rows:
            edited_rows[rt.abs_id] = [list(r) for r in rt.rows]
        return edited_rows[rt.abs_id]

    for idx, edit in enumerate(edits):
        if not isinstance(edit, dict):
            raise AracerAmxError(f"edit[{idx}] must be an object")
        kind = edit.get("kind")
        sel = edit.get("table")
        if sel is None or isinstance(sel, bool) or not isinstance(sel, (str, int)):
            raise AracerAmxError(f"edit[{idx}]: table must be a name or absid integer")
        rt = _find_table(tune, sel)
        td = definitions.tables.get(rt.abs_id) if definitions else None
        raw_max = td.raw_max if td is not None else 4294967295

        if td is not None:
            if td.is_eeprom:
                raise AracerAmxError(f"edit[{idx}]: table {td.name!r} is EEPROM (read-only)")
            if td.is_emissions_switch:
                raise AracerAmxError(
                    f"edit[{idx}]: refusing to modify emissions/closed-loop switch {td.name!r}"
                )
        elif any(tok in rt.name.lower() for tok in ("o2_enable", "o2_disable", "o2_sw", "closed_loop_en", "lambda_en", "evap_en", "pair_en")):
            raise AracerAmxError(f"edit[{idx}]: refusing to modify emissions/closed-loop switch {rt.name!r}")

        if kind == "scale":
            if td is not None and td.is_option_switch:
                raise AracerAmxError(f"edit[{idx}]: scale is not permitted on option/switch table {td.name!r}")
            if td is not None and td.gain == 0.0:
                raise AracerAmxError(f"edit[{idx}]: cannot scale table {td.name!r} with gain == 0")
            if rt.abs_id in touched_tables or any(c[0] == rt.abs_id for c in touched_cells):
                raise AracerAmxError(f"edit[{idx}]: conflicting edits on table {rt.name!r}")
            pct = edit.get("pct")
            if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not math.isfinite(pct):
                raise AracerAmxError(f"edit[{idx}]: pct must be a finite number")
            if abs(pct) > SCALE_PCT_MAX:
                raise AracerAmxError(f"edit[{idx}]: pct {pct} exceeds +-{SCALE_PCT_MAX}%")
            factor = 1.0 + float(pct) / 100.0
            grid = get_grid(rt)
            for r in range(rt.num_rows):
                for c in range(rt.num_cols):
                    old_raw = grid[r][c]
                    if td is not None:
                        new_p = raw_to_physical_exact(old_raw, td.gain, td.offset) * factor
                        grid[r][c] = physical_to_raw(
                            new_p, td.gain, td.offset,
                            min_val=td.min_val, max_val=td.max_val, raw_max=raw_max,
                        )
                    else:
                        grid[r][c] = max(0, min(raw_max, int(round(old_raw * factor))))
            touched_tables.add(rt.abs_id)
            applied.append({"kind": "scale", "table": rt.name, "abs_id": rt.abs_id, "pct": float(pct)})

        elif kind == "offset":
            if td is not None and td.is_option_switch:
                raise AracerAmxError(f"edit[{idx}]: offset is not permitted on option/switch table {td.name!r}")
            if rt.abs_id in touched_tables or any(c[0] == rt.abs_id for c in touched_cells):
                raise AracerAmxError(f"edit[{idx}]: conflicting edits on table {rt.name!r}")
            if "delta_raw" in edit and "delta" in edit:
                raise AracerAmxError(f"edit[{idx}]: specify either delta or delta_raw, not both")
            grid = get_grid(rt)
            if "delta_raw" in edit:
                dr = edit["delta_raw"]
                if isinstance(dr, bool) or not isinstance(dr, int):
                    raise AracerAmxError(f"edit[{idx}]: delta_raw must be an integer")
                if abs(dr) > RAW_OFFSET_MAX_DEFAULT:
                    raise AracerAmxError(f"edit[{idx}]: delta_raw {dr} exceeds +-{RAW_OFFSET_MAX_DEFAULT}")
                for r in range(rt.num_rows):
                    for c in range(rt.num_cols):
                        nv = max(0, min(raw_max, grid[r][c] + dr))
                        if td is not None and td.gain != 0.0 and is_out_of_range(nv, td.gain, td.offset, td.min_val, td.max_val):
                            nv = physical_to_raw(
                                _raw_to_val(nv, td), td.gain, td.offset,
                                min_val=td.min_val, max_val=td.max_val, raw_max=raw_max,
                            )
                        grid[r][c] = nv
                applied.append({"kind": "offset", "table": rt.name, "abs_id": rt.abs_id, "delta_raw": dr})
            else:
                if td is None:
                    raise AracerAmxError(f"edit[{idx}]: physical 'delta' requires a ControlFile (or pass 'delta_raw')")
                if td.gain == 0.0:
                    raise AracerAmxError(f"edit[{idx}]: cannot offset table {td.name!r} with gain == 0")
                dp = edit.get("delta")
                if isinstance(dp, bool) or not isinstance(dp, (int, float)) or not math.isfinite(dp):
                    raise AracerAmxError(f"edit[{idx}]: delta must be a finite number")
                span = abs(td.max_val - td.min_val)
                if span > 0 and abs(dp) > span:
                    raise AracerAmxError(f"edit[{idx}]: delta {dp} exceeds table range {span}")
                for r in range(rt.num_rows):
                    for c in range(rt.num_cols):
                        new_p = raw_to_physical_exact(grid[r][c], td.gain, td.offset) + float(dp)
                        grid[r][c] = physical_to_raw(
                            new_p, td.gain, td.offset,
                            min_val=td.min_val, max_val=td.max_val, raw_max=raw_max,
                        )
                applied.append({"kind": "offset", "table": rt.name, "abs_id": rt.abs_id, "delta": float(dp)})
            touched_tables.add(rt.abs_id)

        elif kind == "cell":
            if rt.abs_id in touched_tables:
                raise AracerAmxError(f"edit[{idx}]: conflicting edits on table {rt.name!r}")
            r = edit.get("row", 0)
            c = edit.get("col", 0)
            if isinstance(r, bool) or isinstance(c, bool) or not isinstance(r, int) or not isinstance(c, int):
                raise AracerAmxError(f"edit[{idx}]: row and col must be integers")
            if not (0 <= r < rt.num_rows and 0 <= c < rt.num_cols):
                raise AracerAmxError(f"edit[{idx}]: ({r}, {c}) out of range for {rt.num_rows}x{rt.num_cols}")
            if (rt.abs_id, r, c) in touched_cells:
                raise AracerAmxError(f"edit[{idx}]: duplicate cell edit ({r}, {c}) on {rt.name!r}")
            if "raw" in edit and "value" in edit:
                raise AracerAmxError(f"edit[{idx}]: specify either raw or value, not both")
            grid = get_grid(rt)
            if "raw" in edit:
                nv = edit["raw"]
                if isinstance(nv, bool) or not isinstance(nv, int) or nv < 0 or nv > raw_max:
                    raise AracerAmxError(f"edit[{idx}]: raw must be an integer in 0..{raw_max}")
                if td is not None and td.gain != 0.0 and is_out_of_range(nv, td.gain, td.offset, td.min_val, td.max_val):
                    raise AracerAmxError(
                        f"edit[{idx}]: raw {nv} is outside ControlFile bounds [{td.min_val}, {td.max_val}]"
                    )
                grid[r][c] = nv
                applied.append({"kind": "cell", "table": rt.name, "abs_id": rt.abs_id, "row": r, "col": c, "raw": nv})
            else:
                if td is None:
                    raise AracerAmxError(f"edit[{idx}]: physical 'value' requires a ControlFile (or pass 'raw')")
                if td.gain == 0.0:
                    raise AracerAmxError(f"edit[{idx}]: cannot convert physical value for {td.name!r} (gain == 0)")
                pv = edit.get("value")
                if isinstance(pv, bool) or not isinstance(pv, (int, float)) or not math.isfinite(pv):
                    raise AracerAmxError(f"edit[{idx}]: value must be a finite number")
                if pv < td.min_val or pv > td.max_val:
                    raise AracerAmxError(
                        f"edit[{idx}]: value {pv} outside ControlFile bounds [{td.min_val}, {td.max_val}]"
                    )
                nv = physical_to_raw(
                    float(pv), td.gain, td.offset,
                    min_val=td.min_val, max_val=td.max_val, raw_max=raw_max,
                )
                grid[r][c] = nv
                applied.append({
                    "kind": "cell", "table": rt.name, "abs_id": rt.abs_id,
                    "row": r, "col": c, "value": float(pv), "raw": nv,
                })
            touched_cells.add((rt.abs_id, r, c))

        else:
            raise AracerAmxError(f"edit[{idx}]: unsupported kind {kind!r} (expected scale, offset, or cell)")

    # Surgical reverse-offset span replacement: untouched tables stay byte-identical.
    replacements: list[tuple[int, int, str]] = []
    changed_tables = 0
    changed_cells = 0
    for abs_id, new_grid in edited_rows.items():
        rt = tune.tables[abs_id]
        if new_grid == rt.rows:
            continue
        changed_tables += 1
        changed_cells += sum(
            1 for r in range(rt.num_rows) for c in range(rt.num_cols) if new_grid[r][c] != rt.rows[r][c]
        )
        replacements.append((rt.inner_start, rt.inner_end, _format_table_inner(rt, new_grid, tune.line_ending)))

    if last_save_time is not None and tune.last_save_span is not None and last_save_time != tune.last_save_time:
        replacements.append((tune.last_save_span[0], tune.last_save_span[1], _xml_escape(last_save_time)))

    out_xml = tune.source_xml
    for start, end, repl in sorted(replacements, key=lambda x: x[0], reverse=True):
        out_xml = out_xml[:start] + repl + out_xml[end:]

    out_bytes = encode_container(
        out_xml, encrypt=tune.was_encrypted, key1=key1, key2=key2, had_bom=tune.had_bom
    )
    out_sha = hashlib.sha256(out_bytes).hexdigest()
    if out_bytes == raw:
        changed_bytes = 0
    else:
        changed_bytes = sum(1 for a, b in zip(raw, out_bytes) if a != b) + abs(len(raw) - len(out_bytes))

    return EditResult(
        output_bytes=out_bytes,
        source_sha256=src_sha,
        output_sha256=out_sha,
        map_type=tune.map_type,
        platform=tune.platform.code,
        table_id=tune.table_id,
        encrypted=tune.was_encrypted,
        changed_tables=changed_tables,
        changed_cells=changed_cells,
        changed_bytes=changed_bytes,
        applied_edits=tuple(applied),
        byte_identical_to_source=(out_bytes == raw),
    )


# ---------------------------------------------------------------------------
# Diff helper
# ---------------------------------------------------------------------------

def diff_tunes(
    raw_a: bytes,
    raw_b: bytes,
    *,
    key1: bytes | str | None = None,
    key2: bytes | str | None = None,
    definitions: Definitions | None = None,
    max_sample_cells: int = 16,
) -> dict[str, Any]:
    """Compare two aRacer tunes (headers and per-table raw cell deltas)."""
    ta = parse_tune(raw_a, key1=key1, key2=key2)
    tb = parse_tune(raw_b, key1=key1, key2=key2)
    header_diffs: dict[str, dict[str, Any]] = {}
    for field_name in ("map_type", "v_code", "c_code", "a_code", "table_id", "last_save_time", "car_note", "io_config"):
        va, vb = getattr(ta, field_name), getattr(tb, field_name)
        if va != vb:
            header_diffs[field_name] = {"a": va, "b": vb}

    only_a = sorted(set(ta.tables) - set(tb.tables))
    only_b = sorted(set(tb.tables) - set(ta.tables))
    changed: list[dict[str, Any]] = []
    for abs_id in sorted(set(ta.tables) & set(tb.tables)):
        ra, rb = ta.tables[abs_id], tb.tables[abs_id]
        if ra.rows == rb.rows and ra.name == rb.name:
            continue
        td = definitions.tables.get(abs_id) if definitions else None
        if ra.num_rows != rb.num_rows or ra.num_cols != rb.num_cols:
            changed.append({
                "abs_id": abs_id,
                "name": rb.name or ra.name,
                "group": td.group if td else None,
                "shape_changed": {"a": [ra.num_rows, ra.num_cols], "b": [rb.num_rows, rb.num_cols]},
            })
            continue
        samples: list[dict[str, Any]] = []
        n_diff = 0
        for r in range(ra.num_rows):
            for c in range(ra.num_cols):
                if ra.rows[r][c] != rb.rows[r][c]:
                    n_diff += 1
                    if len(samples) < max_sample_cells:
                        samples.append({"row": r, "col": c, "a": ra.rows[r][c], "b": rb.rows[r][c]})
        changed.append({
            "abs_id": abs_id,
            "name": rb.name or ra.name,
            "group": td.group if td else None,
            "name_changed": {"a": ra.name, "b": rb.name} if ra.name != rb.name else None,
            "changed_cells": n_diff,
            "samples": samples,
        })
    return {
        "writes_file": False,
        "a_sha256": hashlib.sha256(raw_a).hexdigest(),
        "b_sha256": hashlib.sha256(raw_b).hexdigest(),
        "identical_tables": (not only_a and not only_b and not changed),
        "header_diffs": header_diffs,
        "only_in_a": [{"abs_id": i, "name": ta.tables[i].name} for i in only_a],
        "only_in_b": [{"abs_id": i, "name": tb.tables[i].name} for i in only_b],
        "changed_tables": changed,
        "flash_ready": False,
        "hardware_tested": False,
    }
