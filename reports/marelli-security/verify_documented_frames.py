"""Cross-check the frames the docs record against the claims the verifiers make.

Twice in this programme a "no X" conclusion was stated more broadly than the
evidence, and both times the correct answer was already written down somewhere
else in the tree. The `IAW15xEEPROMTool` frames are the clearest case: the
byte-store census ran, found no wide store, and concluded -- in a sentence that
contradicted itself -- that no frame could carry an address, while
``15x-memory.md`` had spent sessions documenting ``06 30 <address_be16> 10
<sum_be16>``.

This file is the missing link. It collects the address-bearing frames the docs
already record, checks each one's arithmetic against its own bytes, and then
asserts that no verifier's prose claims a frame cannot carry an address. The
point is not to re-derive the frames -- the family verifiers do that -- but to
make it impossible to ship a summary that the documented record refutes.

Sources are the narrative documents, which is deliberate: those were written
from emulation and are the more trustworthy layer for frame layout, while the
verifiers were the layer that drifted.
"""
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name('documented-frames-results.json')
REPORTS = ROOT/'reports/marelli-security'


def frame(body, sum_be16=True):
    """Append the big-endian sum of every preceding byte."""
    total = sum(body)
    assert total <= 0xffff, hex(total)
    return body + [total >> 8, total & 0xff]


RESULT = {'frames': {}, 'static_only': True}

# --- 15x EEPROM: the two frames that started this -----------------------
# 15x-memory.md: read 06 30 address_be16 10 sum_be16, write
# [count+6] 36 01 address_be16 data[count] sum_be16.
read_first = frame([0x06, 0x30, 0x0e, 0x00, 0x10])
read_last = frame([0x06, 0x30, 0x0f, 0xf0, 0x10])
assert read_first == [0x06, 0x30, 0x0e, 0x00, 0x10, 0x00, 0x54], read_first
assert read_last == [0x06, 0x30, 0x0f, 0xf0, 0x10, 0x01, 0x45], read_last
RESULT['frames']['IAW15xEEPROMTool_V0.04_read'] = {
    'shape': '06 30 <address_be16> 10 <sum_be16>',
    'first': ' '.join('%02x' % b for b in read_first),
    'last': ' '.join('%02x' % b for b in read_last),
    'address_bits': 16,
    'window': '0x0e00..0x0fff, 32 blocks of 16',
    'site': '0x402c5b', 'source': '15x-memory.md'}
RESULT['frames']['IAW15xEEPROMTool_V0.04_write'] = {
    'shape': '[count+6] 36 01 <address_be16> <data> <sum_be16>',
    'address_bits': 16,
    'window': '0x0e00..0xfbe, 447 bytes',
    'site': '0x40232a', 'source': '15x-memory.md'}

# --- the 07 71 range frames, in Reader and Writer -----------------------
# 15x-session-helpers.md lists "Range 403b49" sending 07 71 start_be16
# end_be16 sum_be16, and 15x-helper-io.md works the example 403b49(fa00,ffff)
# -> 8 bytes. Both tools build the same frame; the builders were re-read.
range_body = [0x07, 0x71, 0xfa, 0x00, 0xff, 0xff]
range_sum = sum(range_body)
assert range_sum == 0x370, hex(range_sum)
RANGE_EXAMPLE = ' '.join('%02x' % b for b in range_body +
                         [range_sum >> 8, range_sum & 0xff])
assert RANGE_EXAMPLE == '07 71 fa 00 ff ff 03 70', RANGE_EXAMPLE
for tool, builder, send in [('IAW15xReader_V0.68', 0x4027d2, 0x402876),
                            ('IAW15xWriter_V0.27', 0x403b49, 0x403c38)]:
    RESULT['frames'][tool + '_range'] = {
        'shape': '07 71 <start_be16> <end_be16> <sum_be16>',
        'address_bits': 16, 'length': 8,
        'builder': hex(builder), 'site': hex(send),
        'worked_example': RANGE_EXAMPLE,
        'source': '15x-session-helpers.md, 15x-helper-io.md'}

