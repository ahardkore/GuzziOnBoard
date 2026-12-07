"""Run every offline verifier and compare stdout byte-for-byte with saved evidence.
Usage: python run_verification.py /path/to/GuzziOnBoard
No vendor executable, PE entrypoint, transport, or OS API is run.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PAIRS = [
    ('verify_seed_key', 'emulation-results'),
    ('verify_miug3_key', 'miug3-key-results'),
    ('verify_15x_checksum', '15x-checksum-results'),
    ('verify_memory_builders', 'memory-builder-results'),
    ('verify_five_x_key', 'five-x-key-results'),
    ('verify_shared_security', 'shared-security-results'),
    ('verify_transfer_transform', 'transfer-transform-results'),
    ('verify_mbc1_security_builders', 'mbc1-security-builder-results'),
    ('verify_59m_read_loop', '59m-read-loop-results'),
    ('verify_miug3_memory_builders', 'miug3-memory-builder-results'),
    ('verify_miug3_read_loop', 'miug3-read-loop-results'),
    ('verify_15x_read_builders', '15x-read-builder-results'),
    ('verify_7sm_prelude_erase', '7sm-prelude-erase-results'),
    ('verify_7sm_status_loops', '7sm-status-loop-results'),
    ('verify_7sm_receive_parser', '7sm-receive-parser-results'),
    ('verify_7sm_status_integration', '7sm-status-integration-results'),
    ('verify_7sm_block_ack', '7sm-block-ack-results'),
    ('verify_7sm_transfer_exit', '7sm-transfer-exit-results'),
    ('verify_miu_writer_memory', 'miu-writer-memory-results'),
    ('verify_miu_file_preparation', 'miu-file-preparation-results'),
    ('verify_miu_orchestration', 'miu-orchestration-results'),
    ('verify_miu_mode_guard', 'miu-mode-guard-results'),
    ('verify_miu_file_gate', 'miu-file-gate-results'),
    ('verify_miu_setup', 'miu-setup-results'),
    ('verify_miu_identity', 'miu-identity-results'),
    ('verify_7sm_program_loop', '7sm-program-loop-results'),
    ('verify_7sm_selector', '7sm-selector-results'),
    ('verify_59m_program_loop', '59m-program-loop-results'),
    ('verify_59m_helper_integration', '59m-helper-integration-results'),
    ('verify_59m_receive_parser', '59m-receive-parser-results'),
    ('verify_59m_parser_integration', '59m-parser-integration-results'),
    ('verify_59m_erase_gate', '59m-erase-gate-results'),
    ('verify_59m_security_flow', '59m-security-flow-results'),
    ('verify_59m_session_tail', '59m-session-tail-results'),
    ('verify_59m_file_preparation', '59m-file-preparation-results'),
    ('verify_miug3_program_loop', 'miug3-program-loop-results'),
    ('verify_15x_program_loop', '15x-program-loop-results'),
    ('verify_15x_completion', '15x-completion-results'),
    ('verify_15x_handshake', '15x-handshake-results'),
    ('verify_15x_receive', '15x-receive-results'),
    ('verify_15x_loop_integration', '15x-loop-integration-results'),
    ('verify_15x_callback', '15x-callback-results'),
    ('verify_15x_session_helpers', '15x-session-helpers-results'),
    ('verify_15x_file_preparation', '15x-file-preparation-results'),
    ('verify_15x_helper_io', '15x-helper-io-results'),
    ('verify_7sm_selector_origin', '7sm-selector-origin-results'),
    ('verify_7sm_session_order', '7sm-session-order-results'),
    ('verify_7sm_session_graph', '7sm-session-graph-results'),
    ('verify_7sm_image_admission', '7sm-image-admission-results'),
    ('verify_7sm_upload_path', '7sm-upload-path-results'),
    ('verify_7sm_finder_and_bounds', '7sm-finder-and-bounds-results'),
    ('verify_7sm_gate_is_writer_only', '7sm-gate-is-writer-only-results'),
    ('verify_tool_frames', 'tool-frames-results'),
    ('verify_15x_checksum_bounds', '15x-checksum-bounds-results'),
    ('verify_7sm_key_paths', '7sm-key-paths-results'),
    ('verify_15x_eeprom_message_contract', '15x-eeprom-message-contract-results'),
    ('verify_7sm_eeprom_key_math', '7sm-eeprom-key-math-results'),
    ('verify_miug4_storeddata_path', 'miug4-storeddata-path-results'),
    ('verify_tool_request_surface', 'tool-request-surface-results'),
    ('verify_miug3_address_frame', 'miug3-address-frame-results'),
    ('verify_storeddata_io_labels', 'storeddata-io-labels-results'),
    ('verify_storeddata_call_contract', 'storeddata-call-contract-results'),
    ('verify_ui_progress_constant', 'ui-progress-constant-results'),
    ('verify_family_request_surface', 'family-request-surface-results'),
    ('verify_no_frame_tools_transport', 'no-frame-tools-transport-results'),
    ('verify_no_frame_tools_requests', 'no-frame-tools-requests-results'),
    ('verify_send_path_store_census', 'send-path-store-census-results'),
    ('verify_documented_frames', 'documented-frames-results'),
    ('verify_shift_split_address', 'shift-split-address-results'),
    ('verify_tool_population', 'tool-population-results'),
    ('verify_miug4_frame_census', 'miug4-frame-census-results'),
    ('verify_disassembly_coverage', 'disassembly-coverage-results'),
    ('verify_documented_counts', 'documented-counts-results'),
    ('verify_documented_builders', 'documented-builders-results'),
]

def main():
    root = Path(sys.argv[1]).resolve()
    expected_scripts = {name+'.py' for name, _ in PAIRS}
    assert {p.name for p in HERE.glob('verify_*.py')} == expected_scripts, 'Update suite registry for new/removed verifier'
    provenance = json.loads((HERE/'expanded-provenance.json').read_text())
    checks = [(name, result, []) for name, result in PAIRS]
    checks += [('inventory', 'expanded-provenance', [provenance['source_commit']]),
               ('audit_source_evidence', 'source-evidence-audit', [])]
    rows = []
    for name, result, extra in checks:
        process = subprocess.run([sys.executable, str(HERE/(name+'.py')), str(root), *extra],
                                 capture_output=True, timeout=180, check=False)
        if process.returncode:
            raise RuntimeError(f'{name} failed ({process.returncode}): '+process.stderr.decode(errors='replace'))
        expected = (HERE/(result+'.json')).read_bytes()
        if process.stdout != expected:
            raise AssertionError(f'{name}: output differs from {result}.json; do not overwrite evidence to hide a regression')
        json.loads(process.stdout)
        rows.append({'script': name+'.py', 'expected_file': result+'.json',
                     'output_sha256': hashlib.sha256(process.stdout).hexdigest(), 'exact_match': True})
    print(json.dumps({'verification_scope': 'synthetic/offline only; not independent ECU acceptance',
                      'source_commit_recorded': provenance['source_commit'],
                      'verifier_count': len(PAIRS), 'inventory_audit_count': 2,
                      'all_exact_matches': True, 'checks': rows}, indent=2))

if __name__ == '__main__':
    main()
