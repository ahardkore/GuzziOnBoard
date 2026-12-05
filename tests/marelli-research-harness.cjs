'use strict';
const assert = require('node:assert/strict');
const research = require('../web/marelli-research.js');
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const outputs = input.map(({seed, variant}) => Buffer.from(research.key(Uint8Array.from(Buffer.from(seed, 'hex')), variant)).toString('hex'));
assert.throws(() => research.key(Uint8Array.of(1, 2, 3), '7sm-1'));
assert.throws(() => research.key(Uint8Array.of(1, 2, 3, 4), 'unknown'));
assert.throws(() => research.inspect15x(new Uint8Array(1)), /65536/);
const bytes = new Uint8Array(0x10000).fill(0xff);
assert.throws(() => research.inspect15x(bytes), /marker/);
bytes[0xfffe] = 0xfa; bytes[0xffff] = 0;
let result = research.inspect15x(bytes);
assert.equal(result.start, 0x4000); assert.equal(result.lower, 0x4000);
bytes[0x1283] = 0x12;
const before = Buffer.from(bytes);
result = research.inspect15x(bytes);
assert.equal(result.start, 0x1280); assert.equal(result.lower, 0x1200);
let sum = 0;
for (let i = 0x1200; i < 0x10000; i += 2) sum = (sum + bytes[i] * 256 + bytes[i + 1]) & 0xffff;
assert.equal(result.sum, sum); assert.equal(result.target, 0xffff); assert.equal(result.correction, 0xffff);
assert.deepEqual(Buffer.from(bytes), before);
// The target and correction words are included in the sum; using the host's
// formula on a copy brings the sum to the target, without mutating input.
const proposed = (result.correction + result.target - result.sum) & 0xffff;
const copy = Uint8Array.from(bytes); copy[0xbffe] = proposed >>> 8; copy[0xbfff] = proposed & 255;
assert.equal(research.inspect15x(copy).matches, true);
for (const [position, start, lower] of [[0xfff, 0x4000, 0x4000], [0x1000, 0x1000, 0x1000], [0x107f, 0x1000, 0x1000], [0x1080, 0x1080, 0x1000], [0x3fff, 0x3f80, 0x3f00], [0x4000, 0x4000, 0x4000]]) {
  const test = new Uint8Array(0x10000).fill(255); test[0xfffe] = 0xfa; test[0xffff] = 0; test[position] = 0;
  const r = research.inspect15x(test); assert.equal(r.start, start); assert.equal(r.lower, lower);
}
// Check the parser against the original-tool synthetic builder cases, not a
// second hand-written frame generator. The 03 setup frame is outside its scope.
const evidence = require('../reports/marelli-security/15x-read-builder-results.json');
let verified = 0;
for (const record of evidence.results) {
  let kind;
  if (record.entry_va === '0x402787') kind = 'range';
  else if (record.entry_va === '0x402b5c packet-building slice') kind = 'eeprom-read';
  else if (record.entry_va === '0x40216c write-packet-building slice ONLY') kind = 'eeprom-write';
  else continue;
  const data = Uint8Array.from(Buffer.from(record.synthetic_payload, 'hex'));
  const observed = research.inspect15xFrame(data, kind);
  assert.equal(observed.matches, true); verified++;
  if (record.synthetic_address) assert.equal(observed.start, Number(record.synthetic_address));
  if (record.count) assert.equal(observed.count, record.count);
  data[data.length - 1] ^= 1;
  assert.equal(research.inspect15xFrame(data, kind).matches, false);
}
assert.equal(verified, 65);
const block = Uint8Array.from(Buffer.from('0b720000128000010203010a', 'hex'));
const blockResult = research.inspect15xFrame(block, 'flash-block');
assert.equal(blockResult.start, 0x1280); assert.equal(blockResult.count, 4); assert.equal(blockResult.matches, true);
assert.throws(() => research.inspect15xFrame(Uint8Array.of(8, 0x71, 0, 0), 'range'));
assert.throws(() => research.inspect15xFrame(block, 'range'));
assert.throws(() => research.inspect15xFrame(block, 'unknown'));
// Actual saved synthetic payloads emitted by original tool builders.
const memory = require('../reports/marelli-security/memory-builder-results.json');
const miug3 = require('../reports/marelli-security/miug3-memory-builder-results.json');
let checked = 0;
for (const rec of [...memory, ...miug3]) {
  const data = Uint8Array.from(Buffer.from(rec.synthetic_payload, 'hex'));
  let kind = null;
  if (data.length === 8 && data[0] === 0x34) kind = 'download';
  else if (data.length === 8 && data[0] === 0x35 && data[4] === 0) kind = '7sm-upload';
  else if (data[0] === 0x36 && data[1] === 0x35 && data.length === 6) kind = '7sm-flash';
  else if (data[0] === 0x36 && data[1] === 0x23 && data.length === 6) kind = 'miug3-flash';
  else if (data[0] === 0x36 && data[1] === 0x21 && data.length === 6) kind = '59m-flash';
  else if (data[0] === 0x36 && data[1] === 0x22 && data.length === 6) kind = 'eeprom-read';
  else if (data[0] === 0x36 && data[1] === 0x24 && data.length === 6 + data[5]) kind = 'eeprom-write';
  if (kind) { assert.ok(research.inspectMemoryPayload(data, kind)); checked++; }
}
assert.ok(checked >= 10);
const payload = Uint8Array.from(Buffer.from('34006000010aa000', 'hex'));
assert.deepEqual(research.inspectMemoryPayload(payload, 'download'), {start: 0x6000, mode: 1, length: 0xaa000, kind: 'download'});
assert.throws(() => research.inspectMemoryPayload(payload, '7sm-flash'));
assert.throws(() => research.inspectMemoryPayload(Uint8Array.of(0x36, 0x24, 0, 0, 0, 2, 0), 'eeprom-write'));
process.stdout.write(JSON.stringify(outputs));
