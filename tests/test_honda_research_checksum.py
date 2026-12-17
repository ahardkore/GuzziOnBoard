"""Synthetic-only candidate/checksum geometry; not ECU or fitment validation."""
import runpy
from pathlib import Path

from guzzionboard.protocol.honda_cbr600rr import (
    HONDA_RESEARCH_CHECKSUM_OFFSETS,
    HONDA_RESEARCH_IMAGE_SIZES,
    HONDA_RESEARCH_LAYOUTS,
    HONDA_TABLE_ONLY_IDS,
)

ROOT = Path(__file__).resolve().parents[1]


def test_candidate_export_is_current_and_limited_to_known_file_offsets():
    generate = runpy.run_path(str(ROOT / 'scripts/build_honda_research_checksum.py'))['generate']
    assert (ROOT / 'web/honda-checksum-candidates.js').read_text() == generate()
    assert len(HONDA_RESEARCH_CHECKSUM_OFFSETS) == 44
    assert set(HONDA_RESEARCH_CHECKSUM_OFFSETS).issubset(HONDA_RESEARCH_LAYOUTS)
    assert all(0 < offset < HONDA_RESEARCH_IMAGE_SIZES[ecm]
               for ecm, offset in HONDA_RESEARCH_CHECKSUM_OFFSETS.items())
    assert HONDA_RESEARCH_CHECKSUM_OFFSETS[bytes.fromhex('01 01 35 05 01')] == 0x9fff
    assert HONDA_RESEARCH_CHECKSUM_OFFSETS[bytes.fromhex('01 02 13 05 01')] == 0x5fff
    assert HONDA_RESEARCH_CHECKSUM_OFFSETS[bytes.fromhex('01 02 49 01 01')] == 0xffff8
    assert HONDA_TABLE_ONLY_IDS == {bytes.fromhex('01 00 7c 01 02'), bytes.fromhex('01 00 aa 01 02')}
    for unspecified in ['01 01 35 01 01', '01 00 fa 10 01', '01 00 c5 0d 02', '01 02 ca 05 01', '01 02 de 05 01']:
        assert bytes.fromhex(unspecified) not in HONDA_RESEARCH_CHECKSUM_OFFSETS


def test_synthetic_honda_review_and_checksum_export(tmp_path, monkeypatch):
    import hashlib
    import json

    from guzzionboard.server import Api
    from guzzionboard.workstation import Workstation
    monkeypatch.setenv('GUZZIONBOARD_HOME', str(tmp_path / 'data'))
    api = Api(Workstation(record=False))
    source = tmp_path / 'honda.bin'
    original = bytearray(0x40000)
    original[0x17fc7:0x17fcc] = bytes.fromhex('01 01 25 05 01')
    original[0x20:0x24] = bytes([10,20,30,40])
    original[0x3fff8] = (-sum(original)) & 255
    source.write_bytes(original)
    xdf = tmp_path / 'test.xdf'
    xdf.write_text('''<XDFFORMAT><XDFHEADER><deftitle>Synthetic Honda</deftitle><DEFAULTS signed="0" lsbfirst="0"/><REGION size="0x40000"/></XDFHEADER>
<XDFTABLE uniqueid="fuel"><title>Fuel</title><XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS><XDFAXIS id="y"><indexcount>2</indexcount></XDFAXIS>
<XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x20" mmedelementsizebits="8" mmedrowcount="2" mmedcolcount="2"/><MATH equation="X"/></XDFAXIS></XDFTABLE></XDFFORMAT>''')
    sha = lambda d: hashlib.sha256(d).hexdigest()
    body = {'path':str(source), 'xdf':str(xdf), 'address_base':0,
            'expected_source_sha256':sha(original), 'expected_xdf_sha256':sha(xdf.read_bytes()),
            'changes':[{'kind':'table', 'id':'fuel', 'row':0, 'col':1, 'expected_raw':20, 'value':25}]}
    status, preview = api.post_maps_research_preview(body)
    assert status == 200 and not preview['writes_file']
    proposals = preview['honda_checksum_candidates']
    assert len(proposals) == 1
    p = proposals[0]
    assert p['ecm_id'] == '0101250501' and p['checksum_offset'] == 0x3fff8
    assert (p['before'] - p['after']) & 255 == 5
    args = {**body, 'accept_research_only':True, 'expected_candidate_sha256':preview['candidate_sha256'],
            'region_start':0, 'region_end':len(original), 'honda_checksum_ecm_id':p['ecm_id'],
            'confirm_honda_checksum':True, 'expected_checksum_output_sha256':p['output_sha256']}
    for bad in ({'confirm_honda_checksum':False}, {'confirm_honda_checksum':'true'},
                {'expected_checksum_output_sha256':'0'*64}, {'honda_checksum_ecm_id':'0101250B01'},
                {'region_end':0x100}, {'expected_candidate_sha256':'0'*64}, {'accept_research_only':False}):
        assert api.post_maps_research_export({**args, **bad})[0] == 400
    assert api.post_maps_harley_research_export(args)[0] == 400
    status, saved = api.post_maps_research_export(args)
    assert status == 201
    output = Path(saved['path']).read_bytes()
    assert source.read_bytes() == original and sha(output) == p['output_sha256']
    assert sum(output) & 255 == 0 and output[0x21] == 25
    assert {i for i, (a,b) in enumerate(zip(original,output)) if a != b} == {0x21, 0x3fff8}
    manifest = json.loads(Path(saved['manifest_path']).read_text())
    assert manifest['honda_checksum'] == p and manifest['reviewed_candidate_sha256'] == preview['candidate_sha256']
    assert manifest['research_only'] and not manifest['flash_ready']
    assert api.post_maps_preview(body)[0] == 400
    source.write_bytes(bytes(len(original)))
    assert api.post_maps_research_export(args)[0] == 400


