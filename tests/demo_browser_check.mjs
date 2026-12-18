/* Exercise web/demo-api.js outside a browser.
 *
 * The hosted demo answers the workstation's own /api calls in the page, so it
 * has to be tested the way the page uses it: install the shim, then drive a
 * whole session through window.fetch. This harness provides the smallest DOM
 * the shim touches and asserts on the payload shapes app.js consumes.
 *
 * Run directly (node tests/demo_browser_check.mjs) or through
 * tests/test_demo_mode.py, which skips when node is unavailable.
 */
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import vm from 'node:vm';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const WEB = join(ROOT, 'web');

let failures = 0;
function check(name, condition, detail = '') {
  if (condition) {
    console.log(`  ok   ${name}`);
  } else {
    failures += 1;
    console.log(`  FAIL ${name}${detail ? ' — ' + detail : ''}`);
  }
}

/* ----------------------------------------------------------- tiny DOM */

function element(id = '') {
  const el = {
    id,
    className: '',
    dataset: {},
    children: [],
    innerHTML: '',
    firstChild: null,
    setAttribute() {},
    appendChild(child) { this.children.push(child); return child; },
    insertBefore(child) { this.children.unshift(child); return child; },
  };
  return el;
}

const body = element('body');
const document = {
  body,
  readyState: 'complete',
  title: '',
  createElement: () => element(),
  getElementById: () => null,
  querySelector: (sel) => (sel === 'main' ? null : null),
  querySelectorAll: () => [],
  addEventListener() {},
};

const demoData = JSON.parse(readFileSync(join(WEB, 'demo-data.json'), 'utf8'));

const sandboxFetch = async (url) => {
  const target = String(url);
  if (target.includes('demo-data.json')) {
    return { ok: true, status: 200, json: async () => demoData };
  }
  /* demo-lab.js fetches the bundled XDF definitions from the site; here
   * they come off disk, which is where the deployed copies come from too. */
  const marker = target.indexOf('xdfs/');
  if (marker >= 0) {
    const file = join(ROOT, 'guzzionboard', 'xdfs', target.slice(marker + 5));
    return {
      ok: true, status: 200,
      text: async () => readFileSync(file, 'latin1'),
      arrayBuffer: async () => { const bytes = readFileSync(file); return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength); },
    };
  }
  throw new Error(`unexpected network call: ${url}`);
};

const windowObj = {
  fetch: sandboxFetch,
  location: { href: 'https://example.github.io/GuzziOnBoard/web/index.html' },
};

const context = vm.createContext({
  window: windowObj,
  document,
  fetch: sandboxFetch,
  Response,
  TextDecoder,
  URL,
  URLSearchParams,
  performance,
  Date,
  Math,
  JSON,
  console,
  setTimeout,
  isFinite,
  setInterval,
  clearInterval,
  parseInt,
  parseFloat,
  Object,
  Number,
  String,
  Array,
  Error,
  Promise,
  Uint8Array,
  Int16Array,
  Int32Array,
  Uint32Array,
  DataView,
  ArrayBuffer,
  RegExp,
  Boolean,
  Function,
});
context.globalThis = context;

vm.runInContext(readFileSync(join(WEB, 'demo-api.js'), 'utf8'), context,
  { filename: 'demo-api.js' });
vm.runInContext(readFileSync(join(WEB, 'demo-lab.js'), 'utf8'), context,
  { filename: 'demo-lab.js' });

const api = async (path, options = {}) => {
  const response = await context.window.fetch(path, options);
  const payload = await response.json();
  return { status: response.status, payload };
};
const post = (path, body) =>
  api(path, { method: 'POST', body: JSON.stringify(body || {}) });

/* -------------------------------------------------------------- drive */

console.log('demo-api.js (hosted demo backend)');

// Synthetic item flags contradict header defaults; no motorcycle data is used.
const layoutFixture = `<XDFFORMAT><XDFHEADER><deftitle>Layout</deftitle>
<DEFAULTS signed="1" lsbfirst="0" float="0"/><REGION size="0x100"/></XDFHEADER>
<XDFTABLE uniqueid="cells"><title>Cells</title>
<XDFAXIS id="x"><indexcount>3</indexcount></XDFAXIS><XDFAXIS id="y"><indexcount>2</indexcount></XDFAXIS>
<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x06" mmedaddress="0x20"
mmedelementsizebits="16" mmedrowcount="2" mmedcolcount="3"/><MATH equation="X"/></XDFAXIS>
</XDFTABLE><XDFCHECKSUM/></XDFFORMAT>`;
const lab = context.window.GUZZI_DEMO.lab;
const layout = lab.parseXdf(layoutFixture, 'synthetic.xdf');
const layoutBytes = new Uint8Array(256);
[1, 4, 2, 5, 3, 6].forEach((value, i) => { layoutBytes[0x20 + 2 * i] = value; });
const layoutRendered = lab.renderXdf(layout, { bytes: layoutBytes }, 0);
check('hosted XDF honors item-level unsigned little-endian column-major layout',
  JSON.stringify(layoutRendered.tables[0].raw_values) === '[[1,2,3],[4,5,6]]');
check('hosted parser retains unnamed checksum declarations',
  layout.checksums[0] === '(unnamed checksum #1)');
const appliedLayout = lab.applyXdfChanges(layout, { bytes: layoutBytes }, [
  {kind:'table', id:'cells', row:0, col:1, expected_raw:2, value:4660},
  {kind:'table', id:'cells', row:1, col:2, expected_raw:6, value:22136},
], 0);
check('hosted multi-cell edits preserve both exact little-endian column-major locations',
  appliedLayout.bytes[0x24] === 0x34 && appliedLayout.bytes[0x25] === 0x12
  && appliedLayout.bytes[0x2a] === 0x78 && appliedLayout.bytes[0x2b] === 0x56
  && layoutBytes[0x24] === 2 && layoutBytes[0x2a] === 6);
const floatLayout = lab.parseXdf(layoutFixture.replace('mmedtypeflags="0x06"', 'mmedtypeflags="0x10002"')
  .replace('<XDFCHECKSUM/>', '<XDFCONSTANT uniqueid="valid"><title>Valid</title><EMBEDDEDDATA mmedaddress="0x10" mmedelementsizebits="8" mmedtypeflags="0"/></XDFCONSTANT>'), 'float.xdf');
check('hosted parser refuses 16-bit non-IEEE float layouts instead of interpreting them as integers',
  floatLayout.tables.length === 0 && floatLayout.unsupported.length === 1);

const unlockedFixture = `<XDFFORMAT><XDFHEADER><deftitle>Unlocked</deftitle>
<DEFAULTS signed="0" lsbfirst="1" float="0"/><REGION size="0x80"/></XDFHEADER>
<XDFCONSTANT uniqueid="0x10"><title>FloatGain</title>
<EMBEDDEDDATA mmedtypeflags="0x10002" mmedaddress="0x04" mmedelementsizebits="32"/>
<MATH equation="X * 2"/></XDFCONSTANT>
<XDFTABLE uniqueid="0x20"><title>BaseTable</title>
<XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS><XDFAXIS id="y"><indexcount>1</indexcount></XDFAXIS>
<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x10" mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="2"/><MATH equation="X"/></XDFAXIS>
</XDFTABLE>
<XDFTABLE uniqueid="0x21"><title>CrossTable</title>
<XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS><XDFAXIS id="y"><indexcount>1</indexcount></XDFAXIS>
<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x14" mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="2"/><MATH equation="X + THAT(0x20; ROW(); COL(); FALSE)"/></XDFAXIS>
</XDFTABLE>
<XDFFLAG uniqueid="0x30"><title>LambdaSwitch</title>
<EMBEDDEDDATA mmedaddress="0x20" mmedelementsizebits="8"/><mask>0x04</mask></XDFFLAG>
<XDFPATCH uniqueid="0x40"><title>ChecksumBypass</title>
<XDFPATCHENTRY address="0x30" datasize="2" patchdata="9090" basedata="7508"/></XDFPATCH>
</XDFFORMAT>`;
const unlockedDef = lab.parseXdf(unlockedFixture, 'unlocked.xdf');
const unlockedBytes = new Uint8Array(0x80);
new DataView(unlockedBytes.buffer).setFloat32(0x04, 1.5, true);
unlockedBytes[0x10] = 10; unlockedBytes[0x11] = 20;
unlockedBytes[0x14] = 3;  unlockedBytes[0x15] = 7;
unlockedBytes[0x20] = 0x01;
unlockedBytes[0x30] = 0x75; unlockedBytes[0x31] = 0x08;
const unlockedRendered = lab.renderXdf(unlockedDef, { bytes: unlockedBytes }, 0);
check('hosted XDF decodes 32-bit IEEE-754 floats, THAT(...) cross-tables, flags, and patches',
  unlockedRendered.constants[0]?.value === 3
  && JSON.stringify(unlockedRendered.tables[1]?.values) === '[[13,27]]'
  && unlockedRendered.flags[0]?.value === false
  && unlockedRendered.patches[0]?.state === 'unapplied'
  && unlockedRendered.patches[0]?.can_apply === true,
  JSON.stringify({ c: unlockedRendered.constants[0]?.value, t: unlockedRendered.tables[1]?.values, f: unlockedRendered.flags[0]?.value, p: unlockedRendered.patches[0], e: unlockedRendered.errors, u: unlockedRendered.unsupported }));
