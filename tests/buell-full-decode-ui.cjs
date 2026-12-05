'use strict';
const assert = require('node:assert/strict');
const elements = {};
global.document = { getElementById(id) {
  return elements[id] ||= {value:'', textContent:'', checked:false, disabled:false, readOnly:false, handlers:{},
    addEventListener(name, fn) { this.handlers[name] = fn; }};
} };
global.window = {addEventListener() {}};
global.isHostedDemo = () => false;
const params = Array.from({length: 55}, (_, i) => ({name:`row${i}`, start:i, values: Array.from({length: 15}, (_, n) => n)}));
params.push({name:'missing-row', unavailable:'page_zero_missing'});
const eeprom = {params, dropped_junk:0, validation:'source-app'};
let pendingImport = null;
global.api = async (path, opts) => {
  if (opts.body.action === 'import') {
    if (pendingImport) return pendingImport;
    return {kind:'epr', ecm_id:'BUEIB', size:100, sha256:'abc', pages:[], eeprom,
      missing_page_zero:false, saved_path:'/research', map_xdf:'sample.xdf', address_base:0, warnings:[]};
  }
  if (opts.body.action === 'runtime') return {version:'BUEIB', length:1, data_hex:'01', ecmspy:{
    ecm:'BUEIB', family:'DDFI-2', length:1, params:Array.from({length:90}, (_, i) => ({name:`p${i}`, value:i, start:i})),
    missing:[], current:[], stored:[], flags:[], validation:'source-app'}};
  throw Error('Unexpected operation');
};
require('../web/buell-ddfi.js');
(async () => {
  const e = elements; e.buellImportPath.value = '/read.epr';
  await e.buellImportRun.onclick();
  assert.match(e.buellImportOut.textContent, /more parameter rows/);
  const full = JSON.parse(e.buellImportFull.textContent);
  assert.equal(full.params.length, 56); assert.equal(full.params[54].values.length, 15);
  assert.equal(full.params[55].unavailable, 'page_zero_missing');
  e.buellConfirm.checked = true; e.buellVersion.value = 'BUEIB';
  await e.buellRuntime.onclick();
  assert.match(e.buellOut.textContent, /more parameter rows/);
  assert.equal(JSON.parse(e.buellRuntimeFull.textContent).params.length, 90);
  e.buellVersion.handlers.input(); assert.match(e.buellRuntimeFull.textContent, /No runtime/);
  let resolve; pendingImport = new Promise(r => {resolve = r;});
  const work = e.buellImportRun.onclick();
  e.buellImportPath.handlers.input(); resolve({eeprom}); await work;
  assert.match(e.buellImportFull.textContent, /Selection changed/);
})().catch(error => { console.error(error); process.exitCode = 1; });