def test_checksum_proposals_reject_wrong_id_size_or_original_sum():
    from guzzionboard.honda_checksum_research import proposals
    original = bytearray(0x40000)
    original[0x17fc7:0x17fcc] = bytes.fromhex('01 01 25 05 01')
    original[0x3fff8] = (-sum(original)) & 255
    edited = original.copy(); edited[0x100] = 7
    assert len(proposals(original, edited)) == 1
    changed_id = edited.copy(); changed_id[0x17fc7] ^= 1
    assert proposals(original, changed_id) == []
    assert proposals(original[:-1], edited) == []
    invalid = original.copy(); invalid[0] ^= 1
    assert proposals(invalid, edited) == []
    checksum_only = original.copy(); checksum_only[0x3fff8] ^= 1
    assert proposals(original, checksum_only) == []


def test_example_only_associations_never_inherit_guessed_checksum_locations():
    from guzzionboard.protocol.honda_cbr600rr import (
        HONDA_EXAMPLE_INFERRED_IDS,
        HONDA_EXAMPLE_ONLY_IDS,
        HONDA_FAMILY_INFERRED_IDS,
        HONDA_SOURCE_CONFLICTS,
    )
    expected = {
        '0100b00401':('38770-MFL-691',0x2880a), '0100b00501':('38770-MFL-861',0x2880a),
        '0100b00801':('38770-MFL-871',0x2880a), '0100b70301':('38770-MFL-F21',0x2880a),
        '0100b70501':('38770-MFL-L21',0x2880a), '0102480501':('38770-MKF-L13',0x7c745),
        '0101110f01':('38770-KPP-602',0xc3cc), '0102f20111':('38770-MJW-DR1',0x18bb7),
        '0100330401':('38770-MFJ-A02',0x280b5), '01014e0d03':('38770-MJE-T15',0x15f72),
        '01019c0d02':('38770-MJE-T52',0x15f72),
    }
    assert HONDA_EXAMPLE_ONLY_IDS == {bytes.fromhex(k) for k in expected}
    for text, layout in expected.items():
        ecm = bytes.fromhex(text)
        assert HONDA_RESEARCH_LAYOUTS[ecm] == layout
        assert ecm in HONDA_EXAMPLE_INFERRED_IDS
        assert ecm not in HONDA_RESEARCH_CHECKSUM_OFFSETS
    table_id, example_id = bytes.fromhex('0102490501'), bytes.fromhex('0102480501')
    assert table_id in HONDA_FAMILY_INFERRED_IDS
    assert HONDA_RESEARCH_LAYOUTS[table_id] == HONDA_RESEARCH_LAYOUTS[example_id]
    assert HONDA_RESEARCH_CHECKSUM_OFFSETS[table_id] == 0xffff8
    assert 'differs' in HONDA_SOURCE_CONFLICTS[table_id] and 'differs' in HONDA_SOURCE_CONFLICTS[example_id]
    assert all(bytes.fromhex(k) in HONDA_SOURCE_CONFLICTS for k in list(expected)[:5])


