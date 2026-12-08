"""Target transmit-register sequence with explicitly supplied service events.

No claim of actual UART clock, IRQ delivery, echo matching or electrical I/O.
"""
import hashlib
import json
from pathlib import Path

from a01_m32r_replay import BASE
from a01_session_replay import SessionExperiment, frame, session_functions

FIXTURE = Path(__file__).with_name('a01-transport-functions.json')
FIXTURE_SHA256 = '1f348334c46a1420952239734fb92f15a898b1ce7d2c3365ef688f0cf1f9d67e'


def transport_functions():
    raw = FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIXTURE_SHA256:
        raise ValueError('unreviewed transport fixture')
    return {**session_functions(), **json.loads(raw)['functions']}


class TransportExperiment(SessionExperiment):
    def instruction_functions(self):
        return transport_functions()

    def boot_exchange(self, raw, *, completion_events=256):
        if type(raw) is not bytes or not raw:
            raise ValueError('explicit nonempty bytes required')
        if type(completion_events) is not int or not 0 <= completion_events <= 256:
            raise ValueError('bounded explicit completion-event count required')
        cpu = self.cpu
        if cpu.read(BASE+0x1d8):
            raise ValueError('transmission still active')
        for offset in (0x71c, 0x1ce, 0x66f):
            cpu.write(BASE+offset, 0)
        before = len(self.uart_writes)
        for byte in raw:
            cpu.r[4] = byte
            cpu.run(0x1b7c)
        if not cpu.read(BASE+0x1ce):
            return None
        # Executes parser, reply builder and first transmit-register write.
        cpu.run(0x48f8)
        cpu.write(BASE+0x1ce, 0)  # Cleanup observed in RX wrapper 1A58..1A5C.
        if cpu.read(BASE+0x66f):
            return None
        length = cpu.read(BASE+0x65c)
        expected = bytes(cpu.read(BASE+0x65b+i) for i in range(length))
        events = 0
        while cpu.read(BASE+0x1d8) and events < completion_events:
            # This is an explicit scheduling input, NOT a generated UART IRQ.
            cpu.run(0x1a64, stops=(0x1b00,))
            events += 1
        writes = self.uart_writes[before:]
        if any(w['width'] != 2 or not 0 <= w['value'] <= 255 for w in writes):
            raise ValueError('unexpected UART register write')
        return {'request': raw.hex(), 'reply_buffer': expected.hex(),
                'register_bytes': bytes(w['value'] for w in writes).hex(),
                'supplied_completion_events': events,
                'tx_active': bool(cpu.read(BASE+0x1d8)),
                'interframe_counter': cpu.read(BASE+0x71c),
                'hardware_access': False}


def boot(image):
    x = TransportExperiment(image, diagnostic_ready=False)
    x.application_request(frame(0xfe, [0x72]))
    x.application_request(frame(0x7d, [1, 2, 80, 71, 77]))
    x.application_request(frame(0x7d, [1, 3, 45, 70, 73]))
    if x.handoff() != 0x52cc:
        raise ValueError('application entry failed')
    x.initialize_boot_inputs()
    return x


def audit(image):
    x = boot(image)
    exchanges = [x.boot_exchange(frame(0x7e, payload)) for payload in
                 ([1, 2], [1, 3, 0, 0], [1, 11, 0, 0, 0, 255, 255, 255],
                  [1, 14, 1, 144], [1, 1, 1], [1, 4, 255])]
    if any(e['register_bytes'] != e['reply_buffer'] or e['tx_active'] for e in exchanges):
        raise ValueError('transmit sequence differs from target-built buffer')
    return {'schema': 1, 'fixture_sha256': FIXTURE_SHA256,
            'evidence_kind': 'target UART-register write sequence, explicit service events',
            'exchanges': exchanges,
            'limitations': ['explicit expired receive timers and service scheduling',
                            'no actual ISR/echo/timer/baud/electrical behavior',
                            'boot initialization remains supplied',
                            'not complete tuner session over physical UART']}


if __name__ == '__main__':
    from honda_writer_audit import inputs
    _, image = inputs()
    print(json.dumps(audit(image), indent=2))