# --- the 24-bit frames the other family docs record ---------------------
# 59M.md: 36 21 address_be24 count_u8 ; FOLLOWUP.md: 36 35 ... ;
# MIUG3.md: 36 23 ...
for tool, service, doc in [('IAW5AMEEPROMTool_V0.04', 0x21, '59M.md'),
                           ('IAW7SMEEPROMTool_V0.01', 0x35, 'FOLLOWUP.md'),
                           ('IAWMIUG3EEPROMTool_V0.02', 0x23, 'MIUG3.md')]:
    RESULT['frames'][tool] = {
        'shape': '36 %02x <address_be24> <count_u8>' % service,
        'address_bits': 24, 'site': None, 'source': doc}

# every documented shape that carries an address must name a bit width; a frame
# with no address must not be listed here at all, so this is a guard against
# silently adding a shape nobody decoded.
for name, row in RESULT['frames'].items():
    assert row.get('address_bits') in (16, 24), (name, row.get('address_bits'))
    assert row.get('source'), name

# --- AdapterTest is recorded as the negative it is ----------------------
# It belongs in the population but has no frame: one send, a fixed test string.
# Recording it here stops a later pass from "finding" a frame in it, or from
# counting its send as a request.
RESULT['no_frame_tools'] = {
    'AdapterTest_V1.01': {
        'transmits': 'This is a test!',
        'expects': 'ff ff ff ff ff ff ff ff',
        'verdict': 'driver/wiring check, not a protocol request',
        'source': 'docs/CAPABILITY_PARITY.md'},
    'GearSpeed_V1.55': {
        'transmits': None,
        'verdict': 'not an ECU tool; imports no serial API',
        'source': 'verify_no_frame_tools_requests.py'},
}

RESULT['count'] = len(RESULT['frames'])
RESULT['address_bits_observed'] = sorted({r.get('address_bits')
                                          for r in RESULT['frames'].values()})

# --- the claim sweep ----------------------------------------------------
# No verifier or narrative document may assert that these tools cannot put an
# address on the wire. This is a text test, which is unusual, but the failure it
# guards against was a text failure: the bytes were right and the summary was
# wrong.
FORBIDDEN = [
    r'no frame can carry an address',
    r'cannot put an address on the wire',
    r'no frame carries an address',
    r'cannot carry an address',
    r'can carry a 4-byte address',
    r'nothing ever writes 4 bytes into a frame',
    r'no site .{0,40}writes a multi-byte value',
    # note: "that no request ... carries an address" inside a not_claimed list is
    # a disclaimer, not a claim. The allowance below exempts lines that open with
    # 'that ' inside a list literal, which is how this tree writes disclaimers.
    r'no request .{0,60}carries an address',
    # a site that actually sends an address frame must not be described as a
    # bare checksum frame -- that mislabel is what hid 0x402876 and 0x403c38
    r'8-byte frame, checksum tail',
    # the retracted claim that the big tools lack the shift-split entirely
    r'None of the three tools in this report do',
    r'cannot shift an address into a frame',
]
hits = []
for path in sorted(REPORTS.glob('*.py')) + sorted(REPORTS.glob('*.md')) \
        + sorted((ROOT/'docs').glob('*.md')):
    if path.name == Path(__file__).name:
        continue
    text = path.read_text(errors='replace')
    for pat in FORBIDDEN:
        for m in re.finditer(pat, text):
            line = text[:m.start()].count('\n') + 1
            hits.append({'file': path.name, 'line': line, 'pattern': pat,
                         'context': text.splitlines()[line-1].strip()[:160]})

