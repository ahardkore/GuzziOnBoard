"""Run every Buell DDFI research test without permitting an unreported skipped pass.

No ECU/device access. Test modules use documented local reference inputs; missing
public inputs remain errors. The only permitted skip is a deferral that names the
proprietary assembly it needs (see vendor_artifacts.py); those are reported in
`deferred`, never counted as passes. JSON results report this model's scope,
never hardware readiness.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import resource
import sys
import time
import unittest

HERE = Path(__file__).resolve().parent


# The one deferral reason a check may carry when a proprietary assembly is absent.
VENDOR_SKIP_PREFIX = 'proprietary installer not present'


def test_modules(root=HERE):
    return sorted(p.stem for p in root.glob('test_*.py')
                  if p.name.startswith(('test_buell_',)))


def vendor_deferrals(result):
    return [{'test': test.id(), 'reason': text} for test, text in result.skipped
            if text.startswith(VENDOR_SKIP_PREFIX)]


def disposition(*, planned, run, failures, errors, skipped, expected_failures, unexpected_successes):
    values = (planned, run, failures, errors, skipped, expected_failures, unexpected_successes)
    if any(type(v) is not int or v < 0 for v in values):
        raise ValueError('explicit nonnegative test counts required')
    return ('passed_within_declared_model' if planned > 0 and run == planned
            and not any(values[2:]) else 'not_passed')


def evidence_paths(root=HERE):
    return sorted(p for p in root.glob('*.json')
                  if p.name.startswith(('buell-',)) and
                  p.name.endswith(('-evidence.json', '-inputs.json', '-search.json', '-functions.json')))


def run():
    names = test_modules()
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    planned = suite.countTestCases()
    start = time.perf_counter()
    cpu_before = resource.getrusage(resource.RUSAGE_SELF)
    children_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    result = unittest.TextTestRunner(stream=sys.stderr, verbosity=1).run(suite)
    after = resource.getrusage(resource.RUSAGE_SELF)
    children_after = resource.getrusage(resource.RUSAGE_CHILDREN)
    deferred = vendor_deferrals(result)
    counts = {'planned': planned, 'run': result.testsRun, 'failures': len(result.failures),
              'errors': len(result.errors), 'skipped': len(result.skipped)-len(deferred),
              'expected_failures': len(result.expectedFailures),
              'unexpected_successes': len(result.unexpectedSuccesses),
              'deferred_tests': len(deferred)}
    status = disposition(**{k: v for k, v in counts.items() if k != 'deferred_tests'})
    if status == 'passed_within_declared_model' and deferred:
        status = 'passed_with_declared_deferral'
    artifacts = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in evidence_paths()}
    return {'schema': 1, 'recorded_at_utc': datetime.now(timezone.utc).isoformat(),
            'scope': 'Buell DDFI offline research contracts, not device readiness; '
                     'vendor-only IL deferred when the installer is absent',
            'status': status, 'counts': counts, 'modules': names, 'deferred': deferred,
            'payload_mode': ('synthetic-payload' if (HERE / 'fixtures/synthetic-ecmspy-payload/manifest.json').is_file()
                             and not (HERE.parents[1] / 'EcmSpy_Mono_2.0-Setup.exe').is_file()
                             else 'vendor-installer'),
            'evidence_file_sha256': artifacts,
            'code_file_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in sorted(HERE.glob('*.py'))
                                 if p.name.startswith(('buell_', 'test_buell_'))
                                 or p.name in ('synthetic_payload.py', 'vendor_artifacts.py')},
            'elapsed_seconds': round(time.perf_counter()-start, 3),
            'self_cpu_seconds': round(after.ru_utime+after.ru_stime-
                                      cpu_before.ru_utime-cpu_before.ru_stime, 3),
            'child_cpu_seconds': round(children_after.ru_utime+children_after.ru_stime-
                                       children_before.ru_utime-children_before.ru_stime, 3),
            'self_peak_rss_kib_linux': after.ru_maxrss,
            'child_peak_rss_kib_linux': children_after.ru_maxrss,
            'failure_test_ids': [test.id() for test, _ in result.failures+result.errors],
            'skipped_test_ids': [test.id() for test, text in result.skipped
                                 if not text.startswith(VENDOR_SKIP_PREFIX)],
            'boundaries': {'physical_ecu_behavior': 'unknown',
                           'calibration_integrity_rule': 'unknown',
                           'exact_full_version_applicability': 'not established',
                           'ecu_interpolation_and_repeated_knots': 'unknown',
                           'selected_upstream_python_methods': 'executed with in-memory stubs',
                           'programming_authorized': False},
            'hardware_access': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='explicit local JSON result file; default stdout')
    args = parser.parse_args()
    if args.output and (args.output.resolve() in {p.resolve() for p in evidence_paths()}
                        or args.output.suffix == '.py'):
        parser.error('output must not overwrite research source or input evidence')
    report = run()
    text = json.dumps(report, indent=2)+'\n'
    if args.output:
        args.output.write_text(text)
    else:
        print(text, end='')
    return 0 if report['status'].startswith('passed_') else 1


if __name__ == '__main__':
    raise SystemExit(main())
