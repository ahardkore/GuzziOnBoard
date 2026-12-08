"""Isolated EEPROM transaction fault model, not a physical ECU implementation.

No serial/socket/file writer, vendor execution, ECU transport or automatic recovery.
The byte-array controller is an explicitly assumed model, not discovered hardware.
"""
import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path


FAULTS = frozenset({'none', 'timeout_before_write', 'timeout_after_write', 'power_cut_after_write',
                    'drop_write', 'wrong_readback', 'cancel_before_write', 'preimage_changed',
                    'cancel_before_final_check', 'final_read_error', 'late_external_change', 'forged_reads'})


class ModelFault(Exception):
    pass


@dataclass(frozen=True)
class Receipt:
    status: str
    attempted: tuple
    confirmed: tuple
    reason: str


class MemoryModel:
    """Test-only persistent memory, deliberately without a hardware adapter API."""
    def __init__(self, original, target, fault='none', at=0):
        if fault not in FAULTS or type(at) is not int or at < 0:
            raise ValueError('Unknown fault or invalid fault position')
        self.memory = bytearray(original)
        self.target = target
        self.fault = fault
        self.at = at
        self.powered = True
        self.attempts = 0

    def apply_byte(self, offset, value):
        step = self.attempts
        self.attempts += 1
        selected = step == self.at
        if selected and self.fault == 'timeout_before_write':
            raise ModelFault('timeout_before_write')
        if not (self.fault == 'forged_reads' or (selected and self.fault == 'drop_write')):
            self.memory[offset] = value
        if selected and self.fault in ('timeout_after_write', 'power_cut_after_write'):
            self.powered = self.fault != 'power_cut_after_write'
            raise ModelFault(self.fault)

    def observe_byte(self, offset):
        if not self.powered:
            raise ModelFault('powered_off')
        if self.fault == 'forged_reads':
            return self.target[offset]
        value = self.memory[offset]
        if self.fault == 'wrong_readback' and self.attempts - 1 == self.at:
            value ^= 1
        return value

    def observe_final(self):
        if not self.powered or self.fault == 'final_read_error':
            raise ModelFault('final_read_unavailable')
        if self.fault == 'forged_reads':
            return self.target
        if self.fault == 'late_external_change':
            self.memory[-1] ^= 1
        return bytes(self.memory)


def transact(model, original, target):
    """Reference host logic under modeled observations; no retry/rollback fiction."""
    if not isinstance(original, bytes) or not isinstance(target, bytes) or not original or len(original) != len(target):
        raise ValueError('Expected nonempty, equal-sized immutable images')
    if model.target != target:
        raise ValueError('Model target differs from transaction target')
    if bytes(model.memory) != original:
        return Receipt('rejected', (), (), 'preimage_mismatch')
    changes = [offset for offset, (before, after) in enumerate(zip(original, target)) if before != after]
    attempted, confirmed = [], []
    for step, offset in enumerate(changes):
        if model.fault == 'cancel_before_write' and step == model.at:
            return Receipt('cancelled', tuple(attempted), tuple(confirmed), 'cancelled_before_next_write')
        attempted.append(offset)
        try:
            model.apply_byte(offset, target[offset])
            if model.observe_byte(offset) != target[offset]:
                return Receipt('unverified', tuple(attempted), tuple(confirmed), 'byte_readback_mismatch')
        except ModelFault as exc:
            return Receipt('unverified', tuple(attempted), tuple(confirmed), str(exc))
        confirmed.append(offset)
    if model.fault == 'cancel_before_final_check':
        return Receipt('cancelled', tuple(attempted), tuple(confirmed), 'cancelled_before_final_check')
    try:
        if model.observe_final() != target:
            return Receipt('unverified', tuple(attempted), tuple(confirmed), 'full_readback_mismatch')
    except ModelFault as exc:
        return Receipt('unverified', tuple(attempted), tuple(confirmed), str(exc))
    return Receipt('verified_in_model', tuple(attempted), tuple(confirmed), 'all_modeled_observations_equal')


def run_case(fault, at=0):
    original = bytes(range(32))
    desired = bytearray(original)
    for offset in (2, 7, 13):
        desired[offset] ^= 0x55
    desired = bytes(desired)
    model = MemoryModel(original, desired, fault, at)
    if fault == 'preimage_changed':
        model.memory[-1] ^= 1
    result = transact(model, original, desired)
    actual = bytes(model.memory)
    return {'fault': fault, 'at_changed_byte': at, 'host_status': result.status,
            'reason': result.reason, 'attempted_offsets': list(result.attempted),
            'confirmed_offsets': list(result.confirmed),
            'model_oracle_target_equal': actual == desired,
            'model_oracle_original_equal': actual == original,
            'model_oracle_sha256': hashlib.sha256(actual).hexdigest(),
            'observational_gap': result.status == 'verified_in_model' and actual != desired}


def matrix():
    cases = [run_case(fault, at) for fault in
             ('timeout_before_write', 'timeout_after_write', 'power_cut_after_write',
              'drop_write', 'wrong_readback', 'cancel_before_write') for at in range(3)]
    cases += [run_case(fault) for fault in ('none', 'preimage_changed', 'cancel_before_final_check',
                                          'final_read_error', 'late_external_change', 'forged_reads')]
    return {'schema_version': 1, 'mode': 'simulation-only',
            'scope': 'synthetic 32-byte EEPROM state and three changed bytes, not physical behavior',
            'source_relation': 'host acceptance design motivated by pinned EcmSpy verification paths; not an emulator',
            'cases': cases, 'case_count': len(cases),
            'observational_gaps': sum(case['observational_gap'] for case in cases),
            'automatic_retries': False, 'automatic_rollback': False,
            'hardware_validation_claimed': False, 'programming_authorized': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    result = matrix()
    if args.check:
        if result != json.loads(args.check.read_text()):
            parser.exit(1, 'Transaction simulation differs from saved evidence\n')
        print('Transaction simulation matches saved evidence')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
