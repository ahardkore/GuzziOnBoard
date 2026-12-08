"""Which proprietary vendor installers this checkout has, for explicit deferral.

The four installers are not redistributable and have no public host. Checks that
need their PE/CLR assemblies (IL extraction, payload resources, installers'
own evidence) defer with this reason instead of inventing bytes; everything whose
declarations can be rebuilt runs against the labelled synthetic payload in
``fixtures/synthetic-ecmspy-payload``.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAMES = ('EcmSpy_Mono_2.0-Setup.exe', 'SetupRexxer-EVO-User.exe',
         'SetupTunerProFree_v6_0_540.exe', 'SetupTunerProRT_v6_0_540.exe')


def missing(root=ROOT):
    return [name for name in NAMES if not (Path(root) / name).is_file()]


def reason(root=ROOT):
    names = missing(root)
    if not names:
        return ''
    return 'proprietary installer not present: ' + ', '.join(names)
