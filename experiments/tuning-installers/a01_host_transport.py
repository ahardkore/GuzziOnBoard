"""Pinned raw serial send() with a bounded, deterministic in-memory byte pipe.

No driver imports, USB handles, serial ports, real clock or downloaded app main.
Pipe fragmentation, echo and timeout samples are explicit invented test inputs.
"""
import ast
from collections import Counter, deque
import hashlib
import json

from a01_tuner_bridge import Bridge, tuner_functions
from a01_unified_replay import UnifiedExperiment


class VirtualClock:
    def __init__(self, step=0.0001):
        if type(step) not in (int, float) or not 0 < step <= 1:
            raise ValueError('bounded positive virtual clock step required')
        self.step = step
        self.now = 0.0

    def time(self):
        self.now += self.step
        return self.now

    def sleep(self, seconds):
        if type(seconds) not in (int, float) or seconds < 0:
            raise ValueError('nonnegative virtual sleep required')
        self.now += seconds


def transport_methods(source):
    ns = tuner_functions(source)  # Checks pinned source bytes before AST selection.
    cls = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef)
               and n.name == 'HondaECU')
    selected = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == 'send']
    if len(selected) != 1:
        raise ValueError('exactly one raw send method required')
    exec(compile(ast.fix_missing_locations(ast.Module(body=selected, type_ignores=[])),
                 '<pinned-raw-serial-send>', 'exec'), ns)
    ns['time'] = VirtualClock()
    return ns


class BytePipe:
    def __init__(self, responder, *, chunks=(4096,), echo='exact'):
        if (type(chunks) is not tuple or not chunks or
                any(type(n) is not int or not 0 <= n <= 4096 for n in chunks) or
                echo not in ('exact', 'corrupt', 'absent')):
            raise ValueError('explicit bounded chunk/echo policy required')
        self.responder, self.chunks, self.echo = responder, chunks, echo
        self.pending = deque()
        self.stats = Counter()
        self.last_reply = None

    def flush(self):
        self.stats['flushes'] += 1
        self.stats['discarded_bytes'] += len(self.pending)
        self.pending.clear()

    def _write(self, raw):
        if type(raw) is not bytes:
            raise ValueError('byte pipe only accepts bytes')
        self.stats['writes'] += 1
        self.stats['written_bytes'] += len(raw)
        reply = self.responder(raw)
        if reply is not None and type(reply) is not bytes:
            raise ValueError('responder must return bytes or explicit timeout')
        echo = raw if self.echo == 'exact' else bytes(b ^ 255 for b in raw)
        if self.echo != 'absent':
            self.pending.extend(echo)
        self.last_reply = reply
        if reply is not None:
            self.pending.extend(reply)
        return len(raw)

    def _read(self, requested):
        if type(requested) is not int or not 0 < requested <= 4096:
            raise ValueError('bounded positive read request required')
        cap = self.chunks[self.stats['reads'] % len(self.chunks)]
        self.stats['reads'] += 1
        count = min(requested, cap, len(self.pending))
        data = bytes(self.pending.popleft() for _ in range(count))
        self.stats['read_bytes'] += len(data)
        if not data:
            self.stats['empty_reads'] += 1
        return data


def checked_send(dev, clock, message, ml=1, timeout=0.5):
    """Offline candidate contract; not patched into the pinned source or REA.

    Rejects nonidentical echo, malformed response extent and bad checksum at the
    byte-stream owner. Only the three reviewed request classes are supported.
    """
    raw = bytes(message)
    if type(ml) is not int or ml != 1 or not raw or raw[0] not in (0xfe, 0x7d, 0x7e):
        raise ValueError('outside reviewed host request classes')
    if len(raw) < 3 or raw[1] != len(raw) or sum(raw) & 255:
        raise ValueError('invalid host request envelope')
    if raw[0] == 0xfe:
        if raw != bytes.fromhex('fe04728c'):
            raise ValueError('outside reviewed wake request')
        expected_command = 0x72
    else:
        if len(raw) < 5 or raw[2] != 1:
            raise ValueError('invalid programming request subtype or extent')
        expected_command = raw[3]
    if type(timeout) not in (int, float) or not 0 < timeout <= 1:
        raise ValueError('bounded positive timeout required')
    dev.flush()
    if dev._write(raw) != len(raw):
        raise ValueError('incomplete host write')
    start = clock.time()
    def exact(count):
        data = bytearray()
        while len(data) < count:
            chunk = dev._read(count-len(data))
            if type(chunk) is not bytes or len(chunk) > count-len(data):
                raise ValueError('byte-read provider violated requested extent')
            data.extend(chunk)
            if clock.time()-start > timeout:
                return None
        return bytes(data)
    echo = exact(len(raw))
    if echo is None:
        return None
    if echo != raw:
        raise ValueError('echo differs from request')
    head = exact(2)
    if head is None:
        return None
    expected_type = 0x0d if raw[0] == 0x7d else 0x0e
    if head[0] != expected_type or head[1] < 4:
        raise ValueError('invalid response type or minimum extent')
    body = exact(head[1]-2)
    if body is None:
        return None
    reply = head+body
    if sum(reply) & 255:
        raise ValueError('response checksum mismatch')
    if reply[2] != expected_command:
        raise ValueError('response command does not match request')
    return reply


class HostTransportBridge(Bridge):
    def __init__(self, source, image, *, chunks=(4096,), echo='exact', checked=False):
        if type(checked) is not bool:
            raise ValueError('explicit checked-transport Boolean required')
        self.checked = checked
        super().__init__(source, image, target_factory=UnifiedExperiment)
        self.functions = transport_methods(source)
        self.dev = BytePipe(lambda raw: Bridge.send(self, raw, 1), chunks=chunks, echo=echo)

    def send(self, message, ml):
        # Actual original send() performs echo drain, fragmented header/body reads.
        if self.checked:
            return checked_send(self.dev, self.functions['time'], message, ml)
        return self.functions['send'](self, message, ml)


def audit(source, image, *, checked=False):
    bridge = HostTransportBridge(source, image, chunks=(1, 0, 2, 7, 64), checked=checked)
    bridge.send_command([0xfe], [0x72], retries=0)
    bridge.functions['do_init_write'](bridge)
    bridge.functions['do_erase'](bridge)
    bridge.functions['do_write_flash'](bridge, image)
    bridge.functions['do_post_write'](bridge)
    if bytes(bridge.flash.data) != image:
        raise ValueError('host-transport replay output differs')
    if bridge.dev.pending:
        raise ValueError('unexpected unread bytes after final source request')
    return {'schema': 1, 'evidence_kind': 'pinned raw serial method and original tuner over unified target',
            'source_sha256': hashlib.sha256(source).hexdigest(),
            'image_sha256': hashlib.sha256(image).hexdigest(),
            'exchanges': len(bridge.exchanges), 'chunk_policy': list(bridge.dev.chunks),
            'pipe': dict(bridge.dev.stats), 'target_events': dict(bridge.target.events),
            'last_target_exchange': bridge.target.last_exchange,
            'output_equals_input': True, 'raw_serial_method_executed': not checked,
            'transport_owner': 'checked offline candidate' if checked else 'pinned original send method',
            'hardware_access': False,
            'assumptions': ['deterministic in-memory reads, writes and exact echo',
                            'virtual clock increments per clock query; not measured timing',
                            'target model assumptions from a01_unified_replay remain',
                            'no libftdi, OS USB stack, serial driver or physical line is executed']}


if __name__ == '__main__':
    from honda_writer_audit import inputs
    print(json.dumps(audit(*inputs()), indent=2))