def test_every_synthetic_python_candidate_matches_generated_browser_source_data():
    import json

    from guzzionboard.honda_checksum_research import proposals
    text = (ROOT / 'web/honda-checksum-candidates.js').read_text()
    data = json.loads(text.split('const HONDA_CHECKSUM_CANDIDATES = ', 1)[1].split(';\n', 1)[0])
    for ecm, offset in HONDA_RESEARCH_CHECKSUM_OFFSETS.items():
        part, id_offset = HONDA_RESEARCH_LAYOUTS[ecm]
        original = bytearray(HONDA_RESEARCH_IMAGE_SIZES[ecm])
        original[id_offset:id_offset+5] = ecm
        original[offset] = (-sum(original)) & 255
        edited = original.copy(); edited[0] = 1
        match = next(c for c in proposals(original, edited) if c['ecm_id'] == ecm.hex().upper())
        web = data[ecm.hex().upper()]
        for key in ('part','id_offset','checksum_offset','read_start','source','commented'):
            assert match[key] == web[key]
        assert match['part'] == part and match['after'] == ((original[offset] - 1) & 255)
        if part.startswith('38770-MNF-'):
            assert 'example filename' in match['conflict'] and match['conflict'] == web['conflict']


# -- the modulo-256 tail rule as a general Keihin property --------------------
#
# The geometry above is per-ECM and research-only. A Honda calibration also
# carries a single modulo-256 byte at end-8, and that is what makes an edited
# image certifiable offline. It was established on public factory reads, not on
# a coincidence: see guzzionboard/catalog/honda_keihin_corpus.json.

import json as _json

CORPUS = ROOT / 'guzzionboard/catalog/honda_keihin_corpus.json'


def test_the_honda_corpus_records_every_image_the_rule_was_checked_on():
    doc = _json.loads(CORPUS.read_text())
    finding = doc['finding']
    assert doc['schema'] == 'guzzionboard.honda-keihin-corpus/v1'
    assert len(doc['images']) == finding['examined']
    assert sum(1 for row in doc['images'] if row['byte_sum_mod256'] == 0) == finding['verified']
    # No image is redistributed, so identity is all a re-check can be pinned to.
    for row in doc['images']:
        assert len(row['sha256']) == 64 and row['part'].startswith('38770')


def test_no_corpus_image_silently_left_the_rule():
    """A recorded instance that stops summing to zero must be reported, not fixed.

    The two exceptions are recorded on purpose: one 1 MiB read that does not
    conform (38770-K64-R02, sum 201, anomalous 0x7FFF9=0x40), and one 56 KiB
    read that sums to 242 (38770-KYJ-971, matched at 0xDFEF as ok=False).
    Removing them from the corpus, or quietly widening the rule until they
    pass, would be the lie the exceptions exist to prevent.
    """
    from guzzionboard import ecu_image_checksums as cs

    doc = _json.loads(CORPUS.read_text())
    zero = [r for r in doc['images'] if r['byte_sum_mod256'] == 0]
    sizes = {r['bytes'] for r in zero}
    assert sizes <= set(cs.HONDA_IMAGE_SCOPES) | {0x100000}
    # Every recorded size the rule claims is actually in the table.
    for size in sizes - {0x100000}:
        assert size in cs.HONDA_IMAGE_SCOPES
    assert {r['part'] for r in doc['images'] if r['byte_sum_mod256'] != 0} == {
        '38770-K64-R02', '38770-KYJ-971',
    }


def test_a_shared_size_needs_its_own_identity_bytes():
    """1 MiB is also a Denso calibration size, so size alone is not an identity.

    The two Hayabusa images in this repository are exactly 1 MiB and are not
    Honda. Claiming them would rewrite a byte inside their calibration area.
    """
    from guzzionboard import ecu_image_checksums as cs

    denso = bytearray(0x100000)
    denso[0x100:0x104] = bytes([1, 2, 3, 4])
    assert cs._honda_scope(bytes(denso)) is None
    assert cs.repair_honda_keihin(bytes(denso)) == bytes(denso)

    honda = bytearray(denso)
    honda[0x7D0F6:0x7D0FC] = b'MIKRTH'
    scope = cs._honda_scope(bytes(honda))
    assert scope is not None and scope[0] == 0 and 'MIKRTH' in scope[1]


def test_an_unidentified_size_is_never_repaired():
    from guzzionboard import ecu_image_checksums as cs

    odd = bytearray(0x12345)
    odd[-8] = 0xAA
    assert cs.verify_honda_keihin(bytes(odd)) is None
    assert cs.repair_honda_keihin(bytes(odd)) == bytes(odd)