const unlockedApplied = lab.applyXdfChanges(unlockedDef, { bytes: unlockedBytes }, [
  { kind: 'constant', id: '0x10', expected_raw: 1.5, value: 5.0 },
  { kind: 'flag', id: '0x30', expected_raw: 0x01, value: true },
  { kind: 'patch', id: '0x40', expected_hex: ['7508'], value: true },
], 0);
const unlockedAfter = lab.renderXdf(unlockedDef, { bytes: unlockedApplied.bytes }, 0);
check('hosted XDF encodes float constants, toggles flag masks preserving sibling bits, and applies patches',
  unlockedAfter.constants[0].value === 5
  && unlockedApplied.bytes[0x20] === 0x05
  && unlockedAfter.flags[0].value === true
  && unlockedAfter.patches[0].applied === true
  && unlockedApplied.bytes[0x30] === 0x90 && unlockedApplied.bytes[0x31] === 0x90);


check('every hosted-demo API route has a browser implementation',
  Object.keys(context.window.GUZZI_DEMO.localOnly).length === 0,
  Object.keys(context.window.GUZZI_DEMO.localOnly).join(', '));

const cdatDemo = await post('/api/tools/ecu-tune', {path: '/not-a-real-file.cdat'});
check('the demo refuses local-path cdat inspection and points to the local file editor',
  cdatDemo.status === 501 && cdatDemo.payload.code === 'demo_local_only'
  && /file picker/.test(cdatDemo.payload.error));

const tunerproDemo = await post('/api/tools/tunerpro', {kind: 'adx', data_base64: 'PEFEWEZPUk1BVC8+'});
check('the hosted demo explicitly refuses TunerPro inspection',
  tunerproDemo.status === 501 && tunerproDemo.payload.code === 'demo_local_only');

const catalog = await api('/api/catalog');
check('catalog loads', catalog.status === 200 && catalog.payload.ecus.length > 0);
check('catalog carries every family',
  catalog.payload.summary.ecu_count === catalog.payload.ecus.length);
check('catalog has vehicles', catalog.payload.vehicles.length > 100);

const resolved = await api(
  '/api/catalog/resolve?make=Moto%20Guzzi&model=Griso%201200%208V&year=2012');
check('resolve finds the Griso', resolved.payload.matches.length === 1
  && resolved.payload.matches[0].ecu === '5am');
check('resolve carries the ECU detail',
  resolved.payload.matches[0].ecu_detail.family === 'IAW 5AM');

const cross = await api('/api/catalog/resolve?make=Ducati&model=Monster%20900&year=2000');
if (cross.payload.matches.length) {
  const detail = cross.payload.matches[0];
  check('cross-brand entries stay low-confidence',
    ['inferred', 'unknown'].includes(detail.confidence), detail.confidence);
}

const selected = await post('/api/select', {
  make: 'Moto Guzzi', model: 'Griso 1200 8V', year: 2012, transport: 'simulator',
});
check('select resolves to the 5AM', selected.payload.ecu.id === '5am');
check('select reports the model notice',
  selected.payload.notices.some((n) => n.level === 'info'));

const demoStatus = await api('/api/status');
check('the hosted demo offers no real-bike transports',
  demoStatus.payload.transports.length === 1
  && demoStatus.payload.transports[0].id === 'simulator');
const staleHardwareChoice = await post('/api/select', {
  make: 'Moto Guzzi', model: 'Griso 1200 8V', year: 2012, transport: 'kline',
});
check('stale hardware preferences are coerced to the virtual demo',
  staleHardwareChoice.payload.transport === 'simulator'
  && !staleHardwareChoice.payload.notices.some((n) => n.level === 'danger'));
const virtualFromStale = await post('/api/connect', { mode: 'read_only' });
check('a crafted real-bike request still starts only the simulator',
  virtualFromStale.status === 200
  && virtualFromStale.payload.connected === true
  && virtualFromStale.payload.mode === 'simulator');
await post('/api/disconnect', {});

await post('/api/select', {
  make: 'Moto Guzzi', model: 'Griso 1200 8V', year: 2012, transport: 'simulator',
});
const connected = await post('/api/connect', { mode: 'simulator' });
check('simulator connects', connected.payload.connected === true);
check('connected status carries diagnostics',
  !!connected.payload.diagnostics && connected.payload.diagnostics.init.ok);
check('status is labelled as the demo', connected.payload.demo === true);

const before = await api('/api/actuators');
check('actuators are blocked before identification',
  before.payload.actuators.every((a) => !a.decision.allowed));
check('the blocking check is named',
  before.payload.actuators[0].decision.checks.some(
    (c) => c.name === 'identified' && !c.passed));

const identity = await api('/api/identify');
check('identify returns the captured fields',
  identity.payload.fields.Hardware === 'IAW5AMHW610');
check('identify returns a raw block', /^[0-9a-f ]+$/.test(identity.payload.raw));

const params = await api('/api/parameters');
check('parameters come from the catalog', params.payload.parameters.length > 20);
check('parameters carry their confidence',
  params.payload.parameters.every((p) => !!p.confidence));

const live = await api('/api/live?keys=rpm,coolant_temp,throttle,battery');
check('live returns one sample per key', live.payload.samples.length === 4);
const rpm = live.payload.samples.find((s) => s.key === 'rpm');
check('rpm is a plausible idle', rpm.value > 900 && rpm.value < 3000, String(rpm.value));
check('samples carry raw bytes', /^[0-9a-f]{2}( [0-9a-f]{2})*$/.test(rpm.raw));
check('derived channels are labelled derived',
  live.payload.derived.every((d) => d.derived === true));

const dtcs = await api('/api/dtcs');
check('fault memory has the seeded codes', dtcs.payload.dtcs.length === 2);
check('fault codes are decoded', dtcs.payload.dtcs[0].code === 'P0130'
  && dtcs.payload.dtcs[0].description.length > 0);
check('fault read carries observed context',
  Object.keys(dtcs.payload.context).length > 0 && !!dtcs.payload.context_note);
check('clearing is gated by a decision', dtcs.payload.clear.allowed === true
  && !!dtcs.payload.clear.token);

const badToken = await post('/api/dtcs/clear', { token: 'nope' });
check('a forged token is refused', badToken.status === 403);

const cleared = await post('/api/dtcs/clear', { token: dtcs.payload.clear.token });
check('clearing empties fault memory', cleared.payload.remaining.length === 0);

const reused = await post('/api/dtcs/clear', { token: dtcs.payload.clear.token });
check('a token is consumed on use', reused.status === 403);

/* The engine is running, so an engine-off actuator must stay blocked. */
const running = await api('/api/actuators');
const pump = running.payload.actuators.find((a) => a.key === 'fuel_pump')
  || running.payload.actuators[0];
check('engine-off actuators are blocked while it runs', !pump.decision.allowed
  && pump.decision.checks.some((c) => c.name === 'engine-off' && !c.passed));

await post('/api/sim/engine', { running: false });
await api('/api/live?keys=rpm,battery');          // observe the stopped engine
const stopped = await api('/api/actuators');
const pump2 = stopped.payload.actuators.find((a) => a.key === pump.key);
check('stopping the engine unblocks the pulse', pump2.decision.allowed === true,
  pump2.decision.reason);

const pulse = await post('/api/actuators/pulse',
  { key: pump2.key, token: pump2.decision.token });
check('a pulse is bounded', pulse.payload.ok === true
  && pulse.payload.duration_s <= pump2.max_pulse_s);

const sim = await api('/api/sim');
check('the simulated bike is drivable', sim.payload.available === true
  && sim.payload.engine.running === false);
check('every seeded fault is offered', sim.payload.faults.length >= 9);

const seeded = await post('/api/sim/faults', { key: 'air_leak', active: true });
check('a fault can be seeded',
  seeded.payload.faults.find((f) => f.key === 'air_leak').active === true);

