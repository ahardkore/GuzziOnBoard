"""Pinned tuner source -> real formatter/parser -> target byte-receiver replay.

The downloaded application's drivers/imports/main are never executed. Scheduler,
UART register sink, flash controller and EEPROM remain explicit model services.
"""
import ast
from collections import Counter
import hashlib
import json

from a01_m32r_replay import BASE
from a01_programming_model import ScriptedFlash
from a01_session_replay import SessionExperiment, FIXTURE_SHA256
from honda_writer_audit import inputs, load_selected


def tuner_functions(source):
    ns = load_selected(source)  # Verifies exact reviewed source before AST execution.
    cls = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef)
               and n.name == 'HondaECU')
    names = {'do_init_write', 'do_erase', 'do_post_write'}
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    if {n.name for n in methods} != names:
        raise ValueError('incomplete tuner method selection')
    exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])),
                 '<pinned-tuner-session-methods>', 'exec'), ns)
    return ns


class Bridge:
    def __init__(self, source, image, *, service_passes=3, target_factory=SessionExperiment):
        self.functions = tuner_functions(source)
        self.target = target_factory(image, diagnostic_ready=False)
        ends = [int.from_bytes(image[i:i+4], 'big') for i in range(0x528c, 0x52b0, 4)]
        self.flash = ScriptedFlash(image, sector_ends=ends)
        self.target.cpu.hooks.update(self.flash.hooks())
        self.entered = False
        self.service_passes = service_passes
        self.exchanges = []

    def send_command(self, kind, payload, **kwargs):
        return self.functions['send_command'](self, kind, payload, **kwargs)

    def send(self, message, ml):
        if len(self.exchanges) >= 5000:
            raise ValueError('source request budget exhausted')
        raw = bytes(message)
        if raw[0] in (0xfe, 0x7d) and not self.entered:
            reply = self.target.application_request(raw)
            if self.target.cpu.read(BASE-13810):
                if self.target.enter_programming() != 0x52cc:
                    raise ValueError('application handoff did not reach programming entry')
                self.entered = True
        elif raw[0] == 0x7e and self.entered:
            reply = self.target.boot_request(raw)
            self.target.service(self.service_passes)
        else:
            raise ValueError('outside reviewed source transport phase')
        self.exchanges.append({'request': raw.hex(),
                               'reply': None if reply is None else reply.hex(),
                               'markers_after_service': [self.target.persistent.words[2],
                                                         self.target.persistent.words[66]]})
        return reply


def audit(source, image):
    bridge = Bridge(source, image)
    ns = bridge.functions
    bridge.send_command([0xfe], [0x72], retries=0)  # Byte call selected from source init().
    ns['do_init_write'](bridge)
    ns['do_erase'](bridge)
    ns['do_write_flash'](bridge, image)
    before_verify = [bridge.target.persistent.words[2], bridge.target.persistent.words[66]]
    ns['do_post_write'](bridge)
    exchanges = bridge.exchanges
    counts = Counter(bytes.fromhex(x['request'])[3] for x in exchanges
                     if bytes.fromhex(x['request'])[0] == 0x7e)
    sparse = [x for x in exchanges if bytes.fromhex(x['request'])[3] not in (6, 8)]
    last_keepalive = next(x for x in reversed(exchanges) if bytes.fromhex(x['request'])[3] == 8)
    return {'schema': 1, 'evidence_kind': 'pinned source formatter/parser plus target-instruction byte replay',
            'image_sha256': hashlib.sha256(image).hexdigest(),
            'session_fixture_sha256': FIXTURE_SHA256,
            'source_sha256': hashlib.sha256(source).hexdigest(),
            'source_methods': ['do_init_write', 'do_erase', 'do_write_flash', 'do_post_write'],
            'exchanges': len(exchanges), 'boot_command_counts': {str(k): counts[k] for k in sorted(counts)},
            'application_handoff_reached': bridge.entered,
            'nonbulk_exchanges': sparse, 'last_keepalive': last_keepalive,
            'markers_after_writer_before_verify': before_verify,
            'output_sha256': hashlib.sha256(bridge.flash.data).hexdigest(),
            'output_equals_input': bytes(bridge.flash.data) == image,
            'assumptions': ['selected RAM starts zero; FE72 wake executed; not complete reset',
                            'idle gaps and expired boot timers explicitly supplied',
                            'three worker passes after every boot request; not measured timing',
                            'scripted ready/program/poll/read/erase and atomic EEPROM word services',
                            'boot-entry initialization at 52CC not executed',
                            'complete target reply buffers used; UART electrical delivery not modeled'],
            'hardware_access': False, 'captured_traffic': False,
            'electrical_recovery_established': False}


if __name__ == '__main__':
    print(json.dumps(audit(*inputs()), indent=2))
