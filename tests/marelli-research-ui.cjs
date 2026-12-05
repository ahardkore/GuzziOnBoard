'use strict';
const assert = require('node:assert/strict');
const elements = {};
for (const id of ['marelliSeed', 'marelliVariant', 'marelliKeyOut', 'marelliKeyRun', 'marelli15xImage', 'marelli15xDecoded', 'marelli15xOut', 'marelli15xRun', 'marelli15xFrame', 'marelli15xFrameKind', 'marelli15xFrameOut', 'marelli15xFrameRun', 'marelliMemoryPayload', 'marelliMemoryKind', 'marelliMemoryOut', 'marelliMemoryRun']) {
  elements[id] = { value: '', textContent: '', checked: false, files: [], handlers: {}, addEventListener(event, fn) { this.handlers[event] = fn; } };
}
global.document = { getElementById: id => elements[id] };
require('../web/marelli-research.js');
(async () => {
  const e = elements;
  e.marelliVariant.value = '7sm-1'; e.marelliSeed.value = '12 34 56 78';
  e.marelliKeyRun.handlers.click(); assert.match(e.marelliKeyOut.textContent, /E9 5E B5 A4/);
  e.marelliMemoryKind.value = 'download'; e.marelliMemoryPayload.value = '34 00 60 00 01 0A A0 00';
  e.marelliMemoryRun.handlers.click(); assert.match(e.marelliMemoryOut.textContent, /0x0B0000/);
  e.marelli15xFrameKind.value = 'range'; e.marelli15xFrame.value = '07 71 10 00 1F FF 01 9F';
  e.marelli15xFrameRun.handlers.click(); assert.match(e.marelli15xFrameOut.textContent, /matches/);
  e.marelli15xFrame.value = '07 71 10 00 1F FF 01 9E'; e.marelli15xFrameRun.handlers.click();
  assert.match(e.marelli15xFrameOut.textContent, /differs/);
  e.marelliSeed.handlers.input(); assert.equal(e.marelliKeyOut.textContent, '');
  e.marelliSeed.value = '12345z78'; e.marelliKeyRun.handlers.click(); assert.match(e.marelliKeyOut.textContent, /Not calculated/);
  await e.marelli15xRun.handlers.click(); assert.match(e.marelli15xOut.textContent, /Confirm/);
  e.marelli15xDecoded.checked = true;
  const image = new Uint8Array(65536).fill(255); image[0xfffe] = 0xfa; image[0xffff] = 0;
  e.marelli15xImage.files = [{name: 'synthetic.bin', size: image.length, arrayBuffer: async () => image.buffer}];
  await e.marelli15xRun.handlers.click(); assert.match(e.marelli15xOut.textContent, /synthetic.bin/);
  assert.match(e.marelli15xOut.textContent, /No file changed or exported/);
  let resolve;
  e.marelli15xImage.files = [{name: 'old.bin', size: image.length, arrayBuffer: () => new Promise(r => { resolve = r; })}];
  const pending = e.marelli15xRun.handlers.click();
  e.marelli15xDecoded.checked = false; e.marelli15xDecoded.handlers.change();
  resolve(image.buffer); await pending; assert.equal(e.marelli15xOut.textContent, '');
})().catch(e => { console.error(e); process.exitCode = 1; });