await post('/api/sim/engine', { running: true });
const leaking = await api('/api/live?keys=rpm,stepper_position,stepper_base');
const leakRpm = leaking.payload.samples.find((s) => s.key === 'rpm').value;
check('the air leak raises idle before any code appears', leakRpm > 1500,
  String(leakRpm));

const scan = await post('/api/discover', { start: 0x30, end: 0x40 });
check('the discovery sweep is read-only and answers',
  scan.payload.scanned === 17 && scan.payload.answered > 0);

/* ------------------------------------------- demo-lab.js: the workbench */

console.log('\ndemo-lab.js (the simulated workbench)');

/* Memory: read, backup, validate, write, verify — all against a flash image
 * synthesised in the page, with the job compressed to a few seconds. */
const memory = await api('/api/memory');
check('memory describes the ECU', memory.status === 200
  && memory.payload.capabilities.read_supported === true);
check('memory says the image is simulated', memory.payload.simulated === true
  && /simulat/i.test(JSON.stringify(memory.payload.demo_note || '')));
check('memory offers regions to read',
  Object.keys(memory.payload.capabilities.regions).length > 0);

const demoSecurity = await api('/api/security');
check('the virtual connector starts with its demo-only key fixture ready',
  demoSecurity.payload.unverified_keys_accepted === true);
check('the virtual hardware checklist is already complete',
  connected.payload.vehicle_state.checklist_accepted === true);

const started = await post('/api/memory/backup', { region: 'flash' });
check('a backup starts a job', started.status === 202
  && started.payload.state === 'running',
  JSON.stringify(started).slice(0, 300));
check('the job says how far it is compressed',
  started.payload.compression.real_seconds > 1000
  && started.payload.compression.demo_seconds < 10
  && /Time-compressed/.test(started.payload.compression.note));
check('progress carries a real-world ETA as well as the demo one',
  started.payload.progress.real_eta_s > started.payload.progress.eta_s);

let job = started.payload;
const deadline = Date.now() + 30000;
while (job.state === 'running' && Date.now() < deadline) {
  await new Promise((r) => setTimeout(r, 120));
  job = (await api('/api/memory/progress')).payload;
}
check('the backup finishes', job.state === 'done', job.state);
check('the backup is labelled simulated', job.simulated === true
  && /simulat/i.test(job.note));
const imagePath = job.result && job.result.path;
check('the backup produced an image path', !!imagePath, String(imagePath));
check('the backup verified itself by reading twice',
  job.result.verified === true && job.result.attempts === 2);
const describe = job.result.describe;
check('the image carries both hashes',
  /^[0-9a-f]{64}$/.test(describe.checksums.sha256)
  && typeof describe.checksums.sum16 === 'number');
check('the image looks like firmware, not noise',
  describe.vector_table === true && describe.blank === false);

/* The base map: a verified backup has to leave a guaranteed way back
 * behind it, and the write gate has to depend on it. */
const noBaseYet = memory.payload.base_map;
check('memory reports the base map state up front',
  !!noBaseYet && noBaseYet.intact === false && /no base map/.test(noBaseYet.reason || ''),
  JSON.stringify(noBaseYet).slice(0, 160));

const baseMap = await api('/api/memory/basemap');
check('the verified backup became the base map',
  baseMap.status === 200 && baseMap.payload.base_map.intact === true
  && baseMap.payload.base_map.path === imagePath,
  JSON.stringify(baseMap.payload.base_map).slice(0, 180));
check('the restore plan names the file and the order',
  baseMap.payload.restore.ready === true
  && baseMap.payload.restore.steps.length >= 4
  && baseMap.payload.restore.steps.join(' ').includes(imagePath));

const secondSave = await post('/api/memory/basemap', { path: imagePath });
check('a later image does not displace the original calibration',
  secondSave.status === 200 && secondSave.payload.result.is_base_map === false
  && secondSave.payload.base_map.path === imagePath);

const validated = await post('/api/memory/validate', { path: imagePath });
check('the backup validates', validated.status === 200
  && validated.payload.ok === true);
check('validation names its checks',
  validated.payload.findings.some((f) => f.check === 'size')
  && validated.payload.fatal === 0);

const preGate = await post('/api/memory/check-write', { region: 'flash' });
check('a write is refused before programming is armed',
  preGate.payload.allowed === false);
const sloppyAck = await post('/api/programming/enable', { acknowledgement: 'yes' });
check('the acknowledgement must be exact', sloppyAck.status === 403);
const progEnable = await post('/api/programming/enable', {
  acknowledgement: memory.payload.acknowledgement,
});
check('programming can be armed with the exact acknowledgement',
  progEnable.payload.programming_enabled === true);
const runningGate = await post('/api/memory/check-write', { region: 'flash' });
check('programming refuses a running engine in the demo too',
  runningGate.payload.allowed === false
  && runningGate.payload.checks.some(c => c.name === 'engine-off' && !c.passed));
await post('/api/sim/engine', { running: false });
await api('/api/live');
const gate = await post('/api/memory/check-write', { region: 'flash' });
check('arming programming unblocks the write', gate.payload.allowed === true,
  gate.payload.reason);

const written = await post('/api/memory/write',
  { path: imagePath, token: gate.payload.token });
check('a write starts a job', written.status === 202
  && written.payload.state === 'running');
let wjob = written.payload;
const wdeadline = Date.now() + 30000;
while (wjob.state === 'running' && Date.now() < wdeadline) {
  await new Promise((r) => setTimeout(r, 120));
  wjob = (await api('/api/memory/progress')).payload;
}
check('the write finishes and verifies', wjob.state === 'done'
  && wjob.result.verified === true, wjob.state);
check('the write admits it is a simulation of the riskiest operation',
  wjob.result.simulated === true && /refuses/.test(wjob.result.note));

const replayedWrite = await post('/api/memory/write',
  { path: imagePath, token: gate.payload.token });
check('a write token is single-use (code token)',
  replayedWrite.status === 403 && replayedWrite.payload.code === 'token',
  `${replayedWrite.status} ${replayedWrite.payload.code}`);

/* The hardware-family safety gate. The demo's virtual bench carries an
 * image from a different hardware family (an HW1xx file for this HW6xx
 * ECU - the same class of mistake as flashing an HW1xx image into an HW3xx
 * ECU, which bricks it). It has to be refused at validation, at the write
 * gate, and on a direct write attempt that smuggles a token minted without
 * the image. */
const memView = await api('/api/memory');
const hazard = (memView.payload.demo_images || [])[0];
check('the demo bench lists its wrong-hardware-family fixture',
  !!hazard && /IAW5AMHW100/.test(String(hazard.hardware || '')),
  JSON.stringify(hazard || {}).slice(0, 140));
if (hazard) {
  const hv = await post('/api/memory/validate', { path: hazard.path });
  const hwFinding = (hv.payload.findings || [])
    .filter((f) => f.check === 'hardware')[0];
  check('validation flags the cross-family image as fatal',
    hv.status === 200 && hv.payload.ok === false
      && !!hwFinding && hwFinding.level === 'fatal',
    JSON.stringify(hwFinding || {}).slice(0, 160));

  const hg = await post('/api/memory/check-write',
    { region: 'flash', path: hazard.path });
  const hgFails = (hg.payload.checks || [])
    .filter((c) => !c.passed).map((c) => c.name);
  check('the write gate refuses the cross-family image by name',
    hg.status === 200 && hg.payload.allowed === false
      && hgFails.length === 1 && hgFails[0] === 'hardware-family',
    hg.payload.reason);

  const cleanGate = await post('/api/memory/check-write', { region: 'flash' });
  const forced = await post('/api/memory/write',
    { path: hazard.path, token: cleanGate.payload.token });
  check('a token cannot smuggle a cross-family image into the ECU',
    forced.status === 403 && /hardware-family/.test(String(forced.payload.error || '')),
    String(forced.payload.error || '').slice(0, 150));
}

/* Maps: the bundled XDFs, parsed in the page, against that image. */
const mapList = await api('/api/maps');
check('the bundled definitions are listed', mapList.payload.xdfs.length > 50);
check('the definitions say what is real and what is not',
  mapList.payload.simulated === true && /synthesi/i.test(mapList.payload.demo_note));
/* Every definition carries the fitment facts the chooser groups by, so a
 * map for another motorcycle cannot be picked by accident. */
const fitted = mapList.payload.xdfs.find((x) => x.tables > 20);
check('definitions say which motorcycles they are for',
  !!fitted.filename && !!fitted.family && Array.isArray(fitted.fits)
  && fitted.fits.length > 0 && !!fitted.fits[0].brand_label,
  JSON.stringify(fitted).slice(0, 160));
