'use strict';
const assert = require('node:assert/strict');
const ids = ['tunerproKind', 'tunerproFile', 'tunerproRun', 'tunerproClear', 'tunerproOut'];
const e = Object.fromEntries(ids.map(id => [id, {value:'', textContent:'', files:[], handlers:{}, addEventListener(name, fn) { this.handlers[name] = fn; }}]));
global.document = {getElementById: id => e[id]};
let hosted = false, calls = 0;
global.isHostedDemo = () => hosted;
global.api = async (path, request) => {
  calls++; assert.equal(path, '/api/tools/tunerpro'); assert.equal(request.body.kind, 'adx');
  assert.equal(Buffer.from(request.body.data_base64, 'base64').toString(), '<ADXFORMAT/>');
  return {sha256:'abc', note:'Static inspection only', validation:'source-app', result:{version:'1'}};
};
require('../web/tunerpro-inspect.js');
(async () => {
  e.tunerproKind.value = 'adx';
  const data = Buffer.from('<ADXFORMAT/>');
  e.tunerproFile.files = [{name:'example.adx', size:data.length, arrayBuffer:async () => Uint8Array.from(data).buffer}];
  await e.tunerproRun.handlers.click();
  assert.match(e.tunerproOut.textContent, /example.adx/); assert.match(e.tunerproOut.textContent, /source-app/); assert.equal(calls, 1);
  hosted = true; await e.tunerproRun.handlers.click(); assert.equal(calls, 1); assert.match(e.tunerproOut.textContent, /hosted demo/);
  hosted = false; let resolve;
  e.tunerproFile.files = [{name:'old', size:1, arrayBuffer:() => new Promise(r => {resolve = r;})}];
  const pending = e.tunerproRun.handlers.click(); e.tunerproFile.handlers.change(); resolve(Uint8Array.of(1).buffer); await pending;
  assert.equal(calls, 1); assert.equal(e.tunerproOut.textContent, '');
})().catch(error => {console.error(error); process.exitCode = 1;});
