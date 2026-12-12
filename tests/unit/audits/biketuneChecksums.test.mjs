import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { ds2Checksum, kLineChecksum } from '../../../scripts/biketune-checksums.mjs';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const { researchFrameChecksum, researchFrameCompare, researchFrameBytes } = require('../../../web/frame-checksum-research.js');

test('known frame checksum vectors', () => {
  assert.equal(kLineChecksum([0x68, 0x6a, 0xf1, 1, 0]), 0xc4);
  assert.equal(kLineChecksum([0x81, 0x12, 0xf1, 0x81, 5]), 0x0a);
  assert.equal(ds2Checksum([0x12, 5, 4, 1]), 0x12);
  assert.equal(ds2Checksum([0x12, 4, 0]), 0x16);
  assert.equal(ds2Checksum([0x12, 6, 0xa0, 0, 0]), 0xb4);
  assert.equal(kLineChecksum([255, 2]), 1);
  assert.equal(ds2Checksum([255, 255]), 0);
  assert.match(execFileSync('node', ['scripts/biketune-checksums.mjs', '--selftest'], {encoding: 'utf8'}), /5 vectors passed/);
});

test('CLI rejects missing and malformed hex bytes', () => {
  for (const args of [['--ds2'], ['--k-line', '01oops'], ['--ds2', '0x12'], ['--ds2', '100']]) {
    assert.notEqual(spawnSync('node', ['scripts/biketune-checksums.mjs', ...args]).status, 0);
  }
});

test('frame lab compares explicit ranges only', () => {
  assert.equal(researchFrameChecksum([...Buffer.from('123456789')], 'j1850'), 0x4b);
  assert.deepEqual(researchFrameCompare('68 6A F1 01 00 C4', 'sum8', 0, 4, 5), {calculated: 0xc4, observed: 0xc4, matches: true});
  assert.equal(researchFrameCompare('68 6A F1 01 00 C5', 'sum8', 0, 4, 5).matches, false);
  const a = [1, 2, 3, 4, 5, 6, 7];
  const crc = researchFrameChecksum(a, 'j1850');
  const bytes = [...a, crc].map(n => n.toString(16).padStart(2, '0')).join(' ');
  assert.equal(researchFrameCompare(bytes, 'j1850', 0, 6, 7).matches, true);
  const other = [crc, ...a].map(n => n.toString(16).padStart(2, '0')).join(' ');
  assert.equal(researchFrameCompare(other, 'j1850', 1, 7, 0).matches, true);
  for (const value of ['', '012', '01, 02', '01zz', '0x01']) assert.throws(() => researchFrameBytes(value));
  for (const range of [[0, 5, 5], [-1, 4, 5], [0, 6, 5], [3, 2, 5], [0, 4, NaN]])
    assert.throws(() => researchFrameCompare('68 6A F1 01 00 C4', 'sum8', ...range));
  assert.throws(() => researchFrameCompare('01 02', 'unknown', 0, 0, 1));
});