check('the library is grouped by bike and names the bench ECU',
  Array.isArray(mapList.payload.groups) && mapList.payload.groups.length > 3
  && mapList.payload.groups[0].families.length > 0
  && !!mapList.payload.vehicle.ecu_family,
  JSON.stringify(mapList.payload.vehicle));

/* Titles are not unique; selecting by one that is shared must be refused
 * rather than resolved by luck. */
const titleCounts = {};
mapList.payload.xdfs.forEach((x) => {
  if (x.title) titleCounts[x.title] = (titleCounts[x.title] || 0) + 1;
});
const sharedTitle = Object.keys(titleCounts).find((t) => titleCounts[t] > 1);
if (sharedTitle) {
  const ambiguous = await post('/api/maps/render', { path: imagePath, xdf: sharedTitle });
  check('an ambiguous XDF title is refused, not guessed at',
    ambiguous.status >= 400 && /different definitions/.test(
      String(ambiguous.payload.error || '')),
    String(ambiguous.payload.error || '').slice(0, 120));
}

const rendered = await post('/api/maps/render', { path: imagePath, xdf: fitted.filename });
check('a definition renders against the image', rendered.status === 200
  && rendered.payload.tables.length > 20,
  JSON.stringify(rendered.payload).slice(0, 140));
const table = rendered.payload.tables[0];
check('rendered tables carry a grid of values',
  Array.isArray(table.values) && table.values.length === table.rows
  && !!table.title);
check('the render is labelled simulated', rendered.payload.simulated === true);
const linkedTable = rendered.payload.tables.find((candidate) => {
  const legend = candidate.axes?.y?.legend;
  return legend && legend.applied > 4;
});
check('an axis linked to a legend carries the legend\'s labels, not indexes',
  !!linkedTable && linkedTable.y.length === linkedTable.rows
  && linkedTable.axes.y.editable === false
  && linkedTable.y.some((label, index) => label !== String(index)),
  linkedTable ? JSON.stringify(linkedTable.axes.y.legend) : 'no legend-linked table rendered');

const overlayTable = rendered.payload.tables.find((candidate) =>
  candidate.x.every((value) => Number.isFinite(Number(value)))
  && candidate.y.every((value) => Number.isFinite(Number(value)))
  && new Set(candidate.x.map(Number)).size === candidate.x.length
  && new Set(candidate.y.map(Number)).size === candidate.y.length);
if (overlayTable) {
  const stableRows = [0, 1, 2, 3].map(() => ({
    x: Number(overlayTable.x[0]), y: Number(overlayTable.y[0]),
    measured: 15, target: 14,
  }));
  const overlay = await post('/api/maps/analyze-log', {
    path: imagePath, xdf: fitted.filename, table: overlayTable.id,
    rows: stableRows, x_channel: 'x', y_channel: 'y',
    measured_afr_channel: 'measured', target_afr_channel: 'target',
    min_samples: 3, max_correction_percent: 5, max_afr_stddev: 0.5,
  });
  check('offline AFR overlay requires stable measured and target populations',
    overlay.status === 200 && overlay.payload.review_only === true
      && overlay.payload.proposals.length === 1
      && overlay.payload.cells[0].measured_afr_stddev === 0,
    JSON.stringify(overlay.payload).slice(0, 180));
  const timed = await post('/api/maps/analyze-log', {
    path: imagePath, xdf: fitted.filename, table: overlayTable.id,
    rows: [0, 0.5, 1, 1.5].map((time) => ({
      time, x: Number(overlayTable.x[0]), y: Number(overlayTable.y[0]),
      measured: 15, target: 14,
    })),
    x_channel: 'x', y_channel: 'y', measured_afr_channel: 'measured',
    target_afr_channel: 'target', time_channel: 'time', timestamp_unit: 'seconds',
    wideband_delay_ms: 0, settle_time_ms: 500, max_time_gap_ms: 500,
    min_cell_duration_ms: 500,
    min_samples: 2, max_correction_percent: 5, max_afr_stddev: 0.5,
  });
  check('hosted log analysis aligns timestamps and filters unsettled edges',
    timed.status === 200 && timed.payload.time_alignment.enabled === true
      && /linearly interpolated/.test(timed.payload.time_alignment.method)
      && timed.payload.skipped.transient === 2
      && timed.payload.time_alignment.timeline_points === 4
      && timed.payload.time_alignment.min_cell_duration_ms === 500
      && timed.payload.proposals.length === 1,
    JSON.stringify(timed.payload).slice(0, 220));
  const unstable = await post('/api/maps/analyze-log', {
    path: imagePath, xdf: fitted.filename, table: overlayTable.id,
    rows: [12, 14, 16, 18].map((measured) => ({
      x: Number(overlayTable.x[0]), y: Number(overlayTable.y[0]),
      measured, target: 14,
    })),
    x_channel: 'x', y_channel: 'y', measured_afr_channel: 'measured',
    target_afr_channel: 'target', min_samples: 3,
    max_correction_percent: 5, max_afr_stddev: 0.5,
  });
  check('variable AFR cells are overlaid but excluded from proposals',
    unstable.status === 200 && unstable.payload.proposals.length === 0
      && /variable/.test(unstable.payload.cells[0].eligibility),
    JSON.stringify(unstable.payload.cells[0] || {}));
  const constTarget = await post('/api/maps/analyze-log', {
    path: imagePath, xdf: fitted.filename, table: overlayTable.id,
    rows: [0, 1, 2, 3].map(() => ({
      x: Number(overlayTable.x[0]), y: Number(overlayTable.y[0]), measured: 14.52,
    })),
    x_channel: 'x', y_channel: 'y', measured_afr_channel: 'measured',
    target_afr_constant: 13.2, min_samples: 3, max_correction_percent: 12, max_afr_stddev: 0.5,
  });
  check('hosted log analysis supports constant target AFR without a target CSV column',
    constTarget.status === 200 && constTarget.payload.target_afr_mode === 'constant'
      && constTarget.payload.proposals.length === 1
      && Math.abs(constTarget.payload.cells[0].correction_percent - 10) < 0.05);
}