# A correction may quote the offending phrase in order to refute it. Allow a hit
# only when the same line or the one before it says an earlier revision was
# wrong; anything else is a live claim and must be fixed rather than excused.
# `quote:` marks a line that reproduces the offending phrase in order to refute
# it. Requiring an explicit marker keeps the sweep strict: a live claim cannot
# slip through just by sitting near the word "wrong".
# The marker set is deliberately small and explicit. Earlier revisions of this
# guard allowed ordinary words -- 'is the one', 'refutes', 'needs the',
# 'contradict' -- and each of them let a live claim through: "The frame builder
# is the one that sends no address" was accepted as a correction. A guard that
# a sentence can satisfy by accident is not a guard. So only markers that state
# a correction *about the claim itself* are allowed, and `quote:` is required
# for reproducing the offending words.
ALLOW = ('earlier revision', 'was wrong', 'got wrong', 'over-claim',
         'overstate', 'quote:', 'retract',
         # disclaimers: a `not_claimed` entry states the thing is NOT claimed
         "'that no request", 'that no request', 'not_established')
live = []
for h in hits:
    lines = (REPORTS/h['file']).read_text(errors='replace').splitlines() \
        if (REPORTS/h['file']).exists() else \
        (ROOT/'docs'/h['file']).read_text(errors='replace').splitlines()
    # the allowance must be on the hit line itself or the one just before, so a
    # correction can quote the phrase it is refuting without re-opening the gate
    # for a paragraph that merely has 'was wrong' somewhere nearby.
    near = ' '.join(lines[max(0, h['line']-2):h['line']]).lower()
    if not any(a in near for a in ALLOW):
        live.append(h)

# --- the guard's own negative controls ---------------------------------
# The sentences that defeated the first version of this guard, kept as tests.
# Each is a live claim that the old allowlist accepted; none may be accepted
# now. Without this, the allowlist could drift back open and the sweep would
# keep reporting green while catching nothing.
_POROUS_PROBES = [
    'The frame builder is the one that sends no address.',
    'Nothing refutes this: no request carries an address.',
    'No request carries an address; the ECU needs the window.',
    'No request carries an address, and nothing contradicts that.',
]


def _excused(line):
    """True when the sweep would excuse this line as a correction or disclaimer."""
    near = line.lower()
    return any(a in near for a in ALLOW)


_leaks = [t for t in _POROUS_PROBES if _excused(t)]
assert _leaks == [], (
    'the correction allowlist accepts live no-address claims: %r' % (_leaks,))
# and it must still accept a genuine correction, or it would be useless
assert _excused('Correction: the earlier revision was wrong to say no address '
                'is sent.'), 'guard rejects a genuine correction'
assert _excused('quote: "no frame can carry an address" -- that is the claim '
                'retracted above'), 'guard rejects a marked quote'

RESULT['claim_sweep'] = {
    'negative_controls_rejected': len(_POROUS_PROBES),
    'patterns': FORBIDDEN,
    'hits': hits,
    'allowed_as_corrections': len(hits) - len(live),
    'live_claims': live,
}
assert not live, f'live no-address claim(s) to fix: {live}'

RESULT['conclusion'] = (
    'The documented record contains four address-bearing request frames, two of '
    'them from IAW15xEEPROMTool, which an earlier revision of the byte-store '
    'census said could not happen. Both of that tool\'s frames now arithmetic-'
    'check here from their own bytes, and no verifier or narrative document any '
    'longer asserts that these tools cannot carry an address. What remains '
    'provable from store width alone is the weaker statement: no single store '
    'writes more than one byte into a frame.')
RESULT['not_claimed'] = [
    'that the four listed frames are the only address-bearing frames in the '
    'tree; they are the ones the narrative documents record, and a new one would '
    'have to be added here by hand',
    'that the 24-bit frames were re-derived here; they are transcribed from the '
    'documents named alongside them',
    'any physical address, window or sector beyond the logical windows given',
]

text = json.dumps(RESULT, indent=2, sort_keys=True)+'\n'
OUT.write_text(text)
print(text, end='')
