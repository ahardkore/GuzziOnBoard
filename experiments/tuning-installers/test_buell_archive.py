"""Real local-file operations on synthetic archives, with injected lifecycle faults.

No physical power failure, real ECU or owner image is used.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import buell_archive
from buell_archive import encode, publish
from test_buell_snapshot import INVENTORY, VERSION, synthetic_capture

NAME = 'original.snapshot.json'


class ArchiveTests(unittest.TestCase):
    def run_publish(self, directory, **kwargs):
        return publish(synthetic_capture(), VERSION, INVENTORY, directory, NAME, **kwargs)

    def test_exact_archive_readback_and_separate_durability_flags(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.run_publish(directory)
            self.assertEqual(receipt.status, 'published_and_directory_synced')
            self.assertTrue(receipt.published)
            self.assertTrue(receipt.content_verified)
            self.assertTrue(receipt.file_synced)
            self.assertTrue(receipt.directory_synced)
            self.assertFalse(receipt.retained_descriptors)
            path = Path(directory) / NAME
            self.assertEqual(path.read_bytes(), encode(synthetic_capture(), VERSION, INVENTORY))
            document = json.loads(path.read_bytes())
            self.assertEqual(len(bytes.fromhex(document['data_hex'])), 1202)
            self.assertFalse(document['snapshot']['programming_authorized'])
            self.assertFalse(document['snapshot']['identity_authenticated'])
            self.assertEqual(list(Path(directory).iterdir()), [path])
            stat = os.stat(directory)
            self.assertEqual(receipt.directory_identity, (stat.st_dev, stat.st_ino))

    def test_destination_collision_preserves_all_existing_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / NAME
            original = b'previous longer original archive' * 500
            path.write_bytes(original)
            receipt = self.run_publish(directory)
            self.assertEqual(receipt.status, 'not_published_with_error')
            self.assertIs(receipt.published, False)
            self.assertEqual(receipt.stage, 'publish_link')
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_short_writes_accumulate_and_do_not_pad(self):
        real_write = os.write
        with tempfile.TemporaryDirectory() as directory, patch.object(
                buell_archive.os, 'write', side_effect=lambda fd, data: real_write(fd, data[:97])):
            receipt = self.run_publish(directory)
            self.assertEqual(receipt.status, 'published_and_directory_synced')
            self.assertEqual((Path(directory) / NAME).read_bytes(), encode(synthetic_capture(), VERSION, INVENTORY))

    def test_zero_progress_or_write_failure_cleans_only_pending(self):
        for effect in (lambda fd, data: 0, OSError('injected write failure')):
            with self.subTest(effect=effect), tempfile.TemporaryDirectory() as directory:
                with patch.object(buell_archive.os, 'write', side_effect=effect):
                    receipt = self.run_publish(directory)
                self.assertEqual(receipt.status, 'not_published_with_error')
                self.assertEqual(receipt.stage, 'write')
                self.assertEqual(list(Path(directory).iterdir()), [])

    def test_corrupt_pending_readback_cannot_publish(self):
        real_write = os.write
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(buell_archive.os, 'write', side_effect=lambda fd, data: real_write(fd, b'!' + data[1:])):
                receipt = self.run_publish(directory)
            self.assertEqual(receipt.stage, 'verify_pending')
            self.assertFalse(receipt.published)
            self.assertFalse(receipt.content_verified)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_file_sync_failure_is_not_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(buell_archive.os, 'fsync', side_effect=OSError('file sync fault')):
                receipt = self.run_publish(directory)
            self.assertEqual(receipt.stage, 'sync_file')
            self.assertFalse(receipt.file_synced)
            self.assertFalse(receipt.published)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_directory_sync_failure_retains_visible_archive_as_uncertain(self):
        real_sync = os.fsync
        calls = 0
        def sync(fd):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError('injected directory sync fault, not physical power loss')
            real_sync(fd)
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(buell_archive.os, 'fsync', side_effect=sync):
                receipt = self.run_publish(directory)
            self.assertEqual(receipt.status, 'published_uncertain')
            self.assertTrue(receipt.published)
            self.assertTrue(receipt.file_synced)
            self.assertTrue(receipt.content_verified)
            self.assertFalse(receipt.directory_synced)
            self.assertTrue((Path(directory) / NAME).exists())

    def test_link_applies_then_raises_has_unknown_outcome_not_false_absence(self):
        real_link = os.link
        def link(*args, **kwargs):
            real_link(*args, **kwargs)
            raise OSError('injected ambiguous completion')
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(buell_archive.os, 'link', side_effect=link):
                receipt = self.run_publish(directory)
            self.assertIsNone(receipt.published)
            self.assertEqual(receipt.status, 'publication_outcome_unknown')
            self.assertTrue((Path(directory) / NAME).exists())
            self.assertFalse(receipt.directory_synced)
            self.assertEqual(len(list(Path(directory).iterdir())), 1)

    def test_published_readback_failure_never_rolls_back_destination(self):
        real_verify = buell_archive.verify
        calls = 0
        def verify(fd, data):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise ValueError('injected final verification failure')
            return real_verify(fd, data)
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(buell_archive, 'verify', side_effect=verify):
                receipt = self.run_publish(directory)
            self.assertEqual(receipt.status, 'published_uncertain')
            self.assertTrue(receipt.published)
            self.assertFalse(receipt.content_verified)
            self.assertTrue((Path(directory) / NAME).exists())

    def test_cancellation_at_all_six_checkpoints_preserves_truth(self):
        for at in range(6):
            calls = 0
            def cancelled():
                nonlocal calls
                current = calls
                calls += 1
                return current >= at
            with self.subTest(at=at), tempfile.TemporaryDirectory() as directory:
                receipt = self.run_publish(directory, cancelled=cancelled)
                self.assertTrue(receipt.cancelled)
                if at < 3:
                    self.assertEqual(receipt.status, 'cancelled_before_publication')
                    self.assertEqual(list(Path(directory).iterdir()), [])
                else:
                    self.assertEqual(receipt.status, 'published_cancelled')
                    self.assertTrue(receipt.content_verified)
                    self.assertTrue(receipt.directory_synced)
                    self.assertTrue((Path(directory) / NAME).exists())

    def test_pending_unlink_failure_retains_owned_name_without_retry(self):
        real_unlink = os.unlink
        calls = 0
        def unlink(*args, **kwargs):
            nonlocal calls
            calls += 1
            raise PermissionError('injected unlink refusal')
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(buell_archive.os, 'unlink', side_effect=unlink):
                receipt = self.run_publish(directory)
            self.assertEqual(calls, 1)
            self.assertEqual(receipt.status, 'published_uncertain')
            self.assertIsNotNone(receipt.pending_name)
            self.assertTrue((Path(directory) / receipt.pending_name).exists())
            self.assertTrue((Path(directory) / NAME).exists())
            real_unlink(Path(directory) / receipt.pending_name)  # Explicit test cleanup, not publisher retry.

    def test_close_failure_retains_descriptor_and_late_cancel(self):
        real_close = os.close
        refused = False
        late = False
        def close(fd):
            nonlocal refused, late
            late = True
            if not refused:
                refused = True
                raise OSError('injected before-close refusal')
            real_close(fd)
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(buell_archive.os, 'close', side_effect=close):
                receipt = self.run_publish(directory, cancelled=lambda: late)
            self.assertEqual(receipt.status, 'published_uncertain')
            self.assertTrue(receipt.cancelled)
            self.assertEqual(len(receipt.retained_descriptors), 1)
            for _, fd in receipt.retained_descriptors:
                # This fault is known to occur BEFORE real close, unlike ambiguous OS errors.
                os.fstat(fd)
                real_close(fd)

    def test_symlink_directory_or_destination_is_not_followed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / 'target'
            target.mkdir()
            alias = root / 'alias'
            alias.symlink_to(target, target_is_directory=True)
            self.assertFalse(self.run_publish(alias).published)
            victim = root / 'victim'
            victim.write_bytes(b'keep')
            (target / NAME).symlink_to(victim)
            receipt = self.run_publish(target)
            self.assertIs(receipt.published, False)
            self.assertEqual(victim.read_bytes(), b'keep')
            self.assertTrue((target / NAME).is_symlink())

    def test_invalid_input_name_and_missing_directory_have_no_output(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ('../escape.snapshot.json', '.hidden.snapshot.json', 'bad.bin', '/absolute.snapshot.json'):
                receipt = publish(synthetic_capture(), VERSION, INVENTORY, directory, name)
                self.assertEqual(receipt.stage, 'admission')
                self.assertFalse(receipt.published)
            receipt = publish({}, VERSION, INVENTORY, directory, NAME)
            self.assertFalse(receipt.published)
            missing = Path(directory) / 'missing'
            self.assertFalse(self.run_publish(missing).published)
            self.assertFalse(missing.exists())
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_pending_name_collision_never_cleans_someone_elses_file(self):
        with tempfile.TemporaryDirectory() as directory:
            pending = Path(directory) / ('.pending-' + 'a'*32)
            pending.write_bytes(b'foreign pending data')
            with patch.object(buell_archive.uuid, 'uuid4', return_value=SimpleNamespace(hex='a'*32)):
                receipt = self.run_publish(directory)
            self.assertFalse(receipt.published)
            self.assertIsNone(receipt.pending_name)
            self.assertEqual(pending.read_bytes(), b'foreign pending data')
            self.assertEqual(list(Path(directory).iterdir()), [pending])

    def test_pending_creation_ambiguous_completion_retains_candidate_not_ownership(self):
        real_open = os.open
        def open_file(path, *args, **kwargs):
            fd = real_open(path, *args, **kwargs)
            if str(path).startswith('.pending-'):
                os.close(fd)  # Controlled fault model: no lost descriptor in this test.
                raise OSError('injected after pending creation')
            return fd
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(buell_archive.os, 'open', side_effect=open_file):
                receipt = self.run_publish(directory)
            self.assertFalse(receipt.published)
            self.assertEqual(receipt.pending_state, 'creation_unknown')
            self.assertTrue((Path(directory) / receipt.pending_name).exists())
            self.assertIsNotNone(receipt.error)
            self.assertFalse(receipt.retained_descriptors)
            (Path(directory) / receipt.pending_name).unlink()

    def test_invalid_cancellation_probe_does_not_create_output(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.run_publish(directory, cancelled=lambda: 'yes')
            self.assertEqual(receipt.status, 'not_published_with_error')
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_failed_prepublication_cleanup_retains_owned_pending_name(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(buell_archive.os, 'write', side_effect=OSError('write fault')), \
                    patch.object(buell_archive.os, 'unlink', side_effect=PermissionError('cleanup fault')):
                receipt = self.run_publish(directory)
            self.assertEqual(receipt.status, 'not_published_with_error')
            self.assertFalse((Path(directory) / NAME).exists())
            self.assertTrue((Path(directory) / receipt.pending_name).exists())
            self.assertEqual(receipt.cleanup_errors[0][0], 'pending_unlink')
            (Path(directory) / receipt.pending_name).unlink()

    def test_receipt_success_requires_every_completion_fact(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.run_publish(directory)
            for field in ('content_verified', 'file_synced', 'directory_synced'):
                self.assertEqual(replace(receipt, **{field: False}).status, 'published_uncertain')

    def test_failed_cancellation_probe_after_link_preserves_partial_receipt(self):
        calls = 0
        def cancelled():
            nonlocal calls
            current = calls
            calls += 1
            if current == 3:
                raise RuntimeError('injected probe failure after publication')
            return False
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.run_publish(directory, cancelled=cancelled)
            self.assertTrue(receipt.published)
            self.assertEqual(receipt.status, 'published_uncertain')
            self.assertIn('probe failure', receipt.error)
            self.assertTrue((Path(directory) / NAME).exists())
            self.assertFalse(receipt.content_verified)

    def test_concurrent_publishers_have_one_winner_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            with ThreadPoolExecutor(max_workers=2) as pool:
                receipts = list(pool.map(lambda _: self.run_publish(directory), range(2)))
            self.assertEqual(sum(r.published is True for r in receipts), 1)
            self.assertEqual(sum(r.published is False for r in receipts), 1)
            self.assertEqual((Path(directory) / NAME).read_bytes(), encode(synthetic_capture(), VERSION, INVENTORY))
            self.assertEqual(len(list(Path(directory).iterdir())), 1)


if __name__ == '__main__':
    unittest.main()