if (process.env.GUZZI_LOG_PARITY === '1') {
  const { spawnSync } = await import('node:child_process');
  let roundingSeed = 73421;
  const valuesToRound = [1.23445, 1.23455, 14.63765, 14.72175, -14.63765, 0, 2.675, -0.00005];
  for (let i = 0; i < 2000; i += 1) {
    roundingSeed = (roundingSeed * 1664525 + 1013904223) >>> 0;
    valuesToRound.push(((roundingSeed % 1200001) - 600000) / 20000);
  }
  const roundPython = spawnSync(process.env.PYTHON || 'python3', ['-c',
    'import json,sys; print(json.dumps([round(v,4) for v in json.load(sys.stdin)]))'], {
    input: JSON.stringify(valuesToRound), encoding: 'utf8', maxBuffer: 1024 * 1024,
  });
  if (roundPython.status !== 0) throw new Error(`Python rounding runner failed: ${roundPython.stderr}`);
  const roundExpected = JSON.parse(roundPython.stdout);
  check('Python/demo four-decimal rounding matches 2008 signed and half-step inputs',
    valuesToRound.every((value, i) => context.window.GUZZI_DEMO.lab.roundLog(value, 4) === roundExpected[i]));
  const parityTable = rendered.payload.tables.find((candidate) =>
    candidate.x.length >= 2 && candidate.y.length >= 1
    && candidate.x.every((v) => Number.isFinite(Number(v)))
    && candidate.y.every((v) => Number.isFinite(Number(v)))
    && new Set(candidate.x.map(Number)).size === candidate.x.length
    && new Set(candidate.y.map(Number)).size === candidate.y.length
    && candidate.values.every((row) => row.every((v) => Number.isFinite(Number(v)))));
  if (!parityTable) throw new Error('No suitable numeric table for log parity');
  const xa = Number(parityTable.x[0]), xb = Number(parityTable.x[1]), yy = Number(parityTable.y[0]);
  const makeRows = () => Array.from({ length: 31 }, (_, i) => ({
    t: i / 10, x: xa, y: yy, afr: 15, target: 14.7,
  }));
  const excursion = makeRows(); excursion[8].x = xb;
  const split = makeRows(); for (let i = 12; i < 20; i += 1) split[i].x = xb;
  const gap = makeRows().filter((_, i) => ![12, 13, 14].includes(i));
  const invalid = makeRows(); invalid[12].x = null;
  const duplicate = makeRows(); duplicate.push({ ...duplicate[15] });
  const missingTime = makeRows(); missingTime.push({ t: null, x: xa, y: yy, afr: null, target: 14.7 });
  const stateOnly = makeRows().map((r, i) => ({ ...r, afr: i % 5 === 0 ? 15 : null }));
  const rejected = makeRows(); rejected[15].afr = 31;
  const varianceBoundary = makeRows().map((r, i) => ({ ...r, afr: i % 2 ? 14.2 : 15.2 }));
  const nonDecimal = makeRows(); nonDecimal[12].x = '0x10';
  const duplicateConflict = makeRows(); duplicateConflict.push({ ...duplicateConflict[15], x: xb, afr: null });
  const axisExcursion = makeRows(); axisExcursion[12].x = Math.max(xa, xb, ...parityTable.x.map(Number)) + 1;
  const invalidTarget = makeRows(); invalidTarget[13].target = null;
  const rowsMs = makeRows().map((r) => ({ ...r, t: Math.round(r.t * 1000) })).reverse();
  const epoch = makeRows().map((r) => ({ ...r, t: r.t + 1700000000 })); epoch[11].x = xb;
  const cases = [
    { name: 'stable', rows: makeRows() },
    { name: 'interior', rows: excursion },
    { name: 'split', rows: split, settle_time_ms: 0 },
    { name: 'gap', rows: gap, settle_time_ms: 0 },
    { name: 'invalid', rows: invalid, settle_time_ms: 0 },
    { name: 'duplicate', rows: duplicate, settle_time_ms: 0 },
    { name: 'unknown-time', rows: missingTime, settle_time_ms: 0 },
    { name: 'state-only', rows: stateOnly, settle_time_ms: 0 },
    { name: 'rejected-afr', rows: rejected, settle_time_ms: 0 },
    { name: 'variance-boundary', rows: varianceBoundary, settle_time_ms: 0, max_afr_stddev: 0.5 },
    { name: 'nondecimal-state', rows: nonDecimal, settle_time_ms: 0 },
    { name: 'conflicting-state-only-duplicate', rows: duplicateConflict, settle_time_ms: 0 },
    { name: 'outside-axis', rows: axisExcursion, settle_time_ms: 0 },
    { name: 'invalid-target', rows: invalidTarget, target_afr_channel: 'target', settle_time_ms: 0 },
    { name: 'no-time', rows: split, time_channel: '' },
    { name: 'milliseconds-delay-reordered', rows: rowsMs, timestamp_unit: 'milliseconds', wideband_delay_ms: 200 },
    { name: 'epoch', rows: epoch, wideband_delay_ms: 160, settle_time_ms: 0 },
    { name: 'rate-limit', rows: excursion, max_x_rate_per_s: 0.01, settle_time_ms: 0 },
    { name: 'rate-reversal-exact', rows: [
      { t: 0, x: xa, y: yy, afr: null },
      { t: 1, x: xa + (xb - xa) * 0.4, y: yy, afr: 15 },
      { t: 2, x: xa, y: yy, afr: null },
    ], settle_time_ms: 0, max_time_gap_ms: 1000, min_cell_duration_ms: 0, min_samples: 1,
    max_x_rate_per_s: Math.abs(xb - xa) * 0.2 },
    { name: 'rate-reversal-nonzero-dwell', rows: Array.from({ length: 31 }, (_, i) => ({
      t: i / 10, x: xa + (i % 2 ? (xb - xa) * 0.4 : 0), y: yy, afr: 15,
    })), settle_time_ms: 200, min_cell_duration_ms: 1000,
    max_x_rate_per_s: Math.abs(xb - xa) },
    { name: 'rate-invalid-neighbour', rows: [
      { t: 0, x: xa, y: yy, afr: null }, { t: 0.05, x: null, y: yy, afr: null },
      { t: 0.1, x: xa, y: yy, afr: 15 }, { t: 0.2, x: xa, y: yy, afr: null },
    ], settle_time_ms: 0, min_cell_duration_ms: 0, min_samples: 1, max_x_rate_per_s: 5 },
    { name: 'no-rate-invalid-neighbour', rows: [
      { t: 0, x: xa, y: yy, afr: null }, { t: 0.05, x: null, y: yy, afr: null },
      { t: 0.1, x: xa, y: yy, afr: 15 }, { t: 0.2, x: xa, y: yy, afr: null },
    ], settle_time_ms: 0, min_cell_duration_ms: 0, min_samples: 1 },
    { name: 'channel-target', rows: split, target_afr_channel: 'target', settle_time_ms: 0 },
    { name: 'table-target', rows: split, target_afr_table: { x: [xa, xb], y: [yy], values: [[14, 15]] }, settle_time_ms: 0 },
    { name: 'narrow-target-axis', rows: makeRows().map(r => ({...r, x: (xa + xb) / 2 + 5e-11})), target_afr_table: { x: [(xa + xb) / 2, (xa + xb) / 2 + 1e-10], y: [yy], values: [[14, 15]] }, settle_time_ms: 0 },
  ];
  for (let seed = 0; seed < 30; seed += 1) {
    let value = seed + 1;
    const generated = makeRows().map((r) => {
      value = (value * 1664525 + 1013904223) >>> 0;
      return { ...r, x: value % 4 === 0 ? xb : xa, afr: value % 17 === 0 ? null : 15 };
    });
    cases.push({ name: `generated-${seed}`, rows: generated, settle_time_ms: seed % 2 ? 0 : 500 });
  }
  for (let seed = 0; seed < 200; seed += 1) {
    let state = seed * 11939 + 12;
    const rand = () => { state = (state * 1664525 + 1013904223) >>> 0; return state / 4294967296; };
    let stateX = xa;
    const rows = Array.from({ length: 80 }, (_, i) => {
      if (i % 10 === 0) stateX = [xa, xb, xa + (xb - xa) * 0.49, xa + (xb - xa) * 0.51][Math.floor(rand() * 4)];
      return { t: (seed % 4 === 0 ? 1700000000 : 0) + i / 10, x: stateX, y: yy,
        afr: rand() < 0.08 ? null : Math.round((14.7 + (rand() - 0.5) * 1.1) * 10000) / 10000,
        target: 14.7 };
    });
    if (seed % 11 === 0) rows[25].x = null;
    if (seed % 17 === 0) rows.push({ ...rows[45] });
    if (seed % 13 === 0) rows.reverse();
    cases.push({ name: `varied-${seed}`, rows, settle_time_ms: seed % 2 ? 0 : 200,
      wideband_delay_ms: seed % 3 ? 0 : 100, min_cell_duration_ms: seed % 2 ? 0 : 500 });
  }
  for (let seed = 0; seed < 100; seed += 1) {
    let state = seed + 437;
    const rows = Array.from({ length: 19 }, (_, i) => {
      state = (state * 1664525 + 1013904223) >>> 0;
      return { t: i / 10, x: xa, y: yy, afr: 14.4 + ((state >>> 12) % 6000) / 10000, target: 14.7 };
    });
    function compensated(values) {
      let sum = 0, correction = 0;
      values.forEach(value => { const next = sum + value; correction += Math.abs(sum) >= Math.abs(value)
        ? (sum - next) + value : (value - next) + sum; sum = next; });
      return sum + correction;
    }
    const mean = compensated(rows.map(row => row.afr)) / rows.length;
    const sd = Math.sqrt(compensated(rows.map(row => (row.afr - mean) ** 2)) / rows.length);
    cases.push({ name: `threshold-${seed}`, rows, settle_time_ms: 0, min_cell_duration_ms: 0, max_afr_stddev: sd });
    if (seed < 50) for (const delta of [-2e-9, -5e-10, 5e-10, 2e-9]) {
      cases.push({ name: `threshold-offset-${seed}-${delta}`, rows, settle_time_ms: 0, min_cell_duration_ms: 0, max_afr_stddev: sd + delta });
    }
  }
  for (const count of [10, 20, 100, 250, 1000, 5000]) {
    const rows = Array.from({ length: count }, (_, i) => ({
      t: i / 100, x: xa, y: yy, afr: i % 2 ? 14.2 : 15.2, target: 14.7,
    }));
    cases.push({ name: `variance-limit-${count}`, rows, settle_time_ms: 0, min_cell_duration_ms: 0 });
  }
  if (process.env.GUZZI_LOG_STRESS === '1') {
    cases.push({ name: '200000-stable', settle_time_ms: 0, rows: Array.from({ length: 200000 }, (_, i) => ({
      t: i / 100, x: xa, y: yy, afr: 15, target: 14.7,
    })) });
  }
  cases.push({
    name: 'lambda-row-sync', time_channel: '', afr_unit: 'lambda', stoich_afr: 14.5,
    target_afr_constant: 14.5, min_samples: 3,
    rows: Array.from({ length: 5 }, () => ({ x: xa, y: yy, afr: 1.05 })),
  });
  cases.push({
    name: 'bilinear-row-sync', time_channel: '', binning_mode: 'bilinear',
    target_afr_constant: 14.7, min_samples: 1,
    rows: Array.from({ length: 6 }, () => ({
      x: (parityTable.x.map(Number)[0] + parityTable.x.map(Number)[1]) / 2,
      y: (parityTable.y.map(Number)[0] + parityTable.y.map(Number)[1]) / 2,
      afr: 15.1,
    })),
  });
  const bodyFor = (c) => {
    const { name, ...rest } = c;
    return { path: imagePath, xdf: fitted.filename, table: parityTable.id,
      x_channel: 'x', y_channel: 'y', measured_afr_channel: 'afr',
      ...(c.target_afr_channel || c.target_afr_table ? {} : { target_afr_constant: 14.7 }),
      time_channel: 't', min_samples: 3, max_time_gap_ms: 250,
      ...rest };
  };
  const bodies = cases.map(bodyFor);
  const python = spawnSync(process.env.PYTHON || 'python3', ['tests/demo_log_parity.py'], {
    cwd: ROOT, input: JSON.stringify({ table: parityTable, bodies }), encoding: 'utf8', maxBuffer: 20 * 1024 * 1024,
  });
  if (python.status !== 0) throw new Error(`Python parity runner failed: ${python.stderr}`);
  const expected = JSON.parse(python.stdout);
  const fields = ['analysis_contract', 'rows_received', 'rows_used', 'rows_used_in_selected_visits', 'skipped', 'cells', 'proposals'];
  function resultShape(payload) {
    const result = Object.fromEntries(fields.map((field) => [field, payload[field]]));
    if (result.proposals) result.proposals = result.proposals.map((p) => ({
      ...p, proposed_value: Math.round(p.proposed_value * 1e9) / 1e9,
    }));
    return result;
  }
  for (let i = 0; i < cases.length; i += 1) {
    const actual = await post('/api/maps/analyze-log', bodies[i]);
    const left = JSON.stringify(resultShape(actual.payload)), right = JSON.stringify(resultShape(expected[i]));
    if (cases[i].name === 'rate-reversal-exact') check('rate reversal is refused in demo',
      actual.payload.skipped.transient === 1 && actual.payload.proposals.length === 0);
    if (cases[i].name === 'rate-reversal-nonzero-dwell') check('reversals do not gain dwell in demo',
      actual.payload.rows_used === 0 && actual.payload.proposals.length === 0);
    if (cases[i].name === 'rate-invalid-neighbour') check('invalid rate segment is refused in demo',
      actual.payload.skipped.alignment_gap === 1 && actual.payload.proposals.length === 0);
    if (cases[i].name === 'no-rate-invalid-neighbour') check('exact zero-window state without rate remains usable in demo',
      actual.payload.rows_used === 1 && actual.payload.proposals.length === 1);
    // Compare parsed values rather than object key insertion order.
    const { isDeepStrictEqual } = await import('node:util');
    check(`Python/demo log parity: ${cases[i].name}`,
      actual.status === 200 && isDeepStrictEqual(resultShape(actual.payload), resultShape(expected[i])),
      `demo=${left.slice(0, 350)} python=${right.slice(0, 350)}`);
  }
}

