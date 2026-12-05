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
process.stdout.write(JSON.stringify(outputs));