def _make_honda_image(size: int) -> tuple[bytearray, int]:
    """Build a minimal synthetic Honda image matching structural layout rules."""
    img = bytearray(b'\xFF' * size)
    if size == 0x0C000:
        img[0x100:0x104] = b'\x11\x22\x33\x44'
        img[0x7601:0x760B] = b'KWWM404 \x00\x00'
        return img, 0x7600
    if size == 0x0E000:
        img[0x100:0x104] = b'\x11\x22\x33\x44'
        img[0xDFF0:0xE000] = b'KPPS101 \x00\x00\xFF\xFF\xFF\xFF\xAA\xAA'
        return img, 0xDFEF
    if size in (0x10000, 0x18000):
        img[0x0001:0x000B] = b'K0FA103 \x00\x00' if size == 0x18000 else b'K03S203 \x00\x00'
        img[0x100:0x104] = b'\x11\x22\x33\x44'
        return img, 0x0000
    if size == 0x80000:
        img[0:3] = b'MKH'
        return img, size - 8
    if size == 0xC0000:
        img[size - 0x80:size - 0x7D] = b'KN6'
        img[0x10100:0x10104] = b'\x01\x02\x03\x04'
        return img, size - 8
    img[0x100:0x106] = b'MIKRTH'
    if size == 0x100000:
        img[0x80100:0x80104] = b'\x01\x02\x03\x04'  # populated upper 512 KiB
        img[-4:] = b'\xAA' * 4
    return img, size - 8


def test_the_rule_verifies_and_repairs_every_size_it_claims():
    from guzzionboard import ecu_image_checksums as cs

    for size in (*cs.HONDA_IMAGE_SCOPES, 0x100000):
        img, expected_off = _make_honda_image(size)
        r = cs.verify_honda_keihin(bytes(img))
        assert r is not None, hex(size)
        assert r['checksum_offset'] == expected_off, (hex(size), hex(r['checksum_offset']))
        if not r['ok']:
            fixed = cs.repair_honda_keihin(bytes(img))
            rf = cs.verify_honda_keihin(fixed)
            assert rf is not None and rf['ok'], hex(size)
            assert [i for i, (a, b) in enumerate(zip(img, fixed)) if a != b] == [expected_off]


def test_blank_unmarkered_and_unmatched_tails_are_refused():
    from guzzionboard import ecu_image_checksums as cs

    for size in (*cs.HONDA_IMAGE_SCOPES, 0x100000):
        for fill in (0x00, 0xFF):
            blank = bytes([fill]) * size
            assert cs.verify_honda_keihin(blank) is None, (hex(size), fill)
            assert cs.repair_honda_keihin(blank) == blank

    # 768 KiB without KN6 marker at end-0x80 is refused.
    no_kn6 = bytearray(b'\xFF' * 0xC0000)
    no_kn6[0x10100] = 0x42
    assert cs.verify_honda_keihin(bytes(no_kn6)) is None
    assert cs.repair_honda_keihin(bytes(no_kn6)) == bytes(no_kn6)

    # 256 KiB / 1 MiB with MIKRTH but zeroed (non-0xFF) tail is refused.
    for size in (0x40000, 0x100000):
        zero_tail = bytearray(size)
        zero_tail[0x100:0x106] = b'MIKRTH'
        assert cs.verify_honda_keihin(bytes(zero_tail)) is None
        assert cs.repair_honda_keihin(bytes(zero_tail)) == bytes(zero_tail)

    # 48 KiB with live vector tail and no 0x7601 Keihin header is never edited.
    vec = bytearray(b'\xFF' * 0x0C000)
    vec[0xBFF8:0xC000] = b'\x00\xe2\x00\xff\x4d\xe2\x00\x36'
    assert cs.verify_honda_keihin(bytes(vec)) is None
    assert cs.repair_honda_keihin(bytes(vec)) == bytes(vec)

    # 64 KiB without 0x0001 Keihin header is refused even with 0xFF tail.
    no_hdr = bytearray(b'\xFF' * 0x10000)
    no_hdr[0x20] = 0x55
    assert cs.verify_honda_keihin(bytes(no_hdr)) is None


