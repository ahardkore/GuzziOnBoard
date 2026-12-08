"""Pinned database evidence and in-memory definition-drift fault tests."""
import gzip
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest

from buell_capture_audit import read_artifact
from buell_database_check import (MAX_COMPRESSED_BYTES, MAX_DATABASE_BYTES,
                                  check, compare, database, unique)
from buell_layout import installer_xml, inspect_files
from synthetic_payload import assert_evidence

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CACHE = ROOT / '_reference/tuning/buell-search/downloads'


class DatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((HERE / 'buell-db-inputs.json').read_text())
        cls.compressed = read_artifact(CACHE, cls.manifest['artifacts'][0])
        _, cls.xmls = installer_xml(ROOT)
        cls.inventory = inspect_files(cls.xmls)
        cls.result = check(ROOT, CACHE, cls.manifest)

    def changed_database(self, statement):
        # Test-only mutation of an in-memory copy, never the original DB/image.
        conn = sqlite3.connect(':memory:')
        try:
            conn.deserialize(gzip.decompress(self.compressed))
            conn.execute(statement)
            conn.commit()
            return gzip.compress(conn.serialize())
        finally:
            conn.close()

    def test_saved_evidence_and_exact_coverage(self):
        assert_evidence(self, self.result,
                        json.loads((HERE / 'buell-database-evidence.json').read_text()))
        self.assertEqual(self.result['totals'], {'selectors': 19, 'row_comparisons': 228,
                                               'row_differences': 20, 'extent_differences': 0,
                                               'semantic_row_differences': 8, 'identity_only_row_differences': 12})
        self.assertFalse(self.result['programming_authorized'])
        self.assertFalse(self.result['independent_physical_confirmation'])

    def test_conflicting_counts_and_source_local_ids_stay_distinct(self):
        conflicts = self.result['differences']
        ids = [c for c in conflicts if c['fields'] == ['uniqueid']]
        counts = [c for c in conflicts if c['fields'] == ['elements']]
        self.assertEqual(len(ids), 12)
        self.assertEqual({c['selector'] for c in ids}, {'B2RIB'})
        self.assertEqual(len(counts), 8)
        self.assertEqual({c['selector'] for c in counts}, {'BUE3D', 'B3R3D'})
        for selector in self.result['selectors']:
            if selector['selector'] in ('BUE3D', 'B3R3D'):
                for row in selector['comparisons']:
                    if row['axis'] == 'z':
                        self.assertEqual(row['xml_raw']['elements'], '1')
                        self.assertEqual(row['database']['elements'], row['database']['rows'] * row['database']['cols'])

    def test_bue2d_axis_counts_not_reduced(self):
        selected = unique((s for s in self.result['selectors'] if s['selector'] == 'BUE2D'), 'test selector')
        for row in selected['comparisons']:
            self.assertTrue(all(row['checks'].values()))
            if row['axis'] == 'x':
                expected = 14 if 'Spark' in row['table'] else 20
                self.assertEqual(row['database']['elements'], expected)
                self.assertEqual(int(row['xml_raw']['elements']), expected)
        self.assertNotIn('active_elements', self.result['eeoffsets_columns'])

    def test_query_only_and_resource_closed_after_context(self):
        with database(self.compressed) as (conn, info):
            self.assertGreater(info['size'], 0)
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute('DELETE FROM eeprom')
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute('SELECT 1')

    def test_invalid_and_bounded_compression(self):
        for data in (b'x' * (MAX_COMPRESSED_BYTES+1), gzip.compress(b'not sqlite'),
                     gzip.compress(b'x' * (MAX_DATABASE_BYTES+1)), b'broken gzip'):
            with self.subTest(length=len(data)), self.assertRaises((ValueError, OSError)):
                with database(data):
                    self.fail('invalid database admitted')

    def test_missing_or_view_owner_is_not_queried_as_a_table(self):
        data = self.changed_database('ALTER TABLE eeprom RENAME TO hidden_eeprom')
        with self.assertRaisesRegex(ValueError, 'definition owners'):
            with database(data):
                self.fail('missing table admitted')
        conn = sqlite3.connect(':memory:')
        try:
            conn.deserialize(gzip.decompress(data))
            conn.execute('CREATE VIEW eeprom AS SELECT * FROM hidden_eeprom')
            conn.commit()
            data = gzip.compress(conn.serialize())
        finally:
            conn.close()
        with self.assertRaisesRegex(ValueError, 'definition owners'):
            with database(data):
                self.fail('view admitted')

    def test_missing_and_duplicate_selector_fail_instead_of_reducing_coverage(self):
        for sql in ("DELETE FROM eeprom WHERE name='BUEIB'",
                    "UPDATE eeprom SET name='BUEIB' WHERE name='BUEGB'"):
            with self.subTest(sql=sql), database(self.changed_database(sql)) as (conn, _):
                with self.assertRaisesRegex(ValueError, 'EEPROM selector'):
                    compare(conn, self.xmls, self.inventory)

    def test_missing_database_axis_is_not_substituted(self):
        data = self.changed_database("DELETE FROM eeoffsets WHERE varname='Tab_Spark_RPM_Ax'")
        with database(data) as (conn, _), self.assertRaisesRegex(ValueError, 'database axis'):
            compare(conn, self.xmls, self.inventory)

    def test_numeric_drift_is_retained_not_repaired(self):
        data = self.changed_database("UPDATE eeoffsets SET offset=offset+1 WHERE varname='Tab_Spark_Front' AND category=50")
        with database(data) as (conn, _):
            results = compare(conn, self.xmls, self.inventory)
        selected = unique((s for s in results if s['selector'] == 'BUE2D'), 'test selector')
        row = unique((r for r in selected['comparisons'] if r['table'] == 'Tab_Spark_Front' and r['axis']=='z'), 'test row')
        self.assertFalse(row['checks']['offset'])
        self.assertEqual(row['database']['offset'], 2049)
        self.assertEqual(row['xml_raw']['offset'], '2048')
        original = unique((s for s in self.result['selectors'] if s['selector'] == 'BUE2D'), 'original selector')
        original_row = unique((r for r in original['comparisons'] if r['table'] == 'Tab_Spark_Front' and r['axis'] == 'z'), 'original row')
        self.assertEqual(original_row['database']['offset'], 2048)

    def test_cli_check(self):
        run = subprocess.run([sys.executable, str(HERE / 'buell_database_check.py'), '--cache', str(CACHE),
                              '--check', str(HERE / 'buell-database-evidence.json')],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('matches', run.stdout)


if __name__ == '__main__':
    unittest.main()
