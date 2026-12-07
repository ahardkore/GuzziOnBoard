"""Numbers the documents state about this tree, checked against the tree.

The recurring failure in this report has not been wrong analysis. It has been
numbers written once, correct at the time, that outlived the change that made
them wrong -- because nothing compared prose to data. The verifier count was
stated as "45 verifiers" in five separate places long after it had become 67.

So the count is checked rather than maintained by hand. This verifier counts
the pairs the runner actually executes and then scans every .md in the tree for
phrasings that assert a verifier count, asserting each agrees. Adding a verifier
without updating the prose now fails here instead of leaving a stale number in
six documents.

Scope is deliberately narrow: it checks the verifier count, because that is the
number this repository changes most often. It is not a general prose linter --
a check that tried to validate every number in every document would either be
unenforceable or would fire on the corrected text that quotes the old values.
Quoted corrections are skipped for exactly that reason, using the same `quote:`
marker as the forbidden-phrase sweep.
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent   # reports/marelli-security
ROOT = HERE.parents[1]                    # the repository root
OUT = HERE/'documented-counts-results.json'

# --- the real count ---------------------------------------------------
runner = (HERE/'run_verification.py').read_text()
pairs = re.findall(r"\(\s*'(verify_[a-z0-9_]+)'\s*,", runner)
assert pairs, 'could not read the verifier list out of run_verification.py'
real = len(pairs)

# every listed script must exist, and every script on disk must be listed --
# otherwise the count is right for the wrong set
on_disk = {p.stem for p in HERE.glob('verify_*.py')}
assert set(pairs) == on_disk, (sorted(set(pairs) - on_disk), sorted(on_disk - set(pairs)))
assert len(set(pairs)) == len(pairs), 'duplicate verifier in the runner'

RESULT = {'static_only': True, 'verifier_count': real,
          'verifiers': sorted(set(pairs))}

# --- the claims -------------------------------------------------------
# "<N> verifiers", "<N> existing verifiers", "<N> verifier pairs"
# The count this checks is the *security-report suite*. Another sense of
# "verifier" exists in the tree -- `ecu_image_checksums.py` has 8 checksum
# verifiers -- so a bare "<N> verifiers" is ambiguous. Only statements that
# describe the suite are matched: those say "verifier pairs", "existing
# verifiers", or sit next to the word "suite"/"audit"/"runner".
CLAIM = re.compile(r'\b(\d+)\s+(?:existing\s+)?verifier(?:s|\s+pairs)?\b')
SUITE_CONTEXT = ('suite', 'runner', 'audit', 'inventory')
claims, stale, skipped = [], [], []
for path in sorted(ROOT.rglob('*.md')):
    if any(part in {'.git', 'node_modules'} for part in path.parts):
        continue
    # join each paragraph first: a sentence wrapped across lines would
    # otherwise lose the word that identifies which kind of verifier it means
    raw = path.read_text(errors='replace').splitlines()
    paragraphs, cur, start = [], [], 0
    for ln, line in enumerate(raw, 1):
        if line.strip():
            if not cur:
                start = ln
            cur.append(line)
        elif cur:
            paragraphs.append((start, ' '.join(cur)))
            cur = []
    if cur:
        paragraphs.append((start, ' '.join(cur)))
    for ln, line in paragraphs:
        matches = list(CLAIM.finditer(line))
        if not matches:
            continue
        m = matches[0]
        low = line.lower()
        # context must come from the same clause as the number, not from a
        # nearby sentence that merely discusses what the check matches -- the
        # CHANGELOG paragraph explaining this guard tripped exactly that
        # a paragraph can run to several lines, so the clause window is generous:
        # it only decides *which kind* of verifier a number refers to
        clause = low[max(0, m.start()-260):m.end()+260]
        if 'checksum' in clause or 'ecu_image' in clause:
            skipped.append({'file': str(path.relative_to(ROOT)), 'line': ln,
                            'reason': 'checksum verifiers, a different sense'})
            continue
        if not any(c in clause for c in SUITE_CONTEXT):
            skipped.append({'file': str(path.relative_to(ROOT)), 'line': ln,
                            'reason': 'not a statement about the report suite'})
            continue
        n = int(m.group(1))
        rec = {'file': str(path.relative_to(ROOT)), 'line': ln, 'stated': n}
        if 'quote:' in low or 'used to' in low:
            skipped.append(rec)
            continue
        claims.append(rec)
        if n != real:
            stale.append(rec)

RESULT['claims_checked'] = len(claims)
RESULT['claims'] = claims
RESULT['quoted_corrections_skipped'] = skipped
RESULT['stale'] = stale

# --- assertions -------------------------------------------------------
# 1. the count is what the runner runs
assert real == 74, f'the verifier count changed to {real}; update the prose'
# 2. every stated count agrees with it
assert stale == [], f'stale verifier count in prose: {stale}'
# 3. the check actually found claims; a sweep over zero lines would pass
#    vacuously and report nothing, which is the failure this whole report is
#    about
assert len(claims) >= 4, f'only {len(claims)} claims found; sweep may be broken'

# --- evidence flags must be computed, not written ----------------------
# Five verifiers emitted `'matches': True` in their JSON without any comparison
# producing it. The assertions above each were real, so no claim was false --
# but the evidence file stated a match that no code computed, which is the same
# shape of defect as the `desync` counter: a value that cannot be false.
LITERAL_FLAGS = ('matches', 'verified', 'ok', 'passed')
unbacked = []
for path in sorted(HERE.glob('verify_*.py')):
    lines = path.read_text().splitlines()
    for i, line in enumerate(lines):
        for flag in LITERAL_FLAGS:
            for lit in (f"'{flag}': True", f'"{flag}": True'):
                if lit in line:
                    window = '\n'.join(lines[max(0, i-14):i])
                    if not re.search(r'assert\s+\w+\s*==', window):
                        unbacked.append({'file': path.name, 'line': i+1,
                                         'text': line.strip()[:80]})
RESULT['unbacked_literal_flags'] = unbacked
assert unbacked == [], f'evidence flag written as a literal: {unbacked}'

RESULT['conclusion'] = (
    f'{real} verifier pairs are listed by the runner and present on disk. '
    f'{len(claims)} statements of a verifier count across the tree all agree '
    f'with it. The figure had been stated as 45 in five places; that drift is '
    'now caught here rather than corrected by hand.')
RESULT['not_claimed'] = [
    'that every number in every document is checked; only the verifier count is',
    'that a document cannot state a wrong count in different words; this '
    'matches the phrasings the tree actually uses',
]

text = json.dumps(RESULT, indent=2, sort_keys=True)+'\n'
OUT.write_text(text)
print(text, end='')
