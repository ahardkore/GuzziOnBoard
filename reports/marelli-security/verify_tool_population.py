"""The denominator: which archives are in the population, and why.

Every coverage fraction in this report is written against a denominator of 20,
and that number has been mis-stated once already. It is load-bearing: "19 of 20
PES have no wide store" is only meaningful if the 20 is the right set, and
"GearSpeed is the twentieth" is only true if GearSpeed is actually in it.

The archive set is not the population. There are 23 archives on disk, of which
two carry no PE at all (an FTDI driver set and a log converter) and one is a
bench signal generator that drives a phonic wheel rather than an ECU. That
leaves 20 executables, and they partition three ways:

  12 family tools   -- IAW* tools that build request frames into a global
   5 no-frame tools -- the three 15x tools, AdapterTest, GearSpeed
   3 big tools      -- GuzziDiag, GuzziCanDiag, IAWDiag

The "no-frame" group is a statement about globals, not about capability: three
of those five send address-bearing frames (see the range-frame verifier), and
AdapterTest sends a test string. GearSpeed imports no serial API at all.

The point of pinning this is that the membership decides the arithmetic, so a
tool silently joining or leaving the population would otherwise turn a true
fraction into a false one without any verifier noticing.
"""
import glob
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name('tool-population-results.json')

ARCHIVES = sorted(os.path.basename(p)[:-4]
                  for p in glob.glob(str(ROOT/'vendor/guzzidiag/tools/*.zip')))

# Archives that carry no PE: checked below, not merely asserted.
NO_PE = {
    'CDM-v2.12.36.20-WHQL-Certified': 'FTDI driver set, no executable',
    'ZT2CSVToLogWorksDIF_V0.71': 'log converter, no executable',
}
# An executable that is deliberately outside the population.
OUTSIDE = {
    'RPMSensorEmu_V0.17': 'bench signal generator; drives a phonic wheel, '
                          'not an ECU',
}

FAMILY = [
    'IAW5AMEEPROMTool_V0.04', 'IAW5xReader_V0.28', 'IAW5xWriter_V0.24',
    'IAW7SMEEPROMTool_V0.01', 'IAW7SMReader_V0.03', 'IAW7SMWriter_V0.08',
    'IAWMBC1Reader_V0.01', 'IAWMIUG3EEPROMTool_V0.02', 'IAWMIUG3Reader_V0.05',
    'IAWMIUG3Writer_V0.06', 'IAWMIUReader_V0.01', 'IAWMIUWriter_V0.01',
]
NO_FRAME = [
    'IAW15xEEPROMTool_V0.04', 'IAW15xReader_V0.68', 'IAW15xWriter_V0.27',
    'AdapterTest_V1.01', 'GearSpeed_V1.55',
]
BIG = ['GuzziCanDiag_V0.02', 'GuzziDiag_V0.61', 'IAWDiag_V0.52']

POPULATION = FAMILY + NO_FRAME + BIG


def has_pe(archive):
    import zipfile
    with zipfile.ZipFile(ROOT/'vendor/guzzidiag/tools'/f'{archive}.zip') as z:
        return any(n.lower().endswith('.exe') for n in z.namelist())


RESULT = {'static_only': True}

# --- the archive set ---------------------------------------------------
RESULT['archives_total'] = len(ARCHIVES)
RESULT['archives'] = ARCHIVES
RESULT['archives_without_pe'] = {a: why for a, why in NO_PE.items()}
RESULT['executables_total'] = len(ARCHIVES) - len(NO_PE)
RESULT['executables_outside_population'] = OUTSIDE

# --- the population ----------------------------------------------------
RESULT['population'] = {'family': FAMILY, 'no_frame': NO_FRAME, 'big': BIG}
RESULT['population_size'] = len(POPULATION)
RESULT['partition'] = {'family': len(FAMILY), 'no_frame': len(NO_FRAME),
                       'big': len(BIG)}

# --- the fractions the report quotes ----------------------------------
# The four "no-frame" tools the store census actually covers are read from
# that census rather than restated here, so the numerator cannot drift away
# from the evidence it is supposed to summarise.
_census = json.loads(
    (Path(__file__).with_name('send-path-store-census-results.json')).read_text())
_census_tools = set(_census['tools'])
assert _census_tools <= set(NO_FRAME), _census_tools - set(NO_FRAME)
wide_negative = FAMILY + BIG + sorted(_census_tools)
RESULT['no_wide_store'] = {
    'numerator': len(wide_negative),
    'denominator': len(POPULATION),
    'fraction': f'{len(wide_negative)}/{len(POPULATION)}',
    'excluded_tool': 'GearSpeed_V1.55',
    'excluded_because': 'imports no serial API at all, so it has no ECU '
                        'transport for a store census to describe',
}