/* The advanced builder changes a copy of the protected base map only when an
 * inspectable recommendation and exact liability acknowledgement accompany
 * explicit, optimistic-locked cells. No generic tune values are bundled. */
const buildDefinition = mapList.payload.xdfs.find((x) => x.family === '5AM' && x.tables > 20);
const buildRendered = buildDefinition.filename === fitted.filename
  ? rendered : await post('/api/maps/render', { path: imagePath, xdf: buildDefinition.filename });
const editable = buildRendered.payload.tables.find((t) => t.equation === 'X'
  && t.raw_values && t.raw_values[0]
  && Number.isFinite(Number(t.raw_values[0][0]))
  && Number(t.raw_values[0][0]) < (t.signed
    ? (2 ** (t.size_bits - 1)) - 1 : (2 ** t.size_bits) - 1));
if (editable) {
  const beforeValue = Number(editable.values[0][0]);
  const buildBody = {
    use_base_map: true, region: 'flash', xdf: buildDefinition.filename,
    changes: [{
      kind: 'table', id: editable.id, row: 0, col: 0,
      expected_raw: editable.raw_values[0][0], value: beforeValue + 1,
      x: editable.x[0], y: editable.y[0],
    }],
    recommendation: {
      title: 'Hosted demo evidence fixture',
      url: 'https://example.org/traceable-demo-recommendation',
      rationale: 'A synthetic recommendation for the synthetic browser image only.',
    },
    acknowledgement: 'I understand modified maps can damage the engine and accept responsibility',
  };
  const researchBody = { ...buildBody, expected_source_sha256: buildRendered.payload.source.sha256,
    expected_xdf_sha256: buildRendered.payload.xdf.sha256 };
  const research = await post('/api/maps/research-preview', researchBody);
  check('hosted research preview locks source and XDF and does not save a candidate',
    research.status === 200 && research.payload.research_only === true
      && research.payload.writes_file === false && research.payload.diff.identical === false,
    JSON.stringify(research.payload).slice(0, 180));
  const staleResearch = await post('/api/maps/research-preview', { ...researchBody, expected_xdf_sha256: '0'.repeat(64) });
  check('hosted research preview refuses a stale XDF hash', staleResearch.status === 400);
  const previewed = await post('/api/maps/preview', buildBody);
  check('a map plan is quantized and diffed without writing a file',
    previewed.status === 200 && previewed.payload.writes_file === false
      && previewed.payload.changes.length === 1
      && previewed.payload.diff.identical === false,
    JSON.stringify(previewed.payload).slice(0, 160));
  buildBody.expected_plan_sha256 = previewed.payload.plan_sha256;
  const built = await post('/api/maps/build', buildBody);
  check('an evidence-backed map build creates a new image',
    built.status === 201 && built.payload.path !== imagePath
      && built.payload.changes.length === 1,
    String(built.payload.error || built.payload.path));
  const dynoChanges = [{
    kind: 'table', id: editable.id, row: 0, col: 0,
    expected_raw: editable.raw_values[0][0], value: beforeValue + 1,
    x: editable.x[0], y: editable.y[0],
  }];
  if (buildRendered.payload.flags?.length) {
    const fl = buildRendered.payload.flags[0];
    dynoChanges.push({ kind: 'flag', id: fl.id, expected_raw: fl.raw, value: !fl.value });
  }
  const dynoBody = {
    use_base_map: true, region: 'flash', xdf: buildDefinition.filename,
    changes: dynoChanges,
    recommendation: {
      mode: 'dyno',
      title: 'Dyno run #4 steady-state sweep',
      url: '',
      rationale: 'Local chassis dyno AFR log sweep on Griso 1200 8V fixture.',
    },
    acknowledgement: 'I understand modified maps can damage the engine and accept responsibility',
  };
  const dynoPreview = await post('/api/maps/preview', dynoBody);
  dynoBody.expected_plan_sha256 = dynoPreview.payload.plan_sha256;
  const dynoBuilt = await post('/api/maps/build', dynoBody);
  check('custom dyno build mode succeeds without external URL and toggles XDF flags',
    dynoBuilt.status === 201
      && dynoBuilt.payload.manifest.recommendation.status === 'dyno-authored-not-endorsed'
      && dynoBuilt.payload.changes.length === dynoChanges.length,
    JSON.stringify(dynoBuilt.payload.error || dynoBuilt.payload.manifest?.recommendation));
  const writerUnlock = await post('/api/programming/unlock-writer', {
    acknowledgement: 'I have an external recovery plan and accept unverified ECU write risk',
  });
  check('hosted programming unlock-writer enables implemented hardware writers with exact acknowledgement',
    writerUnlock.status === 200 && writerUnlock.payload.unverified_hardware_writes_enabled === true);
  const attested = await post('/api/memory/attest-backup', {
    path: imagePath,
    region: 'flash',
    save_base_map: true,
    acknowledgement: 'I confirm this file is a verified full backup from this exact ECU',
  });
  check('hosted external backup attestation records verified backup and SHA-256',
    attested.status === 200 && attested.payload.verified === true && /^[a-f0-9]{64}$/.test(attested.payload.sha256),
    JSON.stringify(attested.payload));
  const writerLock = await post('/api/programming/lock-writer', {});
  check('hosted programming lock-writer re-locks unverified hardware writers',
    writerLock.status === 200 && writerLock.payload.unverified_hardware_writes_enabled === false);
  check('the build records evidence and liability acknowledgement',
    built.payload.manifest.liability_acknowledged === true
      && built.payload.manifest.recommendation.status === 'traceable-not-endorsed'
      && built.payload.manifest.source.is_base_map === true,
    JSON.stringify(built.payload.manifest).slice(0, 180));
  check('the build includes a named review diff',
    built.payload.diff.identical === false
      && built.payload.diff.tables.some((t) => t.title === editable.title),
    JSON.stringify(built.payload.diff).slice(0, 160));
}

