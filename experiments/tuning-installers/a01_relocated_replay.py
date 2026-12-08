"""Execute byte-bound initializer at its copied RAM addresses, offline only."""
import hashlib
import json

from a01_disassembly import IMAGE_SHA256
from a01_m32r_replay import BASE
from a01_startup_replay import initialize, replay, startup_functions

DELTA = 0x8026c4
SOURCE_START = 0x1940
SOURCE_END = 0x5200


def prepare(cpu, image, *, scripted_eeprom=True):
    if hashlib.sha256(image).hexdigest() != IMAGE_SHA256:
        raise ValueError('unreviewed image')
    functions = {k: v for k, v in startup_functions().items() if k != 'relocation_tail'}
    cpu.install_relocated(functions, source_start=SOURCE_START,
                          source_end=SOURCE_END, delta=DELTA)
    for address in (0x3ff30, *range(0x3ff50, 0x3ff56)):
        cpu.memory[address] = image[address]
    if scripted_eeprom:
        # Only leaf invoked by the initializer. Explicit hypothetical EEPROM.
        cpu.hooks[0x4120+DELTA] = cpu.hooks[0x4120]


def run_case(image, *, inherited_mode, ram_fill):
    if type(inherited_mode) is not int or inherited_mode not in (0, 1):
        raise ValueError('explicit inherited mode bit required')
    results = []
    for relocated in (False, True):
        cpu, report = replay(image, gate_7e0=1, gate_708=0, ram_fill=ram_fill)
        if report['endpoint'] != 0x4684+DELTA:
            raise ValueError('entry gate did not reach initializer')
        cpu.write(BASE+0x6fc, 1)
        cpu.write(BASE+0x1c8, inherited_mode)
        prior = cpu.steps
        if relocated:
            prepare(cpu, image)
            endpoint = cpu.run(0x4684+DELTA, stops=(0x4800+DELTA,), trace=True)
        else:
            # Same explicit ROM constants and scripted leaf as relocated case.
            endpoint = initialize(cpu, image)
        results.append({'relocated': relocated, 'endpoint': endpoint,
                        'initializer_instruction_words': cpu.steps-prior,
                        'calls': cpu.calls[:],
                        'ram_sha256': hashlib.sha256(bytes(cpu.read(i) for i in
                                                       range(0x804000, 0x80a000))).hexdigest(),
                        'state': {hex(i): cpu.read(BASE+i) for i in
                                  (6, 8, 0x34f, 0x350, 0x66e, 0x6fc, 0x714,
                                   0x718, 0x1e9, 0x346)}})
    if results[0]['ram_sha256'] != results[1]['ram_sha256']:
        raise ValueError('logical and relocated RAM differ')
    if results[1]['calls'] != [pc+DELTA for pc in results[0]['calls']]:
        raise ValueError('relative call provenance mismatch')
    return {'inherited_mode': inherited_mode, 'ram_fill': ram_fill,
            'ram_equal': True, 'runs': results}


def audit(image):
    return {'schema': 1,
            'evidence_kind': 'copied-byte-bound RAM initializer execution with scripted EEPROM',
            'image_sha256': IMAGE_SHA256, 'relocation_delta': DELTA,
            'entry': 0x4684+DELTA, 'worker_loop': 0x4800+DELTA,
            'cases': [run_case(image, inherited_mode=mode, ram_fill=fill)
                      for mode in (0, 1) for fill in (0, 0xa5)],
            'assumptions': ['explicit successful startup-tail gate samples',
                            'explicit inherited RAM and mode',
                            'EEPROM BD/BE/BF reads are scripted zero',
                            'stack is the preexisting explicit interpreter stack'],
            'not_executed': ['52CC..5488 privileged/peripheral setup',
                             'worker loop and real interrupts',
                             'UART delivery and electrical recovery'],
            'hardware_access': False}


if __name__ == '__main__':
    from honda_writer_audit import inputs
    _, image = inputs()
    print(json.dumps(audit(image), indent=2))
