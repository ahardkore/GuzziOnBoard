'use strict';
const assert = require('node:assert/strict');
const bundle = require('../web/marelli-evidence.json');
const ids = ['marelliEvidenceLoad', 'marelliEvidenceSearch', 'marelliEvidenceFiles', 'marelliEvidenceOut', 'marelliEvidenceStatus'];
const e = Object.fromEntries(ids.map(id => [id, {
  value: '', textContent: '', disabled: false, children: [], handlers: {},
  addEventListener(event, fn) { this.handlers[event] = fn; },
  replaceChildren() { this.children = []; this.value = ''; },
  appendChild(child) { this.children.push(child); if (this.children.length === 1) this.value = child.value; },
}]));
global.document = { getElementById: id => e[id], createElement: () => ({ value: '', textContent: '' }) };
let calls = 0;
global.fetch = async url => { assert.equal(url, 'marelli-evidence.json'); calls++; return {ok: true, json: async () => bundle}; };
require('../web/marelli-evidence.js');
(async () => {
  await e.marelliEvidenceLoad.handlers.click();
  assert.equal(calls, 1); assert.equal(e.marelliEvidenceFiles.value, 'COVERAGE.md');
  assert.match(e.marelliEvidenceOut.textContent, /Current all-family coverage/);
  assert.match(e.marelliEvidenceStatus.textContent, /SHA-256/);
  e.marelliEvidenceSearch.value = '59m-security-flow'; e.marelliEvidenceSearch.handlers.input();
  assert.ok(e.marelliEvidenceFiles.children.some(item => item.value === '59m-security-flow.md'));
  e.marelliEvidenceFiles.value = '59m-security-flow.md'; e.marelliEvidenceFiles.handlers.change();
  assert.match(e.marelliEvidenceOut.textContent, /retry asymmetry/);
  e.marelliEvidenceSearch.value = 'no-such-evidence-xyz-987654'; e.marelliEvidenceSearch.handlers.input();
  assert.equal(e.marelliEvidenceOut.textContent, ''); assert.match(e.marelliEvidenceStatus.textContent, /No matching/);
  await e.marelliEvidenceLoad.handlers.click(); assert.equal(calls, 1);
})().catch(error => { console.error(error); process.exitCode = 1; });
