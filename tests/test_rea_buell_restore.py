"""The optional handoff restorer never trusts or overwrites mismatching bytes."""
import hashlib
import importlib.util
from pathlib import Path
from unittest.mock import patch

import pytest

PATH = Path(__file__).resolve().parents[1]/'experiments/tuning-installers/restore_buell_inputs.py'
spec = importlib.util.spec_from_file_location('rea_buell_restore', PATH)
restore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(restore)


def entry(data=b'abc', destination='_reference/tuning/test/blob'):
    return dict(repository='owner/repo', destination=destination, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                git_blob_sha1=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest())


def test_missing_inputs_do_not_fetch_without_explicit_request(tmp_path):
    with patch.object(restore.subprocess, 'run') as run:
        assert restore.restore(tmp_path, [entry()])['missing'] == 1
        run.assert_not_called()


def test_invalid_destinations_reject_before_network_or_write(tmp_path):
    for path in ('../escape', '/absolute', '.git/config', 'guzzionboard/maps.py'):
        with pytest.raises(ValueError):
            restore.restore(tmp_path, [entry(destination=path)], fetch=True)


def test_owner_calibration_fetch_needs_separate_consent(tmp_path):
    with patch.object(restore.subprocess, 'run') as run:
        assert restore.restore(tmp_path, [dict(entry(), owner_fixture=True)], fetch=True)['owner_consent_required'] == 1
        run.assert_not_called()


def test_mismatching_existing_input_is_not_overwritten(tmp_path):
    target = tmp_path/entry()['destination']
    target.parent.mkdir(parents=True)
    target.write_bytes(b'bad')
    with patch.object(restore.subprocess, 'run') as run, pytest.raises(ValueError):
        restore.restore(tmp_path, [entry()], fetch=True)
    assert target.read_bytes() == b'bad'
    run.assert_not_called()


def test_duplicate_destination_rejects_before_io(tmp_path):
    with pytest.raises(ValueError, match='Duplicate'):
        restore.restore(tmp_path, [entry(), entry()])
