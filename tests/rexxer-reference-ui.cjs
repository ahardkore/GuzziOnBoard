'use strict';
const assert = require('node:assert/strict');
const bundle = require('../web/rexxer-reference.json');
const e = Object.fromEntries(['rexxerLoad', 'rexxerSearch', 'rexxerOut'].map(id => [id, {
  value:'', textContent:'', disabled:false, handlers:{}, addEventListener(event, fn) {this.handlers[event] = fn;}
}]));
global.document = { getElementById:id => e[id] };
global.fetch = async url => { assert.equal(url, 'rexxer-reference.json'); return {ok:true, json:async () => bundle}; };
require('../web/rexxer-reference.js');
(async () => {
  await e.rexxerLoad.handlers.click();
  assert.match(e.rexxerOut.textContent, /108 distinct entries; source prose says 84/);
  e.rexxerSearch.value = 'marelli_4aa'; e.rexxerSearch.handlers.input();
  assert.match(e.rexxerOut.textContent, /1 match/); assert.match(e.rexxerOut.textContent, /get_marelli_4aa/);
  assert.doesNotMatch(e.rexxerOut.textContent, /get_bosch_mg1/);
})().catch(e => {console.error(e); process.exitCode = 1;});