# GearSpeed is worth stating carefully, because the loose version of this claim
# is false: it DOES import WriteFile. What it does not import is any of the
# serial-port APIs, so its WriteFile calls reach a .ini file and a log, not a
# COM port. The store census asks whether a wide store lands in a buffer that
# gets transmitted to an ECU; with no port there is no such buffer to ask
# about. The distinction is tested here rather than asserted.
import zipfile as _zip
import pefile as _pe
with _zip.ZipFile(ROOT/'vendor/guzzidiag/tools/GearSpeed_V1.55.zip') as _z:
    _exe = next(n for n in _z.namelist() if n.lower().endswith('.exe'))
    _pef = _pe.PE(data=_z.read(_exe), fast_load=True)
_pef.parse_data_directories(
    directories=[_pe.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
_imports = {i.name.decode() for m in _pef.DIRECTORY_ENTRY_IMPORT
            for i in m.imports if i.name}
_SERIAL = {'SetupComm', 'SetCommState', 'SetCommTimeouts', 'ClearCommError',
           'EscapeCommFunction', 'GetCommState', 'PurgeComm', 'SetCommMask'}
assert 'WriteFile' in _imports, 'GearSpeed expected to import WriteFile'
assert not (_SERIAL & _imports), _SERIAL & _imports
RESULT['gear_speed_imports'] = {
    'writefile': 'WriteFile' in _imports,
    'serial_apis': sorted(_SERIAL & _imports),
    'reading': 'WriteFile reaches a .ini file and the log; no serial API is '
               'imported, so there is no port and no ECU buffer',
}

# --- assertions --------------------------------------------------------
# 1. every archive is accounted for exactly once, as a PE or an explained
#    non-PE. No archive may go unmentioned.
unaccounted = [a for a in ARCHIVES if a not in POPULATION
               and a not in NO_PE and a not in OUTSIDE]
assert unaccounted == [], unaccounted
overlap = (set(POPULATION) & set(NO_PE)) | (set(POPULATION) & set(OUTSIDE))
assert overlap == set(), overlap

# 2. the no-PE claim is tested, not trusted: those archives really have no .exe
for a in NO_PE:
    assert not has_pe(a), f'{a} claimed to carry no executable but does'

# 3. the executables that are not in the population are the ones we say, and
#    they do carry an executable
for a in OUTSIDE:
    assert has_pe(a), f'{a} listed as an executable outside the population'
assert set(OUTSIDE) <= set(ARCHIVES)

# 4. the partition is disjoint and complete over the population
assert len(set(FAMILY) & set(NO_FRAME)) == 0
assert len(set(FAMILY) & set(BIG)) == 0
assert len(set(NO_FRAME) & set(BIG)) == 0
assert len(set(POPULATION)) == len(POPULATION), 'duplicate in population'
assert len(POPULATION) == 20, len(POPULATION)

# 5. the arithmetic quoted in the report holds in both directions
assert len(ARCHIVES) - len(NO_PE) - len(OUTSIDE) == len(POPULATION)
assert len(wide_negative) == 19
assert len(wide_negative) + 1 == len(POPULATION)   # GearSpeed is the +1

# 6. and every member is a real archive on disk
for a in POPULATION:
    assert a in ARCHIVES, a

RESULT['conclusion'] = (
    '23 archives hold 20 executables that form the population (12 family + 5 '
    'no-frame + 3 big), one executable outside it (RPMSensorEmu, a bench signal '
    'generator) and two archives with no PE (an FTDI driver set and a log '
    'converter). The quoted fraction 19/20 is 12 family + 3 big + 4 no-frame '
    'tools, with GearSpeed the twentieth because it imports no serial API (it '
    'does import WriteFile, for a .ini file and the log). Every '
    'archive is accounted for exactly once, and the no-PE and outside-population '
    'claims are tested by looking inside the archives rather than trusted.')
RESULT['not_claimed'] = [
    'that 20 is the right population for any question other than the ones this '
    'report asks; it is the set of tools that ship alongside GuzziDiag and '
    'carry a PE',
    'that RPMSensorEmu lacks ECU capability; it was excluded for what it does, '
    'not for what it fails to do',
    'that the two non-PE archives are irrelevant to the project; they are '
    'relevant, they are simply not executables',
]

text = json.dumps(RESULT, indent=2, sort_keys=True)+'\n'
OUT.write_text(text)
print(text, end='')