/* The read also leaves a lightly re-tuned copy alongside, so the diff has
 * two images to compare without inventing a second ECU. */
const tunedPath = imagePath.replace(/-[0-9]{8}-[0-9]{6}\.bin$/, '-tuned-demo.bin');
const diffed = await post('/api/maps/diff', {
  path_a: imagePath, path_b: tunedPath, xdf: fitted.filename,
});
check('two images can be diffed through a definition',
  diffed.status === 200 && Array.isArray(diffed.payload.tables),
  JSON.stringify(diffed.payload).slice(0, 140));
check('the diff says whether the two images agree',
  typeof diffed.payload.identical === 'boolean');
check('diffed tables carry non-empty item ids matching Python diff',
  diffed.payload.tables.filter((t) => !t.error).every((t) => typeof t.id === 'string' && t.id.length > 0),
  JSON.stringify(diffed.payload.tables.slice(0, 2)).slice(0, 140));

/* Sessions: two canned ones plus whatever this session recorded. */
const sessions = await api('/api/sessions');
check('the canned sessions are there', sessions.payload.sessions.length >= 2);
check('sessions say they live in the tab, not on disk',
  sessions.payload.simulated === true
  && /browser tab/i.test(sessions.payload.note));
const canned = sessions.payload.sessions.find((s) => /idle-hunting/.test(s.name));
check('the pre-recorded sessions are labelled as such',
  !!canned && canned.simulated === true && /browser tab/.test(canned.path));

const name = encodeURIComponent(canned.name);
const events = await api(`/api/sessions/events?name=${name}`);
check('session events can be listed', events.payload.events.length > 10);
check('the session recorded its fault codes',
  events.payload.events.some((e) => e.kind === 'action'
    && (((e.detail || {}).dtcs) || []).length === 2));
const csv = await api(`/api/sessions/export?name=${name}&format=csv`);
check('a session exports as CSV', csv.payload.rows > 100
  && /^time/i.test(csv.payload.content.split('\n')[0]),
  csv.payload.content.split('\n')[0].slice(0, 60));
const replay = await api(`/api/sessions/replay?name=${name}`);
check('a session replays into frames', replay.payload.frames.length > 100,
  String(replay.payload.frames && replay.payload.frames.length));
check('replay frames carry recomputed findings',
  replay.payload.frames.some((f) => (f.findings || []).length > 0));
check('replay recomputes derived channels from the recorded bytes',
  replay.payload.frames.some((f) => (f.derived || []).length > 0)
  && /recomputed/.test(replay.payload.note));
const compared = await post('/api/sessions/compare', {
  a: sessions.payload.sessions.find((s) => /warmup/.test(s.name)).name,
  b: canned.name,
});
check('two sessions compare', compared.status === 200
  && compared.payload.channels.length > 3);
check('the comparison notices the hunting idle',
  compared.payload.channels.some(
    (c) => c.key === 'rpm' && Math.abs(c.delta_mean) > 100),
  JSON.stringify(compared.payload.channels.find((c) => c.key === 'rpm')));
check('the comparison notices the new fault codes',
  compared.payload.dtcs.only_b.length === 2);

/* The report. */
const report = await api('/api/report?temp_unit=F');
check('a report is built from the session', report.status === 200
  && report.payload.report.vehicle.model === 'Griso 1200 8V');
check('the report says it is simulated',
  /SIMULATED/.test(report.payload.text) && report.payload.report.demo === true);
check('the report honours the temperature unit',
  report.payload.temp_unit === 'F' && /°F/.test(report.payload.text));
check('the report carries the safety audit',
  report.payload.report.safety_audit.length > 0);

/* Guided tests. */
const procedures = await api('/api/procedures');
check('the real procedures are offered', procedures.payload.procedures.length === 6);
check('procedures carry their caveats and availability',
  procedures.payload.procedures.every((p) => typeof p.available === 'boolean'));
check('the procedure note admits the compression',
  /compress/i.test(procedures.payload.note), procedures.payload.note);
const run = await post('/api/procedures/start', { key: 'idle_health' });
check('a procedure starts', run.payload.run.status === 'running');
let state = run.payload.run;
for (let i = 0; i < 6 && state.status === 'running'; i += 1) {
  state = (await post('/api/procedures/advance', {})).payload.run;
}
check('the procedure runs to a verdict', state.status === 'done' && !!state.verdict,
  state.status);
check('the observation step sampled the engine',
  state.results.some((r) => r.kind === 'observe' && r.stats.rpm.count > 3));
check('the verdict is labelled an interpretation',
  ['ok', 'warn', 'bad', 'info'].includes(state.verdict.level));

/* Tools. */
const gearing = await api('/api/tools/gearing?preset='
  + encodeURIComponent('Moto Guzzi — California III early'));
check('gearing answers with a speed table',
  gearing.payload.gears.gear1.length === gearing.payload.rpm.length);
check('gearing matches the Python arithmetic',
  gearing.payload.circumference_m === 1.979
  && gearing.payload.gears.gear1[0] === 14.4,
  JSON.stringify(gearing.payload.gears.gear1.slice(0, 2)));

const z2 = await post('/api/tools/z2dif', {
  text: 'Time,AFR,RPM,TPS\n0,14.7,1500,2\n1,13.2,3000,20\n',
});
check('a ZT-2 CSV converts to DIF', z2.payload.rows === 2
  && z2.payload.dif.split('\r\n')[0] === 'Time (s)\tTime\tAFR\tRPM\tTPS (%)');
check('the DIF time axis is rebuilt at factor 4/65',
  z2.payload.dif.split('\r\n')[2].startsWith('0.062'));
const z2bad = await post('/api/tools/z2dif', { text: 'A,B\n1,2\n' });
check('a non-ZT-2 CSV is rejected', z2bad.status === 400
  && /AFR\/Lambda/.test(z2bad.payload.error));

const wav = await post('/api/tools/rpmsignal',
  { pattern: 'motoguzzi', rpm: 1500, seconds: 1 });
check('the bench signal renders a real WAV', wav.payload.duration_s === 1
  && wav.payload.bytes === 44 + 44100 * 2);
check('the bench signal keeps its safety warning', /never/i.test(wav.payload.safety));
check('the wheel geometry comes from the presets',
  wav.payload.teeth === 46 && wav.payload.missing === 2
  && wav.payload.wheel === 'camshaft');

const canlog = await post('/api/tools/canlog', {
  text: [
    '(1.000) can0 7E0#0210C0AAAAAAAA',
    '(1.010) can0 7E8#0650C0AAAAAAAA',
    '(1.100) can0 7E0#021A80AAAAAAAA',
    '(1.110) can0 7E8#10145A80313233',
    '(1.120) can0 7E0#3000000000000000',
    '(2.000) can0 7E0#023E00AAAAAAAA',
    '(3.000) can0 7E0#023E00AAAAAAAA',
    '(4.000) can0 7E0#023E00AAAAAAAA',
  ].join('\n'),
});
check('a candump capture is analysed', canlog.payload.frames === 8
  && canlog.payload.format === 'candump');
check('the diagnostic pair is found with evidence',
  canlog.payload.diagnostic_traffic_found === true
  && canlog.payload.pairs[0].request_id === '0x7E0'
  && canlog.payload.pairs[0].response_id === '0x7E8');
check('the standard pair is recognised as standard',
  /15765-4/.test(canlog.payload.pairs[0].matches || ''));
check('tester present cadence is measured',
  canlog.payload.pairs[0].tester_present_interval_s === 1);

/* Cadence monitoring in the hosted demo must reach the same verdict as
 * guzzionboard/can_monitor.py. The thresholds are duplicated in demo-lab.js, so
 * this is the check that keeps the two copies honest. */
