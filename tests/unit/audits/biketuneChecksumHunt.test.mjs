import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const run = (...args) => spawnSync('node', ['scripts/biketune-checksum-hunt.mjs', ...args], {encoding: 'utf8'});
test('searches directory and minified bundles without claiming proof', () => {
  const dir = mkdtempSync(join(tmpdir(), 'hunt-'));
  try {
    writeFileSync(join(dir, 'AndroidManifest.xml'), 'PACKAGE app.biketune\nPERMISSION android.permission.BLUETOOTH_SCAN\n');
    writeFileSync(join(dir, 'index.android.bundle'), 'x'.repeat(500) + ' xorChecksum ' + 'y'.repeat(500));
    const result = run(dir, '--json');
    assert.equal(result.status, 0, result.stderr);
    const report = JSON.parse(result.stdout);
    assert.equal(report.package.packageName, 'app.biketune');
    assert.ok(report.package.permissions.includes('android.permission.BLUETOOTH_SCAN'));
    assert.ok(report.by_signal['coding-checksum'] > 0);
    assert.ok(report.by_signal['ds2-xor'] > 0);
    assert.match(report.limitations.join(' '), /not proof/);
  } finally { rmSync(dir, {recursive: true, force: true}); }
});
test('rejects broken package', () => {
  const dir = mkdtempSync(join(tmpdir(), 'hunt-'));
  try {
    const file = join(dir, 'broken.xapk');
    writeFileSync(file, 'not a zip');
    assert.equal(run(file).status, 1);
  } finally { rmSync(dir, {recursive: true, force: true}); }
});