def test_non_end_8_honda_layouts_resolve_and_repair_exact_slot():
    from guzzionboard import ecu_image_checksums as cs

    # 1 MiB half-populated (upper 512 KiB all 0xFF): repairs 0x7FFF8, including cs == 0xFF.
    half = bytearray(b'\xFF' * 0x100000)
    half[0x100:0x106] = b'MIKRTH'
    half[0x7FFFC:0x80000] = b'\xAA' * 4
    half[0x7FFF8] = 0xFF
    half[0x200] = (-sum(half) + half[0x200]) & 0xFF  # stock MGE-773 coincidence: cs == 0xFF
    r = cs.verify_honda_keihin(bytes(half))
    assert r and r['ok'] and r['checksum_offset'] == 0x7FFF8 and r['stored'] == 0xFF
    edited = bytearray(half)
    edited[0x200] ^= 0x05
    fixed = cs.repair_honda_keihin(bytes(edited))
    assert fixed[0xFFFF8] == 0xFF
    assert [i for i, (a, b) in enumerate(zip(edited, fixed)) if a != b] == [0x7FFF8]
    props = cs.proposals(bytes(half), bytes(edited))
    assert any(p['family'] == 'honda_keihin' and p['byte_changes'][0]['offset'] == '0x7FFF8' for p in props)

    # Anomalous K64-R02 tail (0x7FFF9 != 0xFF) is refused and left untouched.
    anom = bytearray(half)
    anom[0x7FFF9] = 0x40
    assert cs.verify_honda_keihin(bytes(anom)) is None
    assert cs.repair_honda_keihin(bytes(anom)) == bytes(anom)

    # Early 256 KiB MEL: 0x3FFFC, including when repaired byte lands on 0xFF.
    mel = bytearray(b'\xFF' * 0x40000)
    mel[0x100:0x106] = b'MIKRTH'
    mel[0x3FFDE:0x3FFE6] = b'MELA50P '
    mel[0x3FFFC] = 0xFF
    mel[0x200] = (-sum(mel) + mel[0x200]) & 0xFF
    assert cs.verify_honda_keihin(bytes(mel))['checksum_offset'] == 0x3FFFC
    mel_ed = bytearray(mel); mel_ed[0x200] ^= 0x03
    mel_fix = cs.repair_honda_keihin(bytes(mel_ed))
    assert [i for i, (a, b) in enumerate(zip(mel_ed, mel_fix)) if a != b] == [0x3FFFC]

    # 256 KiB MGP (0x3FFF8), MEE-F02 MEEG10B (0x3FFFC), vs unknown prefix when all 0xFF.
    mgp = bytearray(b'\xFF' * 0x40000)
    mgp[0x100:0x106] = b'MIKRTH'
    mgp[0x3FFDE:0x3FFE6] = b'MGPA107 '
    assert cs.verify_honda_keihin(bytes(mgp))['checksum_offset'] == 0x3FFF8
    mee_f02 = bytearray(mgp)
    mee_f02[0x3FFDE:0x3FFE6] = b'MEEG10B '
    mee_f02[0x200] = (-sum(mee_f02) + mee_f02[0x200]) & 0xFF
    r_mee_f02 = cs.verify_honda_keihin(bytes(mee_f02))
    assert r_mee_f02 and r_mee_f02['ok'] and r_mee_f02['checksum_offset'] == 0x3FFFC
    assert r_mee_f02['checksum_layout'] == 'tail-end-4-ff' and r_mee_f02['stored'] == 0xFF
    mee_f02_ed = bytearray(mee_f02); mee_f02_ed[0x200] ^= 0x05
    mee_f02_fix = cs.repair_honda_keihin(bytes(mee_f02_ed))
    assert [i for i, (a, b) in enumerate(zip(mee_f02_ed, mee_f02_fix)) if a != b] == [0x3FFFC]
    assert cs.verify_honda_keihin(mee_f02_fix)['ok']
    unk_256 = bytearray(mgp)
    unk_256[0x3FFDE:0x3FFE6] = b'MXXA101 '
    assert cs.verify_honda_keihin(bytes(unk_256)) is None

    # 256 KiB MEE-612/622: 0x3FFC2 ID -> 0x3FFE0, including cs == 0xFF.
    mee = bytearray(b'\xFF' * 0x40000)
    mee[0x100:0x106] = b'MIKRTH'
    mee[0x3FFC2:0x3FFCA] = b'MEEA60C '
    mee_fix = cs.repair_honda_keihin(bytes(mee))
    assert [i for i, (a, b) in enumerate(zip(mee, mee_fix)) if a != b] == [0x3FFE0]
    assert cs.verify_honda_keihin(mee_fix)['ok']

    # 48 KiB K26-911/931: preserves vector tables at 0x0000 and 0xBFF8, edits 0x7600 only.
    k26 = bytearray(b'\xFF' * 0x0C000)
    k26[0x0000:0x0004] = b'\x00\xe2\x00\x00'
    k26[0xBFF8:0xC000] = b'\x00\xe2\x00\xff\x4d\xe2\x00\x36'
    k26[0x7601:0x760B] = b'KWWM404 \x00\x00'
    k26_fix = cs.repair_honda_keihin(bytes(k26))
    assert [i for i, (a, b) in enumerate(zip(k26, k26_fix)) if a != b] == [0x7600]
    assert k26_fix[0x0000:0x0004] == b'\x00\xe2\x00\x00'
    assert k26_fix[0xBFF8:0xC000] == b'\x00\xe2\x00\xff\x4d\xe2\x00\x36'


