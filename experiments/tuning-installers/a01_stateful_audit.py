"""Reproducible A01 target-instruction experiment, explicitly scripted hardware.

Run from this directory: python a01_stateful_audit.py > a01-stateful-evidence.json
No serial/ECU access. Hash-bound source functions are loaded through the existing
AST-only writer harness. This does not establish physical programming/recovery.
"""
import hashlib
import json

from a01_m32r_replay import BASE, Machine
from a01_programming_model import (ProgrammingExperiment, ScriptedFlash,
                                   ScriptedPersistent, explicit_test_ram,
                                   relocated_tables)
from a01_target_replay import FIXTURE_SHA256
from honda_writer_audit import inputs, load_selected, replay


def request(command, payload=b''):
    body = bytes([0x7e, 5+len(payload), 1, command])+payload
    return body+bytes([-sum(body) & 255])


def run_session(source, image):
    tables = relocated_tables(image)  # Also enforces the exact A01 image digest.
    _, link = replay(load_selected(source), image)
    payloads = [p for _, p in link.commands if p[:2] == [1, 6]]
    ends = [int.from_bytes(image[i:i+4], 'big') for i in range(0x528c, 0x52b0, 4)]
    backend = ScriptedFlash(image, sector_ends=ends)
    persistent = ScriptedPersistent({i: 0 for i in range(256)})
    persistent.words[2] = persistent.words[66] = 0x96
    ram = explicit_test_ram()
    ram.update(tables)
    ram[0x219] = ram[0x21f] = 0
    experiment = ProgrammingExperiment(ram, backend, persistent=persistent)
    if experiment.command(request(4, b'\xff')) != 0:
        raise ValueError('unexpected modeled erase ACK')
    experiment.transmit_erase_ack()
    for _ in range(3):
        experiment.tick_erase()
    initial = image[:0x6000]+bytes([255])*(0x40000-0x6000)
    if bytes(backend.data) != initial:
        raise ValueError('modeled erased range differs')
    erase_read_count = len(backend.reads)
    statuses, boundaries = [], []
    midpoint = None
    frame_digest = hashlib.sha256()
    for index, payload in enumerate(payloads):
        raw = bytes([0x7e, 139]+payload)
        frame = raw+bytes([-sum(raw) & 255])
        frame_digest.update(frame)
        statuses.append(experiment.command(frame))
        before = len(backend.programs)
        experiment.tick_write()
        if len(backend.programs) != before:
            end = (index+1)*128
            if backend.data[:end] != image[:end] or backend.data[end:] != bytes([255])*(0x40000-end):
                raise ValueError('modeled page cutpoint mismatch: ' + hex(end))
            if (persistent.words[2], persistent.words[66]) != (0x69, 0x69):
                raise ValueError('markers changed during programming')
            boundaries.append(end)
            if end == 0x20000:
                midpoint = bytes(backend.data)
    return {'experiment': experiment, 'backend': backend, 'persistent': persistent,
            'statuses': statuses, 'boundaries': boundaries, 'midpoint': midpoint,
            'payloads': payloads, 'initial': initial,
            'erase_read_count': erase_read_count,
            'frame_stream_sha256': frame_digest.hexdigest()}


def audit(source, image):
    session = run_session(source, image)
    x, backend, persistent = (session[k] for k in ('experiment', 'backend', 'persistent'))
    boot = Machine({}, ranges=('boot_markers',), hooks=persistent.hooks())
    entry = boot.run(0x184, stops=(0x52cc,))
    before_final_markers = [persistent.words[2], persistent.words[66]]
    verify_sequence = [x.command(request(10)), x.command(request(9)), x.command(request(10))]
    x.tick_verify()
    verify_sequence.append(x.command(request(10)))
    commit_ack = x.command(request(12))
    final_before_worker = x.command(request(13))
    x.tick_finalize()
    final_after_worker = x.command(request(13))
    boot = Machine({}, ranges=('boot_markers',), hooks=persistent.hooks())
    final_entry = boot.run(0x184, stops=(0x52cc,))
    boundaries = session['boundaries']
    return {
        'schema': 1, 'image_sha256': hashlib.sha256(image).hexdigest(),
        'instruction_fixture_sha256': FIXTURE_SHA256,
        'evidence_kind': 'target-instruction replay with explicitly scripted hardware',
        'assumptions': ['post-entry authenticated RAM; not derived from a complete reset',
                        'flash initially equals supplied stock image',
                        'atomic sector erase and NOR halfword programming',
                        'controller ready/program/poll/read services succeed',
                        'EEPROM words initially zero except indices 02/42 set to 0096',
                        'EEPROM words are immediate atomic persistent writes',
                        'TX completion explicitly scheduled; no electrical timing'],
        'sector_erase_extents': [list(extent) for extent in backend.erases],
        'writer_frames': len(session['statuses']),
        'writer_frame_stream_sha256': session['frame_stream_sha256'],
        'block_status_counts': {str(k): session['statuses'].count(k) for k in sorted(set(session['statuses']))},
        'page_cutpoints': {'count': len(boundaries), 'first': boundaries[0],
                           'last': boundaries[-1], 'stride': 256,
                           'prefix_equals_image_and_future_erased': True,
                           'markers_remain_69_69': True},
        'halfword_program_operations': len(backend.programs),
        'page_read_operations': len(backend.reads),
        'output_sha256': hashlib.sha256(backend.data).hexdigest(),
        'output_equals_input': bytes(backend.data) == image,
        'markers_before_finalize': before_final_markers,
        'boot_selector_before_finalize': hex(entry),
        'verify_status_sequence': verify_sequence,
        'finalization_ack': commit_ack,
        'final_status_before_worker': final_before_worker,
        'final_status_after_worker': final_after_worker,
        'markers_after_finalize': [persistent.words[2], persistent.words[66]],
        'boot_selector_after_finalize_returns_to_startup': final_entry != 0x52cc,
        'target_instruction_words_executed': x.cpu.steps,
        'physical_validation': False, 'captured_programming_session': False,
        'electrical_recovery_established': False,
        'live_programming_enabled': False,
    }


if __name__ == '__main__':
    print(json.dumps(audit(*inputs()), indent=2)+'\n', end='')
