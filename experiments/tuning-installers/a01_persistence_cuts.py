"""Injected cuts inside actual persistent worker; hypothetical storage outcomes.

A cut is a harness stop, not an ECU response. Partial masks are test inputs,
not a claim about this EEPROM's physical write atomicity or erase behavior.
"""
import json

from a01_m32r_replay import Machine
from a01_programming_model import ScriptedPersistent, explicit_test_ram


class InjectedCut(Exception):
    pass


class CutPersistent(ScriptedPersistent):
    def __init__(self, initial, *, cut_write, mask):
        super().__init__({i: initial if i in (2, 66) else 0 for i in range(256)})
        self.cut_write, self.mask = cut_write, mask
        self.count = 0

    def write(self, cpu):
        self.count += 1
        if self.count != self.cut_write:
            return super().write(cpu)
        index, requested = cpu.r[4], cpu.r[5] & 0xffff
        old = self.words[index]
        self.words[index] = (old & (~self.mask & 0xffff)) | (requested & self.mask)
        raise InjectedCut('explicit host interruption at persistent write')


def case(*, requested, cut_write, mask):
    if requested not in (0x69, 0x96) or cut_write not in (1, 2):
        raise ValueError('reviewed marker transition required')
    if type(mask) is not int or not 0 <= mask <= 0xffff:
        raise ValueError('explicit word mask required')
    old = 0x96 if requested == 0x69 else 0x69
    store = CutPersistent(old, cut_write=cut_write, mask=mask)
    ram = explicit_test_ram()
    ram[0x200 if requested == 0x69 else 0x1e4] = 1
    cpu = Machine(ram, ranges=('final_worker',), hooks=store.hooks())
    try:
        cpu.run(0x23f0)
    except InjectedCut:
        pass
    else:
        raise ValueError('requested cut not reached')
    boot = Machine({0x34a: 0, 0x34b: 0}, ranges=('boot_markers',), hooks=store.hooks())
    endpoint = boot.run(0x184, stops=(0x52cc,))
    return {'requested': requested, 'cut_write': cut_write, 'applied_mask': mask,
            'persistent_pair': [store.words[2], store.words[66]],
            'forced_programming': endpoint == 0x52cc,
            'marker_error_flags': [boot.read(0x80834b),
                                   boot.read(0x80834a)]}


def audit():
    return {'schema': 1, 'evidence_kind': 'injected persistence cuts, target worker and boot selector',
            'cases': [case(requested=value, cut_write=n, mask=mask)
                      for value in (0x69, 0x96) for n in (1, 2)
                      for mask in (0, 0xffff, 0x000f, 0x00f0)],
            'assumptions': ['injected write outcome masks, not measured EEPROM behavior',
                            'fresh reset-selector machine with retained storage',
                            'does not establish reachability through complete reset startup'],
            'hardware_access': False}


if __name__ == '__main__':
    print(json.dumps(audit(), indent=2))