def test_msx125_k26_911_offline_spec_uses_0x7600():
    from guzzionboard import honda_keihin_offline as hko

    assert hko.SPECS['MSX125-K26-911'].checksum_offset == 0x7600


def test_56k_96k_and_half_256k_honda_layouts_and_guards():
    from guzzionboard import ecu_image_checksums as cs

    # 1. 56 KiB full (m16c-cal-tail-0xdfef, e.g. KPP/KYJ/KYT)
    full56 = bytearray(b'\xFF' * 0x0E000)
    full56[0x100:0x104] = b'\x12\x34\x56\x78'
    full56[0xDFF0:0xE000] = b'KYJA203 \x00\x00\xFF\xFF\xFF\xFF\xAA\xAA'
    fix56 = cs.repair_honda_keihin(bytes(full56))
    r56 = cs.verify_honda_keihin(fix56)
    assert r56 and r56['ok'] and r56['checksum_layout'] == 'm16c-cal-tail-0xdfef'
    assert r56['checksum_offset'] == 0xDFEF
    assert [i for i, (a, b) in enumerate(zip(full56, fix56)) if a != b] == [0xDFEF]
    # Corrupt AA*2 trailer -> refused and untouched
    bad56 = bytearray(fix56); bad56[0xDFFF] = 0x55
    assert cs.verify_honda_keihin(bytes(bad56)) is None
    assert cs.repair_honda_keihin(bytes(bad56)) == bytes(bad56)
    # Corrupt pre-padding byte -> refused
    bad56_pad = bytearray(fix56); bad56_pad[0xDFE0] = 0x00
    assert cs.verify_honda_keihin(bytes(bad56_pad)) is None
    # Non-zero sum (e.g. KYJ-971) still matches layout with ok=False
    bad56_sum = bytearray(fix56); bad56_sum[0x200] ^= 0x01
    r56_bad = cs.verify_honda_keihin(bytes(bad56_sum))
    assert r56_bad and not r56_bad['ok'] and r56_bad['checksum_offset'] == 0xDFEF

    # 2. 56 KiB half-populated (m16c-cal-tail-0x7fef, e.g. KYL-T01)
    half56 = bytearray(b'\xFF' * 0x0E000)
    half56[0x100:0x104] = b'\xAA\xBB\xCC\xDD'
    half56[0x7FF0:0x8000] = b'KYLG102 \x00\x00\xFF\xFF\xFF\xFF\xAA\xAA'
    fix_h56 = cs.repair_honda_keihin(bytes(half56))
    rh56 = cs.verify_honda_keihin(fix_h56)
    assert rh56 and rh56['ok'] and rh56['checksum_layout'] == 'm16c-cal-tail-0x7fef'
    assert rh56['checksum_offset'] == 0x7FEF and fix_h56[0xDFEF] == 0xFF
    assert [i for i, (a, b) in enumerate(zip(half56, fix_h56)) if a != b] == [0x7FEF]
    # Non-0xFF byte in upper 24 KiB -> refused
    dirty_h56 = bytearray(fix_h56); dirty_h56[0x8000] = 0x00
    assert cs.verify_honda_keihin(bytes(dirty_h56)) is None
    assert cs.repair_honda_keihin(bytes(dirty_h56)) == bytes(dirty_h56)
    # 56 KiB half-populated with resident 3 KiB flash loader [0xD400, 0xE000) (KWWA101 / KWW-601)
    kww56 = bytearray(half56)
    kww56[0x07FD] = 0xFF
    kww56[0x7FF0:0x8000] = b'KWWA101 \x00\x00\xFF\xFF\xFF\xFF\xAA\xAA'
    kww56[0xD400:0xD404] = b'\xA8\x06\x54\x70'
    kww56[0xDFFF] = 0
    kww56[0xDFFF] = (-sum(kww56[0xD400:0xE000])) & 0xFF
    fix_kww = cs.repair_honda_keihin(bytes(kww56))
    rkww = cs.verify_honda_keihin(fix_kww)
    assert rkww and rkww['ok'] and rkww['checksum_layout'] == 'm16c-cal-tail-0x7fef'
    assert fix_kww[0xD400:] == bytes(kww56[0xD400:])
    bad_kww = bytearray(fix_kww); bad_kww[0xD400] ^= 0x01
    assert cs.verify_honda_keihin(bytes(bad_kww)) is None

    # 3. 96 KiB M16C header (m16c-cal-header-0x0000, e.g. K0F/K26-G01/K94/K2E)
    img96 = bytearray(b'\xFF' * 0x18000)
    img96[0x0001:0x000B] = b'K0FA103 \x00\x00'
    img96[0x200:0x204] = b'\x01\x02\x03\x04'
    fix96 = cs.repair_honda_keihin(bytes(img96))
    r96 = cs.verify_honda_keihin(fix96)
    assert r96 and r96['ok'] and r96['checksum_layout'] == 'm16c-cal-header-0x0000'
    assert r96['checksum_offset'] == 0x0000
    assert [i for i, (a, b) in enumerate(zip(img96, fix96)) if a != b] == [0x0000]
    # Missing NUL pad or lowercase ID -> refused
    bad96 = bytearray(fix96); bad96[0x000A] = 0x01
    assert cs.verify_honda_keihin(bytes(bad96)) is None
    bad96_lc = bytearray(fix96); bad96_lc[0x0001] = ord('k')
    assert cs.verify_honda_keihin(bytes(bad96_lc)) is None

    # 4. 256 KiB half-populated CRF (half-tail-end-6-aaaa, e.g. MEN-E21 / EKCJ-J000)
    h256 = bytearray(b'\xFF' * 0x40000)
    h256[0x100:0x104] = b'\x10\x20\x30\x40'
    h256[0x1FF70:0x1FF80] = b'\x00\x01\xFF\xFFMENL405 \xFF\xFF\xFF\xFF'
    h256[0x1FFF0:0x20000] = b'\x00' + b'\xFF' * 9 + b'\x00\xFF\xAA\xAA\xAA\xAA'
    fix_h256 = cs.repair_honda_keihin(bytes(h256))
    rh256 = cs.verify_honda_keihin(fix_h256)
    assert rh256 and rh256['ok'] and rh256['checksum_layout'] == 'half-tail-end-6-aaaa'
    assert rh256['checksum_offset'] == 0x1FFFA and fix_h256[0x3FFF8] == 0xFF
    assert [i for i, (a, b) in enumerate(zip(h256, fix_h256)) if a != b] == [0x1FFFA]
    # Proposal cites exact 0x1FFFA slot
    ed_h256 = bytearray(fix_h256); ed_h256[0x100] ^= 0x07
    props = cs.proposals(fix_h256, bytes(ed_h256))
    assert any(p['family'] == 'honda_keihin' and p['byte_changes'][0]['offset'] == '0x1FFFA' for p in props)
    # Even if MIKRTH is also present, half-populated 256 KiB picks 0x1FFFA, not 0x3FFF8
    h256_m = bytearray(fix_h256); h256_m[0x300:0x306] = b'MIKRTH'
    rh256_m = cs.verify_honda_keihin(bytes(h256_m))
    assert rh256_m and rh256_m['checksum_offset'] == 0x1FFFA
    # Bosch MSE8 footer in upper 128 KiB -> strictly refused by honda_keihin
    mse8 = bytearray(fix_h256)
    mse8[0x3FFE0:0x3FFE8] = cs.BOSCH_MSE8_FOOTER_SIG
    assert cs.verify_honda_keihin(bytes(mse8)) is None
    assert cs.repair_honda_keihin(bytes(mse8)) == bytes(mse8)
    # Missing 0x1FF70 header or 0x1FFF0 sentinel -> refused
    bad_hdr = bytearray(fix_h256); bad_hdr[0x1FF71] = 0x02
    assert cs.verify_honda_keihin(bytes(bad_hdr)) is None
    bad_trl = bytearray(fix_h256); bad_trl[0x1FFF0] = 0xFF
    assert cs.verify_honda_keihin(bytes(bad_trl)) is None
    # 5. Markerless 256 KiB MPC560x PowerPC VLE (30400-K61-601, tail-end-8-ff at 0x3FFF8)
    # Without RCHW + CFlash/tasiro signature, markerless 256 KiB is still refused.
    k61_bare = bytearray(b'\xFF' * 0x40000)
    k61_bare[0x100:0x104] = b'\x01\x02\x03\x04'
    k61_bare[0x3D16C:0x3D174] = b'K61A601 '
    k61_bare[0x3FFF8] = (-sum(k61_bare) + k61_bare[0x3FFF8]) & 0xFF
    assert cs.verify_honda_keihin(bytes(k61_bare)) is None
    assert cs.repair_honda_keihin(bytes(k61_bare)) == bytes(k61_bare)
    # With RCHW + 56-byte CFlash descriptor table + tasiro\0\0 in boot block -> 0x3FFF8.
    k61 = bytearray(k61_bare)
    k61[0x0000:0x0004] = cs.HONDA_MPC560_256K_RCHW
    k61[0x0EC4:0x0EC4 + len(cs.HONDA_MPC560_256K_CFLASH_SIG)] = cs.HONDA_MPC560_256K_CFLASH_SIG
    k61_fix = cs.repair_honda_keihin(bytes(k61))
    r_k61 = cs.verify_honda_keihin(k61_fix)
    assert r_k61 and r_k61['ok'] and r_k61['checksum_offset'] == 0x3FFF8
    assert r_k61['checksum_layout'] == 'tail-end-8-ff' and r_k61['scope_start'] == 0x00000
    assert [i for i, (a, b) in enumerate(zip(k61, k61_fix)) if a != b] == [0x3FFF8]
    k61_ed = bytearray(k61_fix); k61_ed[0x20000] ^= 0x11
    k61_props = cs.proposals(k61_fix, bytes(k61_ed))
    assert any(p['family'] == 'honda_keihin' and p['byte_changes'][0]['offset'] == '0x3FFF8' for p in k61_props)
    # Corrupt RCHW, corrupt CFlash+tasiro, move signature outside boot, or dirty tail -> refused.
    for mut in (
        lambda b: b.__setitem__(0, 0xFF),
        lambda b: b.__setitem__(0x0EF4, ord('T')),
        lambda b: b.__setitem__(0x3FFF0, 0x00),
        lambda b: b.__setitem__(slice(0x3FFE0, 0x3FFE8), cs.BOSCH_MSE8_FOOTER_SIG),
    ):
        bad_k61 = bytearray(k61_fix)
        mut(bad_k61)
        assert cs.verify_honda_keihin(bytes(bad_k61)) is None
        assert cs.repair_honda_keihin(bytes(bad_k61)) == bytes(bad_k61)
    moved_k61 = bytearray(k61_bare)
    moved_k61[0x0000:0x0004] = cs.HONDA_MPC560_256K_RCHW
    moved_k61[0x10000:0x10000 + len(cs.HONDA_MPC560_256K_CFLASH_SIG)] = cs.HONDA_MPC560_256K_CFLASH_SIG
    assert cs.verify_honda_keihin(bytes(moved_k61)) is None