function cadenceLines(id, hz, seconds, start) {
  const lines = [], step = 1 / hz;
  for (let i = 0; i < Math.floor(hz * seconds); i += 1) {
    lines.push(`(${(start + i * step).toFixed(6)}) can0 ${id}##${'00'.repeat(8)}`.replace('##', '#'));
  }
  return lines;
}
const monitored = await post('/api/tools/canlog', {
  text: [...cadenceLines('100', 100, 10, 0), ...cadenceLines('1A0', 20, 5, 0)].join('\n'),
  monitor_cadence: true,
});
check('the demo reports a node that goes quiet',
  monitored.payload.monitor.findings.length === 1
  && monitored.payload.monitor.findings[0].kind === 'disappearance'
  && monitored.payload.monitor.findings[0].id === '0x1A0');
check('the demo leaves an identifier that kept talking unjudged-as-faulty',
  monitored.payload.monitor.findings.every((f) => f.id !== '0x100'));

const steadyCadence = await post('/api/tools/canlog', {
  text: cadenceLines('100', 100, 10, 0).join('\n'),
  monitor_cadence: true,
});
check('steady traffic produces no finding in the demo',
  steadyCadence.payload.monitor.findings.length === 0
  && steadyCadence.payload.monitor.evaluated === 1);
check('the demo refuses a non-boolean cadence setting',
  (await post('/api/tools/canlog', {
    text: cadenceLines('100', 100, 2, 0).join('\n'), monitor_cadence: 'yes',
  })).status === 400);

const kline = await post('/api/tools/klinelog', {
  text: ['0.000 tx 80 10 F1 02 21 30 1D',
    '0.020 rx 80 F1 10 04 61 30 0B B8',
    '0.100 tx 80 10 F1 02 21 30 1D',
    '0.120 rx 80 F1 10 04 61 30 0C 1A'].join('\n'),
});
check('a K-Line capture is characterised', kline.payload.summary.answered === 1
  && kline.payload.summary.moved === 1);
check('no scaling is claimed without the reference log',
  kline.payload.matches.length === 0
  && kline.payload.draft.parameters.every((p) => p.confidence === 'unknown'));

/* Comms quality now spoils the simulated wire instead of being disabled. */
const commsOn = await post('/api/sim/comms', { drop_rate: 1.0 });
check('the comms sliders now spoil the simulated wire',
  commsOn.status === 200 && /simulated one/.test(commsOn.payload.comms.note));
const spoiled = await api('/api/live?keys=rpm,coolant_temp,battery');
check('dropping every frame produces timeouts, not values',
  spoiled.payload.samples.every((s) => !!s.error), 
  JSON.stringify(spoiled.payload.samples.map((s) => s.error)));
check('the degraded read is labelled', !!spoiled.payload.comms_note);
await post('/api/sim/comms', { drop_rate: 0 });
const healthy = await api('/api/live?keys=rpm');
check('clearing the sliders restores the reads',
  healthy.payload.samples.every((s) => !s.error));

/* Connector-dependent setup is represented by an explicit virtual fixture. */
const adapter = await api('/api/adapter');
check('the demo supplies a labelled virtual connector and adapter',
  adapter.payload.simulated === true
  && adapter.payload.ports.length === 1
  && adapter.payload.ports[0].device === 'demo://virtual-kline'
  && /SIMULATED CONNECTOR/.test(adapter.payload.text));
const tunedAdapter = await post('/api/adapter/latency', {
  port: 'demo://virtual-kline', value: 1,
});
check('the virtual adapter pre-flight can be completed',
  tunedAdapter.payload.ok === true && tunedAdapter.payload.latency_ms === 1);

const disconnected = await post('/api/disconnect', {});
check('disconnect returns to the garage', disconnected.payload.connected === false);

/* Research metadata must not become a simulator capability through the API. */
await post('/api/select', { ecu: 'miug3', transport: 'simulator' });
await post('/api/connect', { mode: 'simulator' });
const unsupportedIdentity = await api('/api/identify');
const unsupportedLive = await api('/api/live?keys=manifold_pressure_raw');
const unsupportedDtcs = await api('/api/dtcs');
const unsupportedDiscovery = await post('/api/discover', { start: 0x30, end: 0x31 });
check('research-only identification is refused even in the simulator',
  unsupportedIdentity.status === 400 && unsupportedIdentity.payload.code === 'protocol_error');
check('research-only live identifiers are refused even in the simulator',
  unsupportedLive.status === 400 && unsupportedLive.payload.code === 'protocol_error');
check('research-only fault requests are refused even in the simulator',
  unsupportedDtcs.status === 400 && unsupportedDtcs.payload.code === 'protocol_error');
check('research-only discovery is refused even in the simulator',
  unsupportedDiscovery.status === 400 && unsupportedDiscovery.payload.code === 'protocol_error');
await post('/api/disconnect', {});

/* Protocol updates: the hosted demo shows the shipped posture and refuses
 * everything that needs a real install - the same rules the app enforces. */
await post('/api/select', { ecu: '7sm', transport: 'simulator' });
const protocol = await api('/api/protocol-updates');
check('the demo shows the shipped catalog, with no pack applied',
  protocol.status === 200 && protocol.payload.status.applied === false
  && protocol.payload.simulated === true
  && protocol.payload.confirmations.length === 0);
check('the demo never claims a promoted family',
  Object.keys(protocol.payload.selection.field_confirmation).length === 0);
const refusedCheck = await post('/api/protocol-updates/check', {});
check('the demo refuses to fetch a pack it cannot verify',
  refusedCheck.status === 400 && refusedCheck.payload.simulated === true);
const refusedBuild = await post('/api/confirmations/build', {});
check('a simulator session cannot build a confirmation, even in the demo',
  refusedBuild.status === 400 && /simulator/.test(refusedBuild.payload.error));
const refusedApply = await post('/api/protocol-updates/apply', { expected_sha256: '0'.repeat(64) });
check('the demo refuses to apply a pack', refusedApply.status === 400);
const structural = await post('/api/confirmations/validate', { bundle: {
  schema: 'guzzionboard.protocol-confirmation/v1', id: 'conf-abcdef123456',
  ecus: 'x',
  ecu: { id: '7sm', family: 'IAW 7SM', catalog_fingerprint: 'a'.repeat(64) },
  session: { transport: 'kline', capture_sha256: 'b'.repeat(64) },
  claims: { handshake: { events: 3, frames: 2, digest: 'c'.repeat(64) } },
} });
check('the demo can validate a bundle structure, labelled as structural',
  structural.status === 200 && structural.payload.ok === true
  && structural.payload.simulated_validation === true);
const rejectedSimulated = await post('/api/confirmations/validate', { bundle: {
  schema: 'guzzionboard.protocol-confirmation/v1', id: 'conf-abcdef123456',
  ecu: { id: '7sm', catalog_fingerprint: 'a'.repeat(64) },
  session: { transport: 'simulator', capture_sha256: 'b'.repeat(64) },
  claims: { handshake: { events: 3, frames: 2, digest: 'c'.repeat(64) } },
} });
check('the demo applies the "a simulator confirms nothing" rule to bundles',
  rejectedSimulated.status === 400 && /simulated session/.test(rejectedSimulated.payload.error));

// Bellagio 940 uses a non-linear PF3C TPS on IAW 5AM: demo must warn on select
// and still refuse tps_reset after /api/connect while allowing self_adaptation_reset.
await post('/api/disconnect', {});
const bellSel = await post('/api/select', {
  make: 'Moto Guzzi', model: 'Bellagio 940', year: 2010, transport: 'simulator',
});
check('Bellagio 940 selects on 5AM with non-linear TPS warning',
  bellSel.status === 200
  && bellSel.payload.ecu.id === '5am'
  && (bellSel.payload.notices || []).some(n => n.level === 'warn' && /PF3C/.test(n.text)));
const bellConn = await post('/api/connect', {});
check('Bellagio 940 connects preserving vehicle_tps',
  bellConn.status === 200 && bellConn.payload.diagnostics?.vehicle_state?.vehicle_tps === 'PF3C');
await post('/api/identify', {});
const bellRoutines = await api('/api/routines');
const bellTps = (bellRoutines.payload.routines || []).find(r => r.key === 'tps_reset');
const bellAdapt = (bellRoutines.payload.routines || []).find(r => r.key === 'self_adaptation_reset');
check('Bellagio 940 refuses tps_reset with linear-tps check in demo',
  Boolean(bellTps)
  && bellTps.decision.allowed === false
  && bellTps.decision.checks.some(c => c.name === 'linear-tps' && c.passed === false));
check('Bellagio 940 leaves self_adaptation_reset unblocked by linear-tps in demo',
  Boolean(bellAdapt)
  && !bellAdapt.decision.checks.some(c => c.name === 'linear-tps' && c.passed === false));
await post('/api/disconnect', {});

console.log(failures ? `\n${failures} check(s) failed` : '\nall checks passed');
process.exit(failures ? 1 : 0);