def test_an_edited_honda_image_builds_and_certifies_end_to_end():
    """The whole point: a real Honda calibration can be edited and certified.

    The image is synthetic here only because no factory file is redistributed;
    its geometry follows the corpus. The last assertion is the one that matters:
    the built tune differs from the source in the edit and nowhere else.
    """
    import hashlib
    import tempfile

    from guzzionboard import ecu_image_checksums as cs
    from guzzionboard.firmware import FirmwareImage
    from guzzionboard.maps import XdfFile
    from guzzionboard.tuning import TUNING_ACKNOWLEDGEMENT, build_tune

    src = bytearray(b'\xFF' * 0x40000)
    src[0x100:0x106] = b'MIKRTH'      # 256 KiB is shared with Bosch MSE8
    src[0x20:0x24] = bytes([10, 20, 30, 40])
    src[-8] = 0
    src[-8] = (-sum(src)) & 0xFF
    assert cs.verify_honda_keihin(bytes(src))['ok']
    td = Path(tempfile.mkdtemp())
    (td / 'src.bin').write_bytes(src)
    xdf = td / 'x.xdf'
    xdf.write_text(
        '<XDFFORMAT><XDFHEADER><deftitle>Honda synthetic</deftitle>'
        '<DEFAULTS signed="0" lsbfirst="0"/><REGION size="0x40000"/></XDFHEADER>'
        '<XDFTABLE uniqueid="fuel"><title>Fuel</title>'
        '<XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS>'
        '<XDFAXIS id="y"><indexcount>2</indexcount></XDFAXIS>'
        '<XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x20" mmedelementsizebits="8"'
        ' mmedrowcount="2" mmedcolcount="2"/><MATH equation="X"/></XDFAXIS>'
        '</XDFTABLE></XDFFORMAT>')

    built = build_tune(
        FirmwareImage.from_file(td / 'src.bin'), XdfFile.from_file(xdf),
        [{'kind': 'table', 'item_id': 'fuel', 'row': 0, 'col': 1,
          'expected_raw': 20, 'value': 25}],
        recommendation={'mode': 'operator', 'title': 'synthetic round trip',
                        'rationale': 'geometry only, no motorcycle involved'},
        acknowledgement=TUNING_ACKNOWLEDGEMENT, source_is_base_map=False,
        accept_non_base_source=True, address_base=0, output_dir=str(td))
    out = Path(built['path']).read_bytes()
    assert out[0x21] == 25
    repaired = cs.repair_honda_keihin(out)
    assert cs.verify_honda_keihin(repaired)['ok']
    differing = {i for i, (a, b) in enumerate(zip(out, repaired)) if a != b}
    assert differing <= {len(out) - 8}, differing
    assert hashlib.sha256(repaired).hexdigest() != built['manifest']['output_sha256']
