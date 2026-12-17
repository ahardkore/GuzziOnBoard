/* GuzziOnBoard workstation UI.
 *
 * Deliberately dependency-free and readable: this is a tool people will run on
 * a laptop in a garage, and every number it shows has to be traceable back to
 * the bytes the ECU sent.
 */
'use strict';

const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));

const state = {
  catalog: null,
  status: null,
  selection: null,
  connected: false,
  parameters: [],
  selectedChannels: new Set(),
  history: new Map(),       // key -> [values]
  polling: false,
  pollTimer: null,
  lastPollAt: 0,
  scan: null,
  baseline: null,
  report: null,
  lastSamples: [],
  lastAnalysis: null,
  derivedCatalog: null,
  sim: null,
  procedures: [],
  run: null,
  actions: new Map(),
  promptedProcedureStep: '',
  liveLog: [],
  plotEpoch: 0, plotRun: 0, plotChannels: new Set(),
  replay: null,
  replayTimer: null,
};

const HISTORY_LEN = 90;
const isHostedDemo = () => Boolean(window.GUZZI_DEMO);

/* ------------------------------------------------------------------ utils */

function toast(message, level = 'info') {
  const el = $('#toast');
  el.textContent = message;
  el.className = `toast show ${level}`;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove('show'), 4200);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  let payload = {};
  try { payload = await response.json(); } catch (_) { /* empty body */ }
  if (!response.ok) {
    const error = new Error(payload.error || `HTTP ${response.status}`);
    error.payload = payload;
    error.status = response.status;
    throw error;
  }
  return payload;
}

const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => (
  { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
));

const CAPABILITY_LABELS = {
  actuators: 'Actuators',
  discover: 'Bus discovery',
  dtc_clear: 'Clear DTCs',
  dtc_read: 'Read DTCs',
  eeprom_read: 'Read EEPROM',
  identify: 'Identify ECU',
  live: 'Live data',
  memory_read: 'Read memory',
  memory_write: 'Write memory',
  self_adaptation_reset: 'Reset adaptations',
  tps_reset: 'TPS reset',
};

function capLabel(key) {
  const k = String(key || '');
  if (CAPABILITY_LABELS[k]) return CAPABILITY_LABELS[k];
  return k.replace(/_/g, ' ').replace(/^[a-z]/, (ch) => ch.toUpperCase());
}

const VEHICLE_INDEPENDENT_VIEWS = new Set(['help', 'equipment', 'tools', 'report']);

const Prefs = {
  get(key, fallback = null) {
    try {
      const v = localStorage.getItem(`guzzionboard.${key}`);
      return v === null || v === '' ? fallback : v;
    } catch (_) { return fallback; }
  },
  set(key, value) {
    try { localStorage.setItem(`guzzionboard.${key}`, value ?? ''); } catch (_) { /* private mode */ }
  },
};

// A local presentation preference shared by the native desktop and browser.
const densitySelect = $('#layoutDensity');
densitySelect.value = Prefs.get('layoutDensity', 'comfortable') === 'compact' ? 'compact' : 'comfortable';
document.body.dataset.density = densitySelect.value;
densitySelect.onchange = () => {
  document.body.dataset.density = densitySelect.value;
  Prefs.set('layoutDensity', densitySelect.value);
};

/* ------------------------------------------------------- temperature units
 *
 * The ECUs always answer in Celsius — that is what the wire says and that is
 * what the raw bytes column keeps showing. Everything a human reads can be
 * flipped to Fahrenheit, because plenty of these bikes are ridden where the
 * thermometer in the garage is marked in °F.
 */

const CELSIUS_RE = /^\s*(°|deg\.?\s*)?C(elsius)?\s*$/i;
const isCelsiusUnit = (unit) => CELSIUS_RE.test(String(unit ?? ''));

const Temp = {
  unit() { return Prefs.get('tempUnit', 'C') === 'F' ? 'F' : 'C'; },
  setUnit(u) { Prefs.set('tempUnit', u === 'F' ? 'F' : 'C'); },

  /* The label to print next to a converted value. */
  label(unit) {
    return isCelsiusUnit(unit) && Temp.unit() === 'F' ? '°F' : unit;
  },

  /* Convert a Celsius value if (and only if) the channel is a temperature
   * and the user asked for Fahrenheit. Non-numeric values pass through. */
  value(v, unit) {
    if (!isCelsiusUnit(unit) || Temp.unit() === 'C') return v;
    const n = Number(v);
    if (!Number.isFinite(n)) return v;
    const f = n * 9 / 5 + 32;
    return Number.isInteger(n) ? Math.round(f) : +f.toFixed(1);
  },

  /* A difference in Celsius is 1.8x as large in Fahrenheit, with no offset. */
  delta(v, unit) {
    if (!isCelsiusUnit(unit) || Temp.unit() === 'C') return v;
    const n = Number(v);
    if (!Number.isFinite(n)) return v;
    return +(n * 9 / 5).toFixed(2);
  },

  /* Units built on Celsius, such as "°C/min". */
  labelFor(unit) {
    const u = String(unit ?? '');
    return Temp.unit() === 'F' && u.includes('\u00b0C') ? u.replace('\u00b0C', '\u00b0F') : u;
  },

  /* A derived value. `delta` marks a difference or a rate: Fahrenheit
   * scales it by 9/5 but must not shift it by 32. */
  valueFor(v, unit, delta) {
    const u = String(unit ?? '');
    if (Temp.unit() === 'C' || !u.includes('\u00b0C')) return v;
    const n = Number(v);
    if (!Number.isFinite(n)) return v;
    const rate = delta || u !== '\u00b0C';
    return +(rate ? n * 9 / 5 : n * 9 / 5 + 32).toFixed(1);
  },

  /* "92.4 °F" — value and unit together, both escaped. */
  text(v, unit) {
    const u = Temp.label(unit);
    return `${esc(Temp.value(v, unit))}${u ? ` ${esc(u)}` : ''}`;
  },
};

const confidenceClass = (c) => ({
  'verified-bench': 'ok', 'verified-capture': 'ok',
  documented: 'mid', inferred: 'low', unknown: 'low',
}[c] || 'low');

/* ----------------------------------------------------------- navigation */

const VIEW_META = {
  garage: ['Garage', 'Choose the motorcycle and the way you are talking to it.'],
  equipment: ['Equipment guide', 'Find the interface, connector and workshop equipment for your bike.'],
  overview: ['Overview', 'Who this ECU says it is, and what it can do.'],
  live: ['Live data', 'Decoded channels, with the raw bytes behind them.'],
  faults: ['Fault codes', 'Stored and current diagnostic trouble codes.'],
  service: ['Service actions', 'Everything here changes something on the bike.'],
  procedures: ['Guided tests', 'Known state, one bounded action, the right channels, a verdict.'],
  discovery: ['Discovery', 'Read-only sweep for unmapped local identifiers.'],
  simulator: ['Simulated bike', 'Drive the simulated engine and seed faults to practise on.'],
  sessions: ['Sessions', 'Recorded frames, samples and safety decisions.'],
  firmware: ['ECU memory', 'Back up, inspect and safely review calibration maps.'],
  tools: ['Tools', 'Offline utilities and capture analysis.'],
  report: ['Report', 'A shareable snapshot of this session.'],
  help: ['Help & guides', 'Complete how-to guides, tool manual, ECU catalog, wire protocols, and checksum reference.'],
};

const VIEW_KICKER = {
  garage: '01 · VEHICLE & LINK',
  overview: '01 · VEHICLE & LINK',
  equipment: '01 · VEHICLE & LINK',
  live: '02 · DASH & LOGS',
  sessions: '02 · DASH & LOGS',
  simulator: '02 · DASH & LOGS',
  firmware: '03 · CALIBRATION & ROM',
  faults: '04 · DIAGNOSTICS & I/O',
  procedures: '04 · DIAGNOSTICS & I/O',
  service: '04 · DIAGNOSTICS & I/O',
  tools: '05 · BENCH & REPORTS',
  discovery: '05 · BENCH & REPORTS',
  report: '05 · BENCH & REPORTS',
  help: '06 · HELP & REFERENCE',
};

function show(view) {
  $$('.view').forEach((v) => v.classList.toggle('hidden', v.id !== view));
  $$('.nav').forEach((b) => b.classList.toggle('active', b.dataset.view === view));
  $$('#perspectiveBar .persp-tab').forEach((tab) => {
    const views = (tab.dataset.perspViews || '').split(',');
    tab.classList.toggle('active', views.includes(view));
  });
  const [title, sub] = VIEW_META[view] || ['', ''];
  $('#pageTitle').textContent = title;
  $('#pageSub').textContent = sub;
  if ($('#workspaceKicker')) $('#workspaceKicker').textContent = VIEW_KICKER[view] || 'GUZZIONBOARD';
  const mainEl = $('#workbenchMain');
  document.body.dataset.view = view;
  syncNoticesVisibility(view);
  if (mainEl) mainEl.scrollTop = 0;
  if (view === 'live') {
    if (!state.lastSamples?.length) renderLiveEmpty();
    renderLivePlot();
  }
  if (view === 'sessions') loadSessions();
  if (view === 'service') loadServiceActions();
  if (view === 'overview') renderOverview();
  if (view === 'simulator') loadSim();
  if (view === 'procedures') loadProcedures();
  if (view === 'tools') loadTools();
  if (view === 'help' && typeof window.renderHelpCenter === 'function') window.renderHelpCenter();
}

$$('.nav').forEach((b) => (b.onclick = () => show(b.dataset.view)));
$('#garageEquipmentLink').addEventListener('click', (event) => {
  event.preventDefault();
  show('equipment');
});

/* ------------------------------------------- connection-aware empty states
 *
 * Several views are inert until a session is open. Instead of leaving five
 * empty panels and a wall of explanation, each one gets a single quiet strip
 * that says what is missing and offers the one click that fixes it. The strip
 * disappears the moment a session opens, so it never nags during real work.
 */
const CONNECTION_GATE_HINTS = {
  overview: 'Identification and the capability list come from a live ECU session.',
  live: 'Live telemetry, gauges and the strip chart need an open ECU session.',
  faults: 'Reading and clearing fault memory needs an open ECU session.',
  service: 'Actuator tests and adaptations need an open session in service mode.',
  procedures: 'Guided tests run against an open ECU session.',
};

function initConnectionGates() {
  Object.entries(CONNECTION_GATE_HINTS).forEach(([view, hint]) => {
    const section = document.getElementById(view);
    if (!section || section.querySelector('.connect-gate')) return;
    const gate = document.createElement('div');
    gate.className = 'connect-gate no-print hidden';
    gate.innerHTML = `
      <span class="connect-gate-icon" aria-hidden="true"><svg class="ui-ico" viewBox="0 0 16 16"><path d="M8 2v5.5M5 4.2a5 5 0 1 0 6 0"/></svg></span>
      <span class="connect-gate-text"><strong>No ECU session open.</strong> ${esc(hint)}</span>
      <button type="button" class="btn small primary" data-gate-garage>Open Garage</button>`;
    gate.querySelector('[data-gate-garage]').addEventListener('click', () => show('garage'));
    section.insertBefore(gate, section.firstChild);
  });
}

function updateConnectionGates() {
  $$('.connect-gate').forEach((gate) => gate.classList.toggle('hidden', state.connected));
}

initConnectionGates();

/* --------------------------------------------------------- back to top
 * Long bench views (Tools, ECU memory, Help) scroll well past one screen.
 * A small floating control appears only after real scrolling and returns to
 * the top of whichever container is doing the scrolling — the workbench on
 * desktop, the page itself on narrow layouts.
 */
(function initBackToTop() {
  const btn = $('#backToTopBtn');
  const mainEl = $('#workbenchMain');
  if (!btn || !mainEl) return;
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
  const scrolled = () => Math.max(mainEl.scrollTop, window.scrollY || 0);
  const sync = () => btn.classList.toggle('hidden', scrolled() < 480);
  mainEl.addEventListener('scroll', sync, { passive: true });
  window.addEventListener('scroll', sync, { passive: true });
  btn.addEventListener('click', () => {
    const behavior = reduced ? 'auto' : 'smooth';
    mainEl.scrollTo({ top: 0, behavior });
    window.scrollTo({ top: 0, behavior });
  });
  sync();
})();
if (window.location.hash === '#equipment') show('equipment');
window.addEventListener('hashchange', () => {
  if (window.location.hash === '#equipment') show('equipment');
});
// A desktop webview may not handle target=_blank; hand affiliate links to the
// system browser. Normal browsers retain native link behavior and rel policy.
$$('#equipment a.equipment-link').forEach((link) => link.addEventListener('click', (event) => {
  if (!window.gobDesktop?.available || window.gobDesktop.backend !== 'window' ||
      event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  window.gobDesktop.openExternal(link.href).then((result) => {
    if (!result.ok) toast(result.note || 'Could not open the system browser.', 'bad');
  }).catch(() => toast('Could not open the system browser.', 'bad'));
}));

/* ------------------------------------------------------- guided tests */

async function loadProcedures() {
  let data;
  try { data = await api('/api/procedures'); }
  catch (err) { return toast(err.message, 'bad'); }
  state.procedures = data.procedures;

  $('#procedureList').innerHTML = data.procedures.map((p) => `
    <div class="action ${p.available ? '' : 'blocked'}">
      <div class="action-main">
        <strong>${esc(p.name)}</strong>
        <span class="tagline">${esc({ off: 'engine stopped', running: 'engine running', any: 'both states' }[p.engine])}</span>
        <p class="small muted">${esc(p.purpose)}</p>
        ${p.caveat ? `<p class="small warn-text">⚠ ${esc(p.caveat)}</p>` : ''}
        ${p.available ? `<p class="small muted">${p.steps.length} steps</p>`
          : `<p class="small muted">Not offered on this ECU: ${esc(p.missing.join(', '))}</p>`}
      </div>
      <button class="btn small" data-procedure="${esc(p.key)}" ${p.available ? '' : 'disabled'}>Start</button>
    </div>`).join('');

  $$('#procedureList button[data-procedure]').forEach((b) => (b.onclick = async () => {
    const procedure = state.procedures.find((item) => item.key === b.dataset.procedure);
    if (procedure?.engine === 'off' || procedure?.engine === 'running') {
      const ready = await prepareEngineState(
        procedure.engine,
        `Prepare to begin “${procedure.name}”.`,
      );
      if (!ready) return;
    }
    try {
      const out = await api('/api/procedures/start', { method: 'POST', body: { key: b.dataset.procedure } });
      renderProcedureRun(out.run);
    } catch (err) { toast(err.message, 'bad'); }
  }));

  if (data.run) renderProcedureRun(data.run);
}

function procedureInstructionBody(step) {
  const title = `${step.title || ''} ${step.text || ''}`.toLowerCase();
  let steps = [step.text || step.title];
  let callout = 'Complete this physical step before continuing.';
  if (title.includes('stop the engine') || title.includes('engine stopped')) {
    steps = [
      'Stop the engine with the kill switch.',
      'Wait for the engine and rear wheel to stop completely.',
      'Leave the ignition key ON so the diagnostic session stays connected.',
    ];
  } else if (title.includes('start the engine') || title.includes('warm the engine')) {
    steps = [
      'Make sure the area is well ventilated and the motorcycle is stable in neutral.',
      'Put the kill switch in RUN and start the engine.',
      title.includes('warm') ? 'Let the engine reach normal operating temperature.' : 'Let the engine settle at idle.',
    ];
    callout = 'Keep the cable away from the exhaust and moving parts.';
  } else if (title.includes('3000 rpm') || title.includes('revs')) {
    steps = [
      'Keep the motorcycle stable in neutral with ventilation running.',
      'Raise engine speed smoothly to about 3000 rpm.',
      'Hold it steady, then continue so the workstation can sample.',
    ];
  } else if (title.includes('wait')) {
    steps = [step.text || 'Wait for the stated time.', 'Leave the ignition key ON.', 'Do not disturb the test setup.'];
  }
  return guideBody(step.title, steps, callout);
}

function renderProcedureRun(run) {
  state.run = run;
  const box = $('#procedureRun');
  if (!run) {
    state.promptedProcedureStep = '';
    box.innerHTML = '<p class="muted">Pick a test to begin.</p>';
    return;
  }

  const done = run.status !== 'running';
  const step = run.step;
  const log = run.results.map((r) => `
    <div class="log-line"><span class="log-k">${esc(r.kind)}</span>
      <b>${esc(r.title || r.step)}</b> — ${esc(r.detail)}</div>`).join('');

  let controls = '';
  if (step && !done) {
    const label = { instruct: 'Done — continue', observe: 'Start sampling',
      actuate: 'Command it', input: 'Record', verdict: 'Show the result' }[step.kind];
    const input = step.kind === 'input'
      ? (step.input_kind === 'yesno'
        ? `<div class="toolbar"><button class="btn primary" data-answer="1">Yes</button>
             <button class="btn" data-answer="0">No</button></div>`
        : `<label class="field"><span>${esc(step.input_label)} (${esc(step.input_unit)})</span>
             <input type="number" step="0.1" id="procInput"></label>
           <button class="btn primary" id="procNext">${esc(label)}</button>`)
      : `<button class="btn primary" id="procNext">${esc(label)}</button>`;
    controls = `
      <div class="gate-card">
        <h4>Step ${run.step_index + 1} of ${run.step_count} · ${esc(step.title)}</h4>
        ${step.text ? `<p class="small">${esc(step.text)}</p>` : ''}
        ${step.channels.length ? `<p class="small muted">Will sample ${esc(step.channels.join(', '))} for ${step.seconds} s.</p>` : ''}
        ${step.actuator ? `<p class="small warn-text">⚠ Commands <code>${esc(step.actuator)}</code> for ${step.pulse_s} s.</p>` : ''}
        ${input}
      </div>`;
  }

  const verdict = run.verdict ? `
    <div class="finding ${esc(run.verdict.level)}">
      <div class="finding-head"><b>${esc(run.verdict.title)}</b>
        <span class="finding-level ${esc(run.verdict.level)}">${esc(run.verdict.level)}</span></div>
      <p class="small">${esc(run.verdict.detail)}</p>
      ${run.verdict.suspects.length ? `<p class="small muted">Usual suspects: ${esc(run.verdict.suspects.join(' · '))}</p>` : ''}
    </div>` : '';

  box.innerHTML = `
    <h4>${esc(run.name)} <span class="pill ghost">${esc(run.status)}</span></h4>
    ${run.caveat ? `<p class="small warn-text">⚠ ${esc(run.caveat)}</p>` : ''}
    ${controls}${verdict}
    <div class="log-view">${log || '<span class="muted">No steps run yet.</span>'}</div>
    <div class="toolbar">
      ${done ? '<button class="btn" id="procRestart">Back to the list</button>'
             : '<button class="btn danger" id="procAbort">Abort and release outputs</button>'}
    </div>
    <p class="muted small">${esc(run.note)}</p>`;

  const advance = async (value) => {
    const button = $('#procNext') || document.activeElement;
    if (button && button.tagName === 'BUTTON') { button.disabled = true; button.textContent = 'Working…'; }
    try {
      const out = await api('/api/procedures/advance', { method: 'POST', body: { value } });
      renderProcedureRun(out.run);
      if (out.run.status === 'blocked') toast('The safety gate refused this step.', 'bad');
    } catch (err) { toast(err.message, 'bad'); renderProcedureRun(run); }
  };

  if ($('#procNext')) {
    $('#procNext').onclick = () => advance(
      step.kind === 'input' ? Number($('#procInput').value) : undefined);
  }
  $$('#procedureRun button[data-answer]').forEach((b) => (b.onclick = () => advance(b.dataset.answer === '1')));
  if ($('#procAbort')) {
    $('#procAbort').onclick = async () => {
      const out = await api('/api/procedures/abort', { method: 'POST', body: {} });
      renderProcedureRun(out.run);
    };
  }
  if ($('#procRestart')) $('#procRestart').onclick = () => renderProcedureRun(null);

  if (!done && step?.kind === 'instruct') {
    const signature = `${run.procedure}:${run.step_index}`;
    if (state.promptedProcedureStep !== signature) {
      state.promptedProcedureStep = signature;
      setTimeout(async () => {
        const ready = await confirmDialog(
          `Step ${run.step_index + 1}: ${step.title}`,
          procedureInstructionBody(step),
          'Done — continue',
          { tone: 'primary' },
        );
        if (ready && state.run?.procedure === run.procedure
            && state.run?.step_index === run.step_index) advance();
      }, 0);
    }
  }
}

/* ----------------------------------------------------- simulated bike
 *
 * Controls for the built-in simulator. None of this can reach a real
 * motorcycle: the endpoints behind it refuse unless the transport in use is
 * the simulator or the virtual CAN bus.
 */

async function loadSim() {
  let data;
  try { data = await api('/api/sim'); }
  catch (err) { return toast(err.message, 'bad'); }
  state.sim = data;

  $('#simPanels').classList.toggle('hidden', !data.available);
  $('#simUnavailable').classList.toggle('hidden', !!data.available);
  if (!data.available) {
    $('#simUnavailableText').textContent = data.reason;
    renderSimFaults(data.faults, false);
    return;
  }
  renderSimEngine(data);
  renderSimFaults(data.faults, true);
  renderSimComms(data.comms);
}

function renderSimEngine(data) {
  const e = data.engine;
  const btn = $('#simRunBtn');
  btn.textContent = e.running ? 'Stop engine' : 'Start engine';
  btn.classList.toggle('primary', !e.running);
  $('#simStatePill').textContent = e.running
    ? `running · ${e.rpm} rpm` : 'engine stopped';
  $('#simThrottle').value = e.throttle_pct;
  $('#simThrottleLabel').textContent = `${Math.round(e.throttle_pct)}%`;
  $('#simAmbient').value = Math.round(e.ambient_c);
  $('#simAmbientLabel').textContent = `${Temp.value(Math.round(e.ambient_c), '\u00b0C')} ${Temp.label('\u00b0C')}`;
  $('#simBattery').value = Math.round(e.battery_health * 100);
  $('#simBatteryLabel').textContent = e.battery_health >= 0.95 ? 'healthy'
    : e.battery_health >= 0.8 ? 'tired' : 'flat';
  $('#simInGear').checked = e.in_gear;
  $('#simAutoBlip').checked = e.auto_blip;
  $('#simReadout').innerHTML = `
    <div><span>Head temperature</span><b>${esc(Temp.value(e.coolant_c, '\u00b0C'))} ${esc(Temp.label('\u00b0C'))}</b></div>
    <div><span>Battery</span><b>${e.battery_v} V</b></div>
    <div><span>Road speed</span><b>${e.road_speed} km/h</b></div>
    <div><span>Lambda loop</span><b>${e.closed_loop ? 'closed' : 'open'}</b></div>
    <div><span>Running for</span><b>${Math.round(e.seconds_since_start)} s</b></div>`;
}

function renderSimFaults(faults, live) {
  $('#simFaultList').innerHTML = faults.map((f) => `
    <div class="action ${f.active ? 'armed' : ''}">
      <div class="action-main">
        <strong>${esc(f.name)}</strong>
        <p class="small muted">${esc(f.description)}</p>
        <p class="small muted">${f.dtc ? `Stores <code>${esc(f.dtc)}</code> once it matures. ` : ''}${esc(f.teaches || '')}</p>
      </div>
      <button class="btn small ${f.active ? 'danger' : ''}" data-fault="${esc(f.key)}"
        ${live ? '' : 'disabled'}>${f.active ? 'Clear fault' : 'Seed fault'}</button>
    </div>`).join('');

  $$('#simFaultList button[data-fault]').forEach((b) => (b.onclick = async () => {
    const key = b.dataset.fault;
    const active = !(state.sim.faults.find((f) => f.key === key) || {}).active;
    try {
      state.sim = await api('/api/sim/faults', { method: 'POST', body: { key, active } });
      renderSimFaults(state.sim.faults, true);
      toast(active ? 'Fault seeded — watch the live data before the code arrives.'
                   : 'Fault cleared on the bike. Any stored code stays until you erase it.',
        active ? 'warn' : 'ok');
    } catch (err) { toast(err.message, 'bad'); }
  }));
}

function renderSimComms(c) {
  $('#simDrop').value = Math.round(c.drop_rate * 100);
  $('#simDropLabel').textContent = `${Math.round(c.drop_rate * 100)}%`;
  $('#simCorrupt').value = Math.round(c.corrupt_rate * 100);
  $('#simCorruptLabel').textContent = `${Math.round(c.corrupt_rate * 100)}%`;
  $('#simPending').value = Math.round(c.pending_rate * 100);
  $('#simPendingLabel').textContent = `${Math.round(c.pending_rate * 100)}%`;
  $('#simLatency').value = Math.round(c.extra_latency * 1000);
  $('#simLatencyLabel').textContent = `${Math.round(c.extra_latency * 1000)} ms`;
}

async function simEngine(body) {
  try {
    state.sim = await api('/api/sim/engine', { method: 'POST', body });
    renderSimEngine(state.sim);
  } catch (err) { toast(err.message, 'bad'); }
}

async function simComms(body) {
  try {
    state.sim = await api('/api/sim/comms', { method: 'POST', body });
    renderSimComms(state.sim.comms);
  } catch (err) { toast(err.message, 'bad'); }
}

/* --------------------------------------------------------------- modal */

let modalResolve = null;
let modalPreviousFocus = null;

function closeModal(value = false) {
  $('#modal').classList.add('hidden');
  $('#modalActions').hidden = false;
  $('.modal-card', $('#modal')).classList.remove('busy');
  $('#modalConfirm').onclick = null;
  $('#modalCancel').onclick = null;
  const resolve = modalResolve;
  modalResolve = null;
  if (resolve) resolve(value);
  if (modalPreviousFocus && modalPreviousFocus.focus) modalPreviousFocus.focus();
  modalPreviousFocus = null;
}

function openModal(title, bodyHtml) {
  modalPreviousFocus = document.activeElement;
  $('#modalTitle').textContent = title;
  $('#modalBody').innerHTML = bodyHtml;
  $('#modal').classList.remove('hidden');
  $('.modal-card', $('#modal')).focus();
}

function confirmDialog(title, bodyHtml, confirmLabel = 'Confirm', options = {}) {
  return new Promise((resolve) => {
    openModal(title, bodyHtml);
    modalResolve = resolve;
    $('#modalActions').hidden = false;
    $('#modalConfirm').hidden = false;
    $('#modalCancel').hidden = options.cancel === false;
    $('#modalCancel').textContent = options.cancelLabel || 'Cancel';
    $('#modalConfirm').textContent = confirmLabel;
    $('#modalConfirm').className = `btn ${options.tone || 'danger'}`;
    $('#modalConfirm').onclick = () => closeModal(true);
    $('#modalCancel').onclick = () => closeModal(false);
    $('#modalConfirm').focus();
  });
}

function infoDialog(title, bodyHtml, label = 'Got it') {
  return confirmDialog(title, bodyHtml, label, { tone: 'primary', cancel: false });
}

function showBusyDialog(title, bodyHtml) {
  openModal(title, `${bodyHtml}<div class="guide-spinner" aria-hidden="true"></div>`);
  modalResolve = null;
  $('#modalActions').hidden = true;
  $('.modal-card', $('#modal')).classList.add('busy');
}

function choiceDialog(title, bodyHtml, choices) {
  return new Promise((resolve) => {
    openModal(title, `${bodyHtml}<div class="guide-choice">${choices.map((choice) =>
      `<button class="btn ${esc(choice.tone || '')}" data-modal-choice="${esc(choice.value)}">${esc(choice.label)}</button>`
    ).join('')}</div>`);
    modalResolve = resolve;
    $('#modalActions').hidden = false;
    $('#modalConfirm').hidden = true;
    $('#modalCancel').hidden = false;
    $('#modalCancel').textContent = 'Cancel';
    $$('[data-modal-choice]', $('#modal')).forEach((button) => {
      button.onclick = () => closeModal(button.dataset.modalChoice);
    });
    $('#modalCancel').onclick = () => closeModal(null);
    const first = $('[data-modal-choice]', $('#modal'));
    if (first) first.focus();
  });
}

document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && !$('#modal').classList.contains('hidden')
      && !$('#modalActions').hidden) closeModal(false);
});

function guideBody(intro, steps, callout = '', dangerous = false) {
  return `<p class="guide-intro">${esc(intro)}</p>
    <ol class="guide-steps">${steps.map((step) => `<li>${esc(step)}</li>`).join('')}</ol>
    ${callout ? `<div class="guide-callout ${dangerous ? 'danger' : ''}">${esc(callout)}</div>` : ''}`;
}

function isPhysicalSelection() {
  const transport = state.selection?.transport || currentTransport();
  return !['simulator', 'cansim'].includes(transport);
}

async function refreshSafetyObservations() {
  if (!state.connected) return;
  const useful = ['rpm', 'stop_state', 'battery'].filter((key) =>
    state.parameters.some((parameter) => parameter.key === key));
  if (!useful.length) return;
  try {
    await api(`/api/live?keys=${useful.join(',')}`);
    await refreshStatus();
  } catch (_) { /* The safety gate will keep unknown conditions blocked. */ }
}

async function prepareEngineState(required, purpose) {
  if (!isPhysicalSelection()) return true;
  let ready;
  if (required === 'running') {
    ready = await confirmDialog(
      'Start the motorcycle',
      guideBody(
        purpose,
        [
          'Move the motorcycle into a well-ventilated area and keep exhaust away from people.',
          'Select neutral, apply the brake, and make sure the motorcycle and rear wheel are secure.',
          'Put the kill switch in RUN, then start the engine.',
          'Let the engine settle at idle. Do not touch the throttle unless the procedure tells you to.',
        ],
        'Leave the ignition key ON and keep the diagnostic cable clear of hot or moving parts.',
      ),
      'Engine running — continue',
      { tone: 'primary' },
    );
  } else {
    ready = await confirmDialog(
      'Engine off, ignition on',
      guideBody(
        purpose,
        [
          'If the engine is running, stop it with the kill switch. Do not turn the key off yet.',
          'Select neutral and wait until the engine and rear wheel have completely stopped.',
          'Leave the ignition key ON so the ECU and diagnostic link stay powered.',
          'Keep hands, tools, fuel, and loose clothing away from anything the test can move or energise.',
        ],
        'The workstation will still enforce its measured safety checks. This confirmation does not bypass them.',
      ),
      'Engine off, key on — continue',
      { tone: 'primary' },
    );
  }
  if (ready) await refreshSafetyObservations();
  return ready;
}

/* -------------------------------------------------------------- catalog */

async function loadCatalog() {
  state.catalog = await api('/api/catalog');
  const { summary } = state.catalog;

  const make = $('#makeSelect');
  // The bike dropdown always encompasses the whole garage — in the hosted
  // demo too. Only the initial preselection and the simulator-only transport
  // are demo-specific; connect stays disabled for non-simulator profiles there.
  const availableMakes = state.catalog.makes;
  make.innerHTML = availableMakes
    .map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join('');
  const savedMake = Prefs.get('make');
  make.value = (savedMake && availableMakes.includes(savedMake))
    ? savedMake
    : (availableMakes.includes('Moto Guzzi') ? 'Moto Guzzi' : availableMakes[0]);
  make.onchange = () => { Prefs.set('make', make.value); fillYears(); resolveVehicle(); };
  fillYears();

  // last time's bike, if it still exists in the catalog. Selection runs
  // brand -> year -> model, so the year has to be restored first: only the
  // models catalogued for that year are offered afterwards.
  const savedModel = Prefs.get('model');
  const savedYear = Prefs.get('year');
  if (savedYear && [...$('#yearSelect').options].some((o) => o.value === savedYear)) {
    $('#yearSelect').value = savedYear;
    fillModels();
    if (savedModel && [...$('#modelSelect').options].some((o) => o.value === savedModel)) {
      $('#modelSelect').value = savedModel;
      await resolveVehicle();
    }
  }

  // The hosted tour opens ready to run on the fully featured demo bike. Local
  // preferences and the full garage remain untouched in the installed app.
  if (isHostedDemo()) {
    make.value = 'Moto Guzzi';
    fillYears();
    $('#yearSelect').value = '2012';
    fillModels();
    $('#modelSelect').value = 'Griso 1200 8V';
    await resolveVehicle();
    $('#modeSelect').value = 'simulator';
  }

  // everything else the operator should not have to retype
  [['device', '#deviceInput'], ['mode', '#modeSelect'], ['initMethod', '#initMethod'],
   ['image', '#imagePath'], ['mapsImage', '#mapsImagePath'],
   ['mapsDiff', '#mapsDiffPath'], ['canTx', '#canTxId'],
   ['canRx', '#canRxId']].forEach(([k, sel]) => {
    const saved = Prefs.get(k);
    if (saved && $(sel)) $(sel).value = saved;
  });
  if (isHostedDemo()) $('#modeSelect').value = 'simulator';

  $('#ecuOverride').innerHTML = '<option value="">— use the model lookup —</option>'
    + state.catalog.ecus.map((e) =>
      `<option value="${esc(e.id)}">${esc(e.display_name)} · ${esc(e.years)}</option>`).join('');

  $('#coverageLine').innerHTML =
    `<b>${summary.ecu_count}</b> ECU profiles / research entries · <b>${summary.vehicle_count}</b> model variants · `
    + `<b>${summary.model_count}</b> make/model names · model years `
    + `<b>${summary.year_range[0]}–${summary.year_range[1]}</b>`;

  $('#ecuTable tbody').innerHTML = state.catalog.ecus.map((e) => `
    <tr>
      <td><b>${esc(e.display_name)}</b><div class="muted small">${esc(e.notes.slice(0, 120))}…</div></td>
      <td>${esc(e.years)}</td>
      <td><span class="tag">${esc(e.transport)}</span></td>
      <td><span class="conf ${confidenceClass(e.confidence)}">${esc(e.confidence)}</span></td>
      <td>${e.capabilities.map((c) => {
        const live = e.effective_capabilities.includes(c);
        return `<span class="tag ${live ? '' : 'muted-tag'}" data-cap="${esc(c)}" title="${esc(c)} — ${live ? 'available on this ECU' : 'declared but gated by confidence'}">${esc(capLabel(c))}</span>`;
      }).join(' ')}</td>
    </tr>`).join('');
  document.dispatchEvent(new Event('gob-catalog-ready'));
}

function vehiclesOf(make) {
  // Every catalogued bike is selectable, hosted demo included; profiles
  // without a simulator simply cannot connect there (see updateConnectEnabled).
  return (state.catalog.vehicles || []).filter((vehicle) => vehicle.make === make);
}

function vehicleCoversYear(vehicle, year) {
  return vehicle.year_from <= year && (!vehicle.year_to || year <= vehicle.year_to);
}

// Garage selection is a brand -> year -> model cascade: the year list holds
// only years the chosen brand has catalogued models for (gap years with no
// model are skipped), and the model list then holds only the models
// catalogued for the chosen year.
function fillYears() {
  const make = $('#makeSelect').value || (state.catalog.makes || ['Moto Guzzi'])[0];
  const thisYear = new Date().getFullYear();
  const years = new Set();
  vehiclesOf(make).forEach((v) => {
    const end = Math.min(v.year_to || thisYear, thisYear + 1);
    for (let y = v.year_from; y <= end; y++) years.add(y);
  });
  const sorted = [...years].sort((a, b) => b - a);
  $('#yearSelect').innerHTML = '<option value="">— pick a year —</option>'
    + sorted.map((y) => `<option value="${y}">${y}</option>`).join('');
  $('#yearSelect').onchange = () => {
    Prefs.set('year', $('#yearSelect').value);
    fillModels(); resolveVehicle();
  };
  fillModels();
}

function fillModels() {
  const make = $('#makeSelect').value;
  const year = parseInt($('#yearSelect').value, 10);
  const select = $('#modelSelect');
  select.onchange = () => {
    Prefs.set('model', select.value);
    resolveVehicle();
  };
  if (!year) {
    select.innerHTML = '<option value="">— pick a year first —</option>';
    select.disabled = true;
    return;
  }
  const models = [...new Set(
    vehiclesOf(make).filter((v) => vehicleCoversYear(v, year)).map((v) => v.model),
  )].sort();
  select.innerHTML = '<option value="">— pick a model —</option>'
    + models.map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join('');
  select.disabled = false;
}

let resolveRequest = 0;
async function resolveVehicle() {
  const request = ++resolveRequest;
  const make = $('#makeSelect').value;
  const model = $('#modelSelect').value;
  const year = parseInt($('#yearSelect').value, 10);
  const box = $('#resolveResult');
  if (!model || !year) { box.innerHTML = ''; state.resolved = null; updateConnectEnabled(); return; }

  state.resolved = null; updateConnectEnabled();
  box.innerHTML = '<div class="muted small">Resolving selection…</div>';
  const data = await api(`/api/catalog/resolve?make=${encodeURIComponent(make)}&model=${encodeURIComponent(model)}&year=${year}`);
  if (request !== resolveRequest) return;
  if (!data.matches.length) {
    box.innerHTML = `<div class="resolve-card bad">No catalog entry for <b>${esc(make)} ${esc(model)} ${year}</b>.
      Pick another model for this year, or use the ECU override below if you know the family.</div>`;
    state.resolved = null; updateConnectEnabled(); return;
  }

  box.innerHTML = data.matches.map((m) => {
    const e = m.ecu_detail;
    return `<div class="resolve-card">
      <div class="resolve-head">
        <div><strong>${esc(e.display_name)}</strong>
          <span class="conf ${confidenceClass(e.confidence)}">${esc(e.confidence)}</span></div>
        <span class="tag">${esc(e.transport)}</span>
      </div>
      <div class="muted small">${esc(m.label)} · ${String(m.displacement) === '0' ? 'Electric' : `${esc(m.displacement || '?')} cc`} · TPS ${esc(m.tps || 'n/a')}</div>
      ${m.notes ? `<p class="note">${esc(m.notes)}</p>` : ''}
      ${e.session?.physical_evidence_note ? `<p class="note"><strong>Validation:</strong> ${esc(e.session.physical_evidence_note)}</p>` : ''}
      <div>${e.effective_capabilities.map((c) => `<span class="tag" data-cap="${esc(c)}" title="${esc(c)}">${esc(capLabel(c))}</span>`).join(' ')}</div>
    </div>`;
  }).join('')
    + (data.ambiguous ? `<div class="resolve-card warn">This model/year maps to more than one
      ECU family — a running change. Read the label on your ECU and use the override if needed.</div>` : '');

  state.resolved = data.matches[0];
  updateConnectEnabled();
  if (typeof updateToolsMyBikeBtn === 'function') updateToolsMyBikeBtn();
}

/* ------------------------------------------------------------ transports */

function renderTransports(transports) {
  const offered = isHostedDemo()
    ? transports.filter((transport) => transport.id === 'simulator')
    : transports;
  $('#transportList').innerHTML = offered.map((t) => `
    <label class="transport ${t.available ? '' : 'disabled'}">
      <input type="radio" name="transport" value="${esc(t.id)}" ${t.id === 'simulator' ? 'checked' : ''} ${t.available ? '' : 'disabled'}>
      <div>
        <strong>${esc(t.name)}</strong>
        <small>${esc(t.detail)}</small>
        ${(t.ports || []).length ? `<small class="ports">${t.ports.map((p) => esc(p.device)).join(', ')}</small>` : ''}
      </div>
    </label>`).join('');

  $$('input[name=transport]').forEach((r) => (r.onchange = onTransportChange));
  $('#canInterface').onchange = onTransportChange;
  const saved = Prefs.get('transport');
  if (saved) {
    const radio = document.querySelector(`input[name=transport][value="${CSS.escape(saved)}"]`);
    if (radio) radio.checked = true;
  }
  onTransportChange();
}

function currentTransport() {
  if (isHostedDemo()) return 'simulator';
  const checked = $('input[name=transport]:checked');
  return checked ? checked.value : 'simulator';
}

const isPhysicalTransport = (kind) => !['simulator', 'cansim'].includes(kind);

function onTransportChange() {
  const kind = currentTransport();
  const physical = isPhysicalTransport(kind);
  Prefs.set('transport', kind);
  $('#deviceField').hidden = !physical;
  $('#checklistBox').hidden = !physical;
  $('#klineFields').hidden = kind !== 'kline';
  $('#elmFields').hidden = kind !== 'elm_j1850';
  $('#canFields').hidden = !['can', 'cansim'].includes(kind);
  const intrepid = kind === 'can' && $('#canInterface').value === 'neovi';
  const slcan = kind === 'can' && $('#canInterface').value === 'slcan';
  $('#canInterfaceField').hidden = kind !== 'can';
  $('#canSerialField').hidden = !intrepid;
  $('#canIntrepidNote').hidden = !intrepid;
  $('#canSlcanNote').hidden = !slcan;
  $('#deviceInput').placeholder = intrepid ? 'HSCAN' : slcan ? '/dev/ttyACM0' : kind === 'can' ? 'can0' : '/dev/ttyUSB0';
  if (['can', 'cansim'].includes(kind) && !$('#canTxId').value) {
    const spec = (state.resolved && state.resolved.ecu_detail && state.resolved.ecu_detail.can) || {};
    if (spec.tx_id !== undefined && spec.rx_id !== undefined) {
      $('#canTxId').value = `0x${spec.tx_id.toString(16).toUpperCase()}`;
      $('#canRxId').value = `0x${spec.rx_id.toString(16).toUpperCase()}`;
    } else if (kind === 'cansim') {
      // A virtual pair for transport rehearsal only, never a motorcycle claim.
      $('#canTxId').value = '0x7E0';
      $('#canRxId').value = '0x7E8';
    } else {
      $('#canTxId').value = '';
      $('#canRxId').value = '';
    }
  }
  if (physical && $('#modeSelect').value === 'simulator') $('#modeSelect').value = 'read_only';
  if (!physical) $('#modeSelect').value = 'simulator';
  updateConnectEnabled();
}

const ECU_OFFLINE_DECODER = {
  bmw_r1200gs_k25_can_research: 'bmw_r1200gs_k25_can',
  cfmoto_450mt_can_research: 'cfmoto_450mt_can',
  energica_eva_can_research: 'energica_bms_can',
  indian_springfield_j1939_research: 'indian_springfield_can',
  ktm_1390_can_research: 'ktm_1390_can',
  ktm_690_can_research: 'ktm_690_can',
  triumph_can_research: 'triumph_can',
  yamaha_cp3_can_research: 'yamaha_cp3_can',
  yamaha_r9_can_research: 'yamaha_r9_2026',
  zero_can_research: 'zero_can',
  zero_sr_battery_can_research: 'zero_sr_battery_can',
};

function updateConnectEnabled() {
  const haveVehicle = Boolean(state.resolved) || Boolean($('#ecuOverride').value);
  const physical = isPhysicalTransport(currentTransport());
  const ok = haveVehicle && (!physical || $('#checklistAccept').checked);
  const ecuId = state.resolved?.ecu_detail?.id || '';
  const demoWithoutSimulator = isHostedDemo() && state.resolved?.ecu_detail?.session?.simulator_supported === false;
  const referenceOnly = !$('#ecuOverride').value && ecuId === 'bikestudio_reference_only';
  $('#connectBtn').disabled = !ok || state.connected || demoWithoutSimulator || referenceOnly;
  $('#selectOfflineBtn').disabled = !haveVehicle || state.connected;
  const hint = $('#connectHint');
  if (!hint) return;
  if (state.connected) {
    hint.textContent = isHostedDemo()
      ? 'Demo session active — use Reset demo in the sidebar to switch motorcycles.'
      : 'Session active — use Disconnect in the sidebar to switch motorcycles.';
    hint.hidden = false;
  } else if (demoWithoutSimulator) {
    const dec = ECU_OFFLINE_DECODER[ecuId];
    if (dec) {
      hint.innerHTML = 'No virtual simulator for this profile yet. Use <b>Select for offline maps</b>, or '
        + `<button type="button" class="link-btn" id="connectHintOpenDecoder" data-decoder="${esc(dec)}">open its CAN decoder in <span style="white-space:nowrap">Discovery</span></button>.`;
      $('#connectHintOpenDecoder')?.addEventListener('click', () => {
        show('discovery');
        const sel = $('#canlogDecoder');
        if (sel) {
          sel.value = dec;
          sel.dispatchEvent(new Event('change'));
          sel.closest('article, .panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
        const det = $('#canlogText')?.closest('details');
        if (det) det.open = true;
      });
    } else {
      hint.textContent = 'No virtual simulator for this profile yet. Use Select for offline maps to view its offline profile notes.';
    }
    hint.hidden = false;
  } else if (referenceOnly) {
    hint.textContent = 'Reference-only catalog entry — pick a specific ECU override if you know the exact family.';
    hint.hidden = false;
  } else if (haveVehicle && physical && !$('#checklistAccept').checked) {
    hint.textContent = 'Confirm the hardware checklist above before connecting.';
    hint.hidden = false;
  } else {
    hint.textContent = '';
    hint.hidden = true;
  }
}

/* ------------------------------------------------------------- connect */

async function preparePhysicalConnection(selection) {
  const ecu = selection.ecu || {};
  if (ecu.session?.physical_supported === false) {
    await infoDialog(
      'This ECU is not available on hardware',
      guideBody(
        `${ecu.display_name || ecu.family || 'This ECU'} is in the catalog, but its physical diagnostic protocol is not validated.`,
        [
          'No adapter port has been opened.',
          'No request has been sent to the motorcycle.',
          'Use the simulator to explore the workstation without touching hardware.',
        ],
        ecu.session.physical_blocked_reason || 'Protocol evidence is incomplete.',
        true,
      ),
      'Return to Garage',
    );
    return false;
  }

  if (ecu.id === '16m') {
    return confirmDialog(
      'Prepare the 16M key-on connection',
      guideBody(
        'This older ECU sends its wake-up code only when power is switched on. Timing matters.',
        [
          'Turn the ignition key OFF now. The engine must be stopped.',
          'Put the motorcycle in neutral and put the kill switch in RUN.',
          'Connect the diagnostic cable and make sure its power and ground are secure.',
          'Press “Begin listening”, then immediately turn the ignition key ON. Do not press the starter.',
        ],
        'The workstation listens for the six-byte key-on code for 8 seconds. If it times out, turn the key OFF and repeat.',
      ),
      'Begin listening',
      { tone: 'primary' },
    );
  }

  return confirmDialog(
    'Prepare the motorcycle',
    guideBody(
      'Establish a quiet key-on, engine-off diagnostic session.',
      [
        'Stop the engine and select neutral. Keep the motorcycle stable.',
        'Connect the diagnostic cable before switching the ignition on.',
        'Put the kill switch in RUN.',
        'Turn the ignition key ON and wait for the dashboard self-check to finish. Do not start the engine.',
      ],
      [ecu.session?.physical_evidence_note, 'Leave the key ON while the workstation connects. If the engine must run, a later prompt will tell you when to start it.'].filter(Boolean).join(' '),
    ),
    'Key on — connect',
    { tone: 'primary' },
  );
}

function connectionBusyMessage(selection) {
  if (selection.ecu?.id === '16m') {
    return guideBody(
      'The adapter is listening now.',
      ['Turn the ignition key ON immediately.', 'Do not start the engine.', 'Wait while the ECU key-on code is received.'],
      'Keep the cable connected and do not cycle the kill switch.',
    );
  }
  return guideBody(
    'Opening the diagnostic session.',
    ['Keep the ignition key ON.', 'Keep the engine stopped.', 'Do not unplug the adapter.'],
  );
}

function selectionRequest() {
  const ecuOverride = $('#ecuOverride').value;
  const body = ecuOverride
    ? { ecu: ecuOverride, transport: currentTransport(), device: $('#deviceInput').value,
        ...(!['generic_obd_can_11bit', 'generic_obd_iso9141_kline', 'honda_cb500f_dashble', 'honda_pgmfi_flash_research', 'honda_ctx700_minidash', 'harley_delphi_can_uds', 'kawasaki_kds_generic_research', 'suzuki_sds_generic_research'].includes(ecuOverride) && $('#modelSelect').value && $('#yearSelect').value ? {
          make: $('#makeSelect').value, model: $('#modelSelect').value,
          year: parseInt($('#yearSelect').value, 10),
        } : {}) }
    : {
        make: $('#makeSelect').value,
        model: $('#modelSelect').value,
        year: parseInt($('#yearSelect').value, 10),
        transport: currentTransport(),
        device: $('#deviceInput').value,
      };
  if (['can', 'cansim'].includes(currentTransport())) {
    body.can_tx_id = $('#canTxId').value.trim();
    body.can_rx_id = $('#canRxId').value.trim();
    if (currentTransport() === 'can' && $('#canInterface').value) {
      body.can_interface = $('#canInterface').value;
      if (body.can_interface === 'neovi') body.can_serial = $('#canSerial').value.trim();
    }
  }

  return body;
}

async function selectForOfflineMaps() {
  $('#selectOfflineBtn').disabled = true;
  try {
    const selection = await api('/api/select', { method: 'POST', body: selectionRequest() });
    state.selection = selection;
    renderNotices(selection.notices);
    await refreshStatus();
    invalidateLogAnalysis();
    maps.render = null;
    maps.changes.clear();
    maps.selection.clear(); maps.selectionAnchor = null;
    maps.undo = []; maps.redo = []; maps.preview = null;
    maps.logAnalysis = null; maps.activePackage = null; maps.lastDoc = null;
    $('#mapsOut').innerHTML = '';
    $('#mapBuildOut').innerHTML = '';
    invalidateResearchPreview();
    renderMapBuildState();
    show('firmware');
    await loadXdfs();
    toast('Vehicle selected for offline maps; no ECU session was opened.', 'ok');
  } catch (err) { toast(err.message, 'bad'); }
  finally { updateConnectEnabled(); }
}

async function connect() {
  const body = selectionRequest();
  $('#connectBtn').disabled = true;
  let busy = false;
  try {
    const selection = await api('/api/select', { method: 'POST', body });
    state.selection = selection;
    renderNotices(selection.notices);
    const physical = isPhysicalTransport(currentTransport());
    if (physical && !(await preparePhysicalConnection(selection))) return;
    if (physical) {
      await api('/api/checklist', { method: 'POST', body: { accepted: $('#checklistAccept').checked } });
    }
    const initMethod = currentTransport() === 'kline' ? $('#initMethod').value : '';
    if (['generic_obd_iso9141_kline', 'kawasaki_er6n_2006', 'triumph_daytona_675_2012', 'kawasaki_versys650_2012', 'kawasaki_kds_research', 'suzuki_gsxr600_2011', 'honda_cbr600rr_2005', 'honda_cb500f_dashble', 'honda_pgmfi_flash_research', 'honda_ctx700_minidash', 'honda_pgmfi_research', 'suzuki_gsxr1000_2004', 'suzuki_sv650ak7_2007', 'suzuki_sv650_2003', 'suzuki_sds_gsxr_research'].includes(selection.ecu?.id) && initMethod) {
      throw new Error('This model requires ECU profile default handshake; select it before connecting.');
    }
    Prefs.set('initMethod', initMethod);
    if (physical) {
      showBusyDialog(selection.ecu?.id === '16m' ? 'Listening for key-on' : 'Connecting',
        connectionBusyMessage(selection));
      busy = true;
    }
    await api('/api/connect', {
      method: 'POST',
      body: { mode: $('#modeSelect').value, init_method: initMethod || undefined },
    });
    if (busy) { closeModal(); busy = false; }
    await refreshStatus();
    await loadParameters();
    state.plotEpoch += 1;
    state.plotChannels = new Set([...state.selectedChannels].slice(0, 3));
    renderPlotChannels();
    renderLivePlot();
    if (selection.ecu?.effective_capabilities?.includes('identify')) {
      await api('/api/identify').then(renderIdentity).catch(() => {});
    }
    await refreshStatus();
    await loadProtocol();
    show('overview');
    if (physical) {
      await infoDialog(
        'Diagnostic link connected',
        guideBody(
          selection.ecu?.id === 'harley_j1850_harleydroid'
            ? 'The ELM adapter is configured. A successful identity or live response is needed to confirm communication; the workstation does not send keepalives for this profile.'
            : selection.ecu?.id === 'harley_delphi_can_uds'
              ? 'A tester-present response was received; this does not identify the ECU or prove Harley fitment. The fixed DID requests may require authentication and no keepalives are sent.'
            : selection.ecu?.id === 'kawasaki_kds_research'
              ? 'A Versys-style KDS initialization response was received. Raw requests and lengths may vary by ECU; this does not establish identity, fitment or programming support.'
            : selection.ecu?.id === 'honda_pgmfi_research'
              ? 'A Honda diagnostic initialization response was received. Table availability and candidate sensor interpretations vary by ECU; this does not establish ECU identity or programming support.'
            : selection.ecu?.id === 'suzuki_gsxr1000_2004'
              ? 'An addressed SDS initialization response was received. The snapshot is raw and its fields are unverified; this does not establish ECU identity or programming support.'
            : selection.ecu?.id === 'generic_obd_can_11bit' || selection.ecu?.id === 'generic_obd_iso9141_kline'
              ? 'The selected ECU answered a standard OBD support query. This does not identify the ECU or prove vehicle fitment; no keepalives are sent.'
              : 'The ECU is online and the workstation will keep the session alive.',
          [
            'Leave the ignition key ON.',
            'Keep the engine stopped until a test explicitly asks you to start it.',
            'Use Disconnect before turning the key OFF or unplugging the adapter.',
          ],
        ),
        'Continue',
      );
    } else {
      toast(isHostedDemo() ? 'Demo motorcycle is ready.' : 'Connected to the simulator.', 'ok');
    }
  } catch (err) {
    if (busy) closeModal();
    toast(err.message, 'bad');
  } finally {
    updateConnectEnabled();
  }
}

async function disconnect() {
  stopPolling();
  const physical = isPhysicalSelection();
  if (physical) {
    const running = state.status?.diagnostics?.vehicle_state?.engine_running;
    const ok = await confirmDialog(
      running ? 'Stop the engine before disconnecting' : 'End the diagnostic session',
      guideBody(
        'Close the ECU session in the right order.',
        running
          ? [
              'Use the kill switch to stop the engine. Keep the ignition key ON.',
              'Wait until the engine and rear wheel are completely stopped.',
              'Press “End session”. The workstation will release outputs and close communications.',
            ]
          : [
              'Keep the ignition key ON for this step.',
              'Press “End session”. The workstation will release outputs and close communications.',
            ],
        'Do not unplug the adapter or turn the key OFF until the workstation confirms the session is closed.',
      ),
      'End session',
      { tone: 'primary' },
    );
    if (!ok) return;
    showBusyDialog('Ending diagnostic session',
      guideBody('Closing communication safely.', ['Keep the key ON for a moment.', 'Wait for confirmation.']));
  }
  try {
    await api('/api/disconnect', { method: 'POST' });
  } catch (err) {
    if (physical) closeModal();
    toast(`Could not confirm disconnect: ${err.message}. Keep the key ON and try again.`, 'bad');
    return;
  }
  if (physical) closeModal();
  state.history.clear();
  state.lastSamples = [];
  await refreshStatus();
  renderLiveEmpty();
  await loadProtocol();
  if (physical) {
    await infoDialog(
      'Safe to power down',
      guideBody(
        'The diagnostic session is closed.',
        ['Turn the ignition key OFF.', 'Return the kill switch to its normal position.', 'Unplug the diagnostic cable if the work is finished.'],
      ),
      'Done',
    );
  } else {
    toast('Disconnected.');
  }
}

/* --------------------------------------------------------------- status */

function syncNoticesVisibility(view) {
  const box = $('#notices');
  if (!box) return;
  const active = view || document.body.dataset.view || 'garage';
  const list = state.lastNotices || [];
  const hasDanger = list.some((n) => n.level === 'danger');
  const hide = !list.length || (VEHICLE_INDEPENDENT_VIEWS.has(active) && !hasDanger);
  box.classList.toggle('hidden', hide);
}

function renderNotices(notices = []) {
  state.lastNotices = Array.isArray(notices) ? notices : [];
  const box = $('#notices');
  if (!box) return;
  box.innerHTML = state.lastNotices.map((n) =>
    `<div class="notice ${esc(n.level)}">${esc(n.text)}</div>`).join('');
  syncNoticesVisibility();
}

async function refreshStatus() {
  state.status = await api('/api/status');
  state.connected = state.status.connected;
  state.selection = state.status.selection;

  $('#appVersion').textContent = `v${state.status.version} · diagnostic workstation`;
  $('#modePill').textContent = state.status.mode;
  $('#modePill').className = `pill ${state.status.mode === 'simulator' ? '' : 'live'}`;

  const ecu = state.selection?.ecu;
  $('#ecuPill').textContent = ecu ? ecu.display_name : 'no ECU';

  $('#connDot').className = `conn-dot ${state.connected ? 'on' : ''}`;
  $('#connTitle').textContent = state.connected ? 'Connected' : 'Not connected';
  const simulated = ['simulator', 'cansim'].includes(state.selection?.transport);
  $('#connSub').textContent = state.connected
    ? (simulated
      ? `Simulated ${ecu?.family || 'ECU'} — everything works, nothing is real`
      : `${ecu?.family || ''} via ${state.selection.transport}`)
    : (ecu ? `Offline selection: ${ecu.family} · no session open` : 'Pick a motorcycle in the Garage');
  $('#disconnectBtn').disabled = !state.connected;

  const capabilities = new Set(state.selection?.ecu?.effective_capabilities || []);
  const buttonCapabilities = {
    identifyBtn: 'identify', pollBtn: 'live', readDtcBtn: 'dtc_read', scanBtn: 'discover',
  };
  Object.entries(buttonCapabilities).forEach(([id, capability]) => {
    $(`#${id}`).disabled = !state.connected || !capabilities.has(capability);
  });

  if (state.status.transports && !$('#transportList').children.length) {
    renderTransports(state.status.transports);
  }
  if (state.status.checklist && !$('#checklistItems').children.length) {
    $('#checklistItems').innerHTML = state.status.checklist
      .map((c) => `<li>${esc(c)}</li>`).join('');
  }
  if (state.selection?.notices) renderNotices(state.selection.notices);
  updateConnectEnabled();
  updateConnectionGates();
  renderOverview();
  if (typeof updateIdeChrome === 'function') updateIdeChrome();
}

/* ------------------------------------------------------------- overview */

async function identifyWithGuide() {
  if (!(await prepareEngineState('off', 'Read the ECU identity with the engine stopped.'))) return;
  try {
    const identity = await api('/api/identify');
    renderIdentity(identity);
    const message = identity.ecu_id ? 'ECU identified.'
      : (identity.fields?.['Vehicle VIN (unverified OBD response)'] || identity.fields?.['Calibration IDs (unverified OBD response)']) ? 'OBD vehicle information read; ECU not confirmed.'
      : 'Raw identity candidate read; ECU not confirmed.';
    toast(message, 'ok');
    await refreshStatus();
  } catch (err) { toast(err.message, 'bad'); }
}

function renderIdentity(identity) {
  if (!identity || !identity.fields) return;
  $('#identityBody').className = 'kv';
  $('#identityBody').innerHTML = Object.entries(identity.fields)
    .map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v || '—')}</b></div>`).join('')
    + `<div class="full"><span>Raw block</span><code>${esc(identity.raw)}</code></div>`;
}

function renderOverview() {
  const d = state.status?.diagnostics;
  if (!d) return;

  if (d.identity) renderIdentity(d.identity);

  const init = d.init || {};
  $('#linkBody').className = 'kv';
  $('#linkBody').innerHTML = `
    <div><span>Transport</span><b>${esc(d.transport?.name)}</b></div>
    <div><span>Physical</span><b>${d.transport?.physical ? 'yes — real bike' : 'no — simulated'}</b></div>
    <div><span>Init method</span><b>${esc(init.method || '—')}</b></div>
    <div><span>Protocol</span><b>${esc(init.protocol || '—')}</b></div>
    <div><span>Key bytes</span><b>${(init.key_bytes || []).map((b) => b.toString(16).toUpperCase().padStart(2, '0')).join(' ') || '—'}</b></div>
    ${(init.attempts || []).length ? `<div class="full"><span>Handshake attempts</span><code>${esc(init.attempts.join(' · '))}</code></div>` : ''}
    <div><span>Mode</span><b>${esc(d.mode)}</b></div>
    <div><span>Battery observed</span><b>${d.vehicle_state?.battery_v ?? '—'} V</b></div>
    <div><span>Engine</span><b>${d.vehicle_state?.engine_running === null ? 'unknown' : (d.vehicle_state?.engine_running ? 'running' : 'stopped')}</b></div>
    <div class="full"><span>Init detail</span><code>${esc(init.detail || '—')}</code></div>`;

  const ecu = d.ecu || {};
  const allCaps = ecu.capabilities || [];
  const effCaps = ecu.effective_capabilities || [];
  const activeCount = allCaps.filter((c) => effCaps.includes(c)).length;
  const icoOn = '<svg class="ui-ico cap-ico" viewBox="0 0 12 12" aria-hidden="true"><path d="m2 6.2 2.6 2.7L10 3.3"/></svg>';
  const icoOff = '<svg class="ui-ico cap-ico" viewBox="0 0 12 12" aria-hidden="true"><path d="m3 3 6 6M9 3 3 9"/></svg>';
  $('#capabilityGrid').innerHTML = allCaps.length
    ? `<div class="cap-summary muted small"><b>${activeCount} of ${allCaps.length}</b> declared capabilities active on this ECU &middot; confidence: <b>${esc(ecu.confidence)}</b></div>`
      + allCaps.map((c) => {
        const live = effCaps.includes(c);
        return `<div class="cap ${live ? '' : 'off'}" data-cap="${esc(c)}" title="${esc(c)} — ${live ? 'available on this ECU' : `gated: definition confidence is ${ecu.confidence}`}">
          <b aria-hidden="true">${live ? icoOn : icoOff}</b>
          <div><strong>${esc(capLabel(c))}</strong>
          <small class="cap-state ${live ? 'on' : 'off'}">${live ? 'Active' : `Gated &middot; ${esc(ecu.confidence)}`}</small></div>
        </div>`;
      }).join('')
    : '<p class="muted">Connect to see the capability set.</p>';
}

/* ----------------------------------------------------------- live data */

async function loadParameters() {
  const data = await api('/api/parameters');
  state.parameters = data.parameters;
  state.selectedChannels = new Set(
    data.parameters.filter((p) => p.default).map((p) => p.key)
  );
  if (!state.selectedChannels.size) {
    state.parameters.slice(0, 8).forEach((p) => state.selectedChannels.add(p.key));
  }
  await loadDerivedCatalog();
  renderChannelPicker();
  $$('[data-trace-table]').forEach((panel) => {
    const table = mapItem('table', panel.dataset.traceTable);
    const mapping = table ? mapTraceMapping(table) : null;
    for (const axisName of ['x', 'y']) {
      const select = $(`[data-trace-channel="${axisName}"]`, panel);
      if (select) select.innerHTML = traceChannelOptions(mapping?.[axisName]?.channel || '');
    }
  });
}

async function loadDerivedCatalog() {
  if (state.derivedCatalog) return;
  try {
    state.derivedCatalog = (await api('/api/derived')).channels;
  } catch (_) { state.derivedCatalog = []; }
}

function renderChannelPicker() {
  $('#channelList').innerHTML = state.parameters.map((p) => `
    <label class="check">
      <input type="checkbox" value="${esc(p.key)}" ${state.selectedChannels.has(p.key) ? 'checked' : ''}>
      ${esc(p.name)} <code>0x${p.local_id.toString(16).toUpperCase().padStart(2, '0')}</code>
      <span class="conf ${confidenceClass(p.confidence)}">${esc(p.confidence)}</span>
    </label>`).join('') || '<p class="muted small">No live channels are mapped for this ECU family yet. Use Discovery to characterise it.</p>';

  $$('#channelList input').forEach((cb) => (cb.onchange = () => {
    if (cb.checked) state.selectedChannels.add(cb.value);
    else state.selectedChannels.delete(cb.value);
    renderDerivedGaps();
    renderPlotChannels();
  }));
  renderDerivedGaps();
}

/* ------------------------------------------------- derived and findings
 *
 * The server computes both; this only draws them. Everything here is
 * visually separated from the metric grid above, because a value the
 * workstation worked out is not a value the ECU reported.
 */

function renderAnalysis(derived, findings) {
  state.lastAnalysis = { derived, findings };
  $('#derivedGrid').innerHTML = (derived || []).map((c) => {
    const unit = Temp.labelFor(c.unit);
    const value = Temp.valueFor(c.value, c.unit, c.delta);
    return `<article class="metric derived" title="${esc(c.note)}">
      <small>${esc(c.name)}</small>
      <strong>${esc(value)} <em>${esc(unit)}</em></strong>
      <label><span class="conf ${confidenceClass(c.confidence)}">${esc(c.confidence)}</span>
        ${esc(c.sources.join(' + '))}</label>
    </article>`;
  }).join('') || '<p class="muted">Nothing to derive from the channels being polled.</p>';

  const box = $('#findingList');
  if (!findings || !findings.length) {
    box.innerHTML = '<p class="muted">Every check that could run on the current '
      + 'channels is happy. That is not a clean bill of health — it is the '
      + 'absence of the specific problems these rules know about.</p>';
    return;
  }
  box.innerHTML = findings.map((f) => `
    <div class="finding ${esc(f.level)}">
      <div class="finding-head"><b>${esc(f.title)}</b>
        <span class="finding-level ${esc(f.level)}">${esc(f.level)}</span></div>
      <p class="small">${esc(f.detail)}</p>
      ${f.suspects.length ? `<p class="small muted">Usual suspects: ${esc(f.suspects.join(' · '))}</p>` : ''}
      <p class="small muted">Reacting to ${Object.entries(f.evidence)
        .map(([k, v]) => `<code>${esc(k)}</code> ${esc(v)}`).join(', ')}</p>
    </div>`).join('');
}

/* Which derived channels cannot be computed because their inputs are not
 * being polled — with one click to start polling them. */
function renderDerivedGaps() {
  const known = new Set(state.parameters.map((p) => p.key));
  const gaps = (state.derivedCatalog || []).map((c) => ({
    ...c,
    missing: c.sources.filter((k) => known.has(k) && !state.selectedChannels.has(k)),
    unmapped: c.sources.filter((k) => !known.has(k)),
  })).filter((c) => !c.unmapped.length && c.missing.length);

  const el = $('#derivedMissing');
  if (!el) return;
  if (!gaps.length) { el.innerHTML = ''; return; }
  const needed = Array.from(new Set(gaps.flatMap((c) => c.missing)));
  el.innerHTML = `<p class="muted small">Not computed yet: ${gaps
    .map((c) => `<b>${esc(c.name)}</b> (needs ${esc(c.missing.join(', '))})`).join('; ')}
    <button class="btn small" id="addDerivedChannels">Poll the ${needed.length} missing channel${needed.length > 1 ? 's' : ''}</button></p>`;
  $('#addDerivedChannels').onclick = () => {
    needed.forEach((k) => state.selectedChannels.add(k));
    renderChannelPicker();
    toast('Added the channels those derived values need.', 'ok');
  };
}

function sparkline(values, min, max) {
  if (values.length < 2) return '';
  const lo = min ?? Math.min(...values);
  const hi = max ?? Math.max(...values);
  const span = (hi - lo) || 1;
  const points = values.map((v, i) => {
    const x = (i / (values.length - 1)) * 100;
    const y = 30 - ((Math.min(hi, Math.max(lo, v)) - lo) / span) * 28;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
  return `<svg class="spark" viewBox="0 0 100 30" preserveAspectRatio="none">
    <polyline points="${points}"/></svg>`;
}

/* Read-only timeline: the existing live log is the source of truth. Each
 * channel gets a separate lane and explicitly labelled scale; no values are
 * interpolated over missing samples and logs from different connections are
 * never joined. Plot selection does not change what is polled. */
const PLOT_COLORS = ['#78dfc3', '#e9ac6b', '#90aaff', '#ee91a6'];
function renderPlotChannels() {
  const container = $('#plotChannels');
  if (!container) return;
  container.innerHTML = state.parameters.map((parameter) => {
    const chosen = state.plotChannels.has(parameter.key);
    const color = PLOT_COLORS[[...state.plotChannels].indexOf(parameter.key)] || 'var(--muted)';
    return `<label class="plot-channel"><input type="checkbox" value="${esc(parameter.key)}" ${chosen ? 'checked' : ''}>
      <span class="plot-channel-dot" style="--channel-color:${color}"></span><span>${esc(parameter.name)}<small>${state.selectedChannels.has(parameter.key) ? 'selected for polling' : 'not being polled'}</small></span></label>`;
  }).join('') || '<p class="muted small">Connect to choose channels.</p>';
  $$('#plotChannels input').forEach((checkbox) => {
    checkbox.onchange = () => {
      if (checkbox.checked && state.plotChannels.size >= 4) {
        checkbox.checked = false;
        toast('Choose at most four channels for the timeline.', 'warn');
        return;
      }
      if (checkbox.checked) state.plotChannels.add(checkbox.value);
      else state.plotChannels.delete(checkbox.value);
      renderPlotChannels();
      renderLivePlot();
    };
  });
}

function renderLivePlot() {
  const target = $('#livePlot');
  if (!target) return;
  const rows = state.liveLog.filter((row) => row.plotEpoch === state.plotEpoch
    && Number.isFinite(row.t)).slice(-300);
  const channels = [...state.plotChannels];
  if (!rows.length || !channels.length) {
    target.innerHTML = `<p class="plot-empty">${channels.length ? 'Start polling to see the timeline.' : 'Select up to four channels to compare their timelines.'}</p>`;
    return;
  }
  const times = rows.map((row) => row.t);
  const start = Math.min(...times), end = Math.max(...times);
  const duration = end - start;
  const reversed = times.some((time, index) => index > 0 && time < times[index - 1]);
  const width = 1000, left = 14, right = 986, laneHeight = 122;
  const lanes = channels.map((key, channelIndex) => {
    const meta = state.parameters.find((parameter) => parameter.key === key) || { name: key };
    const points = rows.map((row) => {
      const sample = row.values[key];
      if (!sample || sample.error || sample.text
          || !['number', 'string'].includes(typeof sample.value)
          || (typeof sample.value === 'string' && !sample.value.trim())
          || !Number.isFinite(Number(sample.value))) return null;
      const value = Number(Temp.value(Number(sample.value), sample.unit));
      if (!Number.isFinite(value)) return null;
      return { t: row.t, run: row.plotRun, value, originalUnit: sample.unit || '', unit: Temp.label(sample.unit || '') };
    });
    const valid = points.filter(Boolean);
    if (!valid.length) return `<div class="plot-lane"><div class="plot-lane-head"><b style="color:${PLOT_COLORS[channelIndex]}">${esc(meta.name)}</b><span>Waiting for numeric samples</span></div><div class="plot-lane-empty">No samples for this channel in the current connection.</div></div>`;
    const units = [...new Set(valid.map((point) => point.unit))];
    const originalUnits = new Set(valid.map((point) => point.originalUnit));
    if (units.length !== 1 || originalUnits.size !== 1) return `<div class="plot-lane"><div class="plot-lane-head"><b>${esc(meta.name)}</b><span>Inconsistent units</span></div><div class="plot-lane-empty">Units changed within the connection; no continuous plot is shown.</div></div>`;
    const values = valid.map((point) => point.value);
    const min = Math.min(...values), max = Math.max(...values), range = max - min;
    let last = null, lastRun = null;
    const paths = [];
    let path = '';
    points.forEach((point) => {
      if (!point) { if (path) paths.push(path); path = ''; last = null; lastRun = null; return; }
      const x = left + (duration ? (point.t - start) / duration : 0.5) * (right - left);
      const y = 12 + (range ? (max - point.value) / range : 0.5) * (laneHeight - 24);
      if (last !== null && (point.t <= last || point.run !== lastRun)) { if (path) paths.push(path); path = ''; }
      path += `${path ? ' L' : 'M'}${x.toFixed(2)} ${y.toFixed(2)}`;
      last = point.t; lastRun = point.run;
    });
    if (path) paths.push(path);
    const lastPoint = valid[valid.length - 1];
    return `<div class="plot-lane"><div class="plot-lane-head"><b style="color:${PLOT_COLORS[channelIndex]}">${esc(meta.name)}</b>
      <span>MIN ${esc(fmtValue(min))} · MAX ${esc(fmtValue(max))} · LAST ${esc(fmtValue(lastPoint.value))} ${esc(units[0])} · ${valid.length} samples</span></div>
      <svg class="plot-svg" viewBox="0 0 ${width} ${laneHeight}" role="img" aria-label="${esc(meta.name)} timeline; range ${esc(fmtValue(min))} to ${esc(fmtValue(max))} ${esc(units[0])}">
        <path class="plot-grid" d="M14 12 H986 M14 61 H986 M14 110 H986 M14 12 V110 M257 12 V110 M500 12 V110 M743 12 V110 M986 12 V110"/>
        ${paths.map((segment) => {
          if (!segment.includes(' L')) {
            const [x, y] = segment.slice(1).split(' ');
            return `<circle cx="${x}" cy="${y}" r="3" fill="${PLOT_COLORS[channelIndex]}"/>`;
          }
          return `<path class="plot-line" style="stroke:${PLOT_COLORS[channelIndex]}" d="${segment}"/>`;
        }).join('')}
      </svg></div>`;
  });
  target.innerHTML = lanes.join('') + `<div class="plot-time"><span>0.0 s</span><span>LAST ${esc(duration.toFixed(1))} s · ${rows.length} sweeps${reversed ? ' · clock moved backwards; lines interrupted' : ''}</span><span>${esc(duration.toFixed(1))} s</span></div>`;
}

function loadMapTraceMappings() {
  try {
    const value = JSON.parse(Prefs.get('mapTraceMappings', '{}'));
    maps.traceMappings = new Map(Object.entries(value && typeof value === 'object' ? value : {}));
  } catch (_) { maps.traceMappings = new Map(); }
}

function saveMapTraceMappings() {
  Prefs.set('mapTraceMappings', JSON.stringify(Object.fromEntries(maps.traceMappings)));
}

function mapTraceMappingKey(table) {
  const definition = maps.render?.xdf || {};
  return `${definition.sha256 || definition.path || definition.title}:${table.id}`;
}

function mapTraceMapping(table) {
  return maps.traceMappings.get(mapTraceMappingKey(table)) || null;
}

function mappedLiveValue(mapping, samples) {
  if (!mapping?.channel) return null;
  const sample = samples.find((candidate) => candidate.key === mapping.channel
    && !candidate.error && !candidate.text && Number.isFinite(Number(candidate.value)));
  if (!sample) return null;
  const scale = Number(mapping.scale); const offset = Number(mapping.offset);
  if (!Number.isFinite(scale) || !Number.isFinite(offset)) return null;
  return { sample, value: Number(sample.value) * scale + offset };
}

/* Axis position comes from web/axis-weights.js, which answers with a status
 * instead of null so the three ways an axis can be unusable stay distinct:
 * non-numeric labels, a value past the end, and non-monotonic breakpoints. */
function axisInterpolationWeights(values, target) {
  const position = AxisWeights.of(values, target);
  return { status: position.status, parts: position.parts, detail: position.detail };
}

function updateMapLiveTrace(samples = state.lastSamples || []) {
  $$('.map-value.live-trace, .map-value.live-trace-weight').forEach((cell) => {
    cell.classList.remove('live-trace', 'live-trace-weight');
    cell.style.removeProperty('--trace-weight');
    delete cell.dataset.traceWeight;
  });
  if (!maps.render) return;
  const traces = []; let mappedTables = 0; let waiting = 0; let outside = 0;
  let notNumeric = 0; let unordered = 0; let firstDetail = '';
  maps.render.tables.forEach((table) => {
    const mapping = mapTraceMapping(table);
    if (!mapping?.x?.channel || !mapping?.y?.channel) return;
    mappedTables += 1;
    const xLive = mappedLiveValue(mapping.x, samples);
    const yLive = mappedLiveValue(mapping.y, samples);
    if (!xLive || !yLive) { waiting += 1; return; }
    const xPosition = axisInterpolationWeights(table.axes.x.values, xLive.value);
    const yPosition = axisInterpolationWeights(table.axes.y.values, yLive.value);
    const statuses = [xPosition.status, yPosition.status];
    if (statuses.includes('non-numeric')) {
      notNumeric += 1;
      firstDetail = firstDetail || [xPosition.detail, yPosition.detail]
        .find((detail) => detail) || '';
      return;
    }
    if (statuses.includes('unordered')) { unordered += 1; return; }
    if (statuses.includes('outside')) { outside += 1; return; }
    const xWeights = xPosition.parts;
    const yWeights = yPosition.parts;
    const weightedCells = yWeights.flatMap((yPart) => xWeights.map((xPart) => ({
      row: yPart.index, col: xPart.index, weight: yPart.weight * xPart.weight,
    }))).filter((part) => part.weight > 1e-9);
    weightedCells.forEach((part) => {
      const candidate = $$('.map-value').find((cell) => cell.dataset.mapId === table.id
        && Number(cell.dataset.mapRow) === part.row
        && Number(cell.dataset.mapCol) === part.col);
      if (!candidate) return;
      candidate.classList.add('live-trace-weight');
      candidate.style.setProperty('--trace-weight', part.weight.toFixed(6));
      candidate.dataset.traceWeight = part.weight.toFixed(6);
    });
    const nearestPart = weightedCells.reduce((best, part) =>
      part.weight > best.weight ? part : best, weightedCells[0]);
    const cell = $$('.map-value').find((candidate) => candidate.dataset.mapId === table.id
      && Number(candidate.dataset.mapRow) === nearestPart.row
      && Number(candidate.dataset.mapCol) === nearestPart.col);
    if (cell) cell.classList.add('live-trace');
    const weights = weightedCells.map((part) =>
      `r${part.row + 1}c${part.col + 1} ${(part.weight * 100).toFixed(1)}%`).join(', ');
    traces.push(`${table.title}: ${mapping.y.channel}→${fmtValue(yLive.value)} ${table.axes.y.units}, `
      + `${mapping.x.channel}→${fmtValue(xLive.value)} ${table.axes.x.units} · nearest `
      + `${table.axes.y.values[nearestPart.row]} × ${table.axes.x.values[nearestPart.col]} · interpolation ${weights}`);
  });
  const status = $('#mapLiveTraceStatus');
  if (!status) return;
  if (traces.length) {
    status.textContent = `Read-only explicit live trace: ${traces.length} nearest cell${traces.length === 1 ? '' : 's'} highlighted; interpolation weights shown on surrounding cells · ${traces.slice(0, 2).join(' · ')}`;
  } else if (!mappedTables) {
    status.textContent = 'No explicit live-trace mappings. Open a table’s “Live trace mapping” controls and map both axes to validated channels.';
  } else if (waiting) {
    status.textContent = `${waiting} mapped table(s) waiting for both selected live channels to be polled.`;
  } else {
    // Every cause is named. Answering "outside the axes" when the definition's
    // labels are not numbers sends the reader to fix the wrong thing.
    const causes = [];
    if (outside) {
      causes.push(`${outside} mapped table(s) received values outside their defined axes; no edge cell was falsely highlighted.`);
    }
    if (notNumeric) {
      causes.push(`${notNumeric} mapped table(s) have axis labels that are not numbers`
        + `${firstDetail ? ` (${firstDetail})` : ''}, so there is no interpolation position to show.`);
    }
    if (unordered) {
      causes.push(`${unordered} mapped table(s) have axis labels that are not monotonic, so no breakpoints bracket the value.`);
    }
    status.textContent = causes.join(' ') || 'Mapped tables produced no live position this poll.';
  }
}

function renderLiveEmpty() {
  const grid = $('#liveGrid');
  if (!grid) return;
  const connected = Boolean(state.connected);
  grid.innerHTML = `<div class="live-empty" data-live-empty>
    <svg class="ui-ico live-empty-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M4.5 16.5a8.5 8.5 0 1 1 15 0"/><path d="M12 14 16 9.5"/><circle cx="12" cy="14" r="1.4"/></svg>
    <div class="live-empty-copy">
      <strong>No live channels sampled yet</strong>
      <p class="muted small">${connected
        ? 'Click <b>Start polling</b> above (or <b>Poll</b> in the ribbon) to stream channels from the connected ECU.'
        : 'Connect to a motorcycle in Garage, then click <b>Start polling</b> above (or <b>Poll</b> in the ribbon) to stream channels here.'}</p>
    </div>
  </div>`;
}

function renderLive(samples) {
  state.lastSamples = samples;
  updateMapLiveTrace(samples);
  if (typeof updateRibbonTelemetry === 'function') updateRibbonTelemetry(samples);
  if (!samples || !samples.length) {
    renderLiveEmpty();
    return;
  }
  const byKey = new Map(state.parameters.map((p) => [p.key, p]));

  $('#liveGrid').innerHTML = samples.map((s) => {
    const meta = byKey.get(s.key) || {};
    if (s.error) {
      return `<article class="metric bad">
        <small>${esc(s.name)}</small><strong class="err">no answer</strong>
        <label>${esc(s.error.slice(0, 80))}</label></article>`;
    }
    const history = state.history.get(s.key) || [];
    const display = s.text || `${Temp.value(s.value, s.unit)}`;
    const span = isCelsiusUnit(s.unit)
      ? [Temp.value(meta.min, s.unit), Temp.value(meta.max, s.unit)]
      : [meta.min, meta.max];
    const trace = isCelsiusUnit(s.unit)
      ? history.map((v) => Temp.value(v, s.unit))
      : history;
    return `<article class="metric">
      <small>${esc(s.name)}</small>
      <strong>${esc(display)} <em>${esc(Temp.label(s.unit))}</em></strong>
      ${s.text ? '' : sparkline(trace, span[0], span[1])}
      <label>0x${s.local_id.toString(16).toUpperCase().padStart(2, '0')} · ${esc(s.raw)}</label>
    </article>`;
  }).join('');

  $('#rawTable tbody').innerHTML = samples.map((s) => {
    const meta = byKey.get(s.key) || {};
    return `<tr>
      <td>${esc(s.name)}</td>
      <td><code>0x${s.local_id.toString(16).toUpperCase().padStart(2, '0')}</code></td>
      <td><code>${esc(s.raw || '—')}</code></td>
      <td>${s.error ? `<span class="err">${esc(s.error.slice(0, 60))}</span>` : `${s.text ? esc(s.text) : Temp.text(s.value, s.unit)}`}</td>
      <td><span class="conf ${confidenceClass(meta.confidence)}">${esc(meta.confidence || '?')}</span></td>
    </tr>`;
  }).join('');
}

async function pollOnce() {
  const keys = Array.from(state.selectedChannels);
  if (!keys.length) return;
  const started = performance.now();
  const epoch = state.plotEpoch, run = state.plotRun;
  try {
    const data = await api(`/api/live?keys=${keys.join(',')}`);
    if (!state.polling || state.plotEpoch !== epoch || state.plotRun !== run) return;
    data.samples.forEach((s) => {
      if (s.value === null || s.text) return;
      const arr = state.history.get(s.key) || [];
      arr.push(s.value);
      if (arr.length > HISTORY_LEN) arr.shift();
      state.history.set(s.key, arr);
    });
    state.liveLog.push({
      t: data.at || Date.now() / 1000,
      plotEpoch: epoch, plotRun: run,
      values: Object.fromEntries(data.samples.map((s) => [s.key, s])),
    });
    if (state.liveLog.length > 5000) state.liveLog.shift();
    $('#exportLiveBtn').disabled = false;
    renderLive(data.samples);
    if (!$('#live').classList.contains('hidden')) renderLivePlot();
    renderAnalysis(data.derived, data.findings);
    const elapsed = performance.now() - started;
    $('#pollRate').textContent =
      `${keys.length} channels · ${elapsed.toFixed(0)} ms/sweep · ${(1000 / Math.max(elapsed, 1)).toFixed(1)} Hz max`;
  } catch (err) {
    if (!state.polling || state.plotEpoch !== epoch || state.plotRun !== run) return;
    stopPolling();
    toast(`Polling stopped: ${err.message}`, 'bad');
  }
}

async function prepareAndStartPolling() {
  if (state.polling) { stopPolling(); return; }
  if (isPhysicalSelection()) {
    const wanted = await choiceDialog(
      'Choose the motorcycle state',
      '<p class="guide-intro">Live values mean different things with the engine stopped and running. Pick the state this check needs.</p>',
      [
        { value: 'off', label: 'Key ON · engine OFF', tone: 'primary' },
        { value: 'running', label: 'Start and idle the engine', tone: 'primary' },
      ],
    );
    if (!wanted) return;
    const ready = await prepareEngineState(
      wanted,
      wanted === 'running'
        ? 'Prepare for running live data.'
        : 'Prepare for key-on, engine-off sensor checks.',
    );
    if (!ready) return;
  }
  startPolling();
}

function getPollIntervalMs() {
  const n = Number(Prefs.get('pollIntervalMs', '250'));
  return Number.isFinite(n) && n >= 100 && n <= 5000 ? Math.round(n) : 250;
}

function startPolling() {
  if (state.polling) return;
  state.polling = true;
  state.plotRun += 1;
  const run = state.plotRun;
  $('#pollBtn').textContent = 'Stop polling';
  $('#pollBtn').classList.add('danger');
  if ($('#ribbonPollBtn')) {
    if ($('#ribbonPollLabel')) $('#ribbonPollLabel').textContent = 'Stop';
    $('#ribbonPollBtn').classList.add('polling');
  }
  const loop = async () => {
    if (!state.polling || state.plotRun !== run) return;
    await pollOnce();
    if (state.polling && state.plotRun === run) state.pollTimer = setTimeout(loop, getPollIntervalMs());
  };
  loop();
}

function stopPolling() {
  state.polling = false;
  state.plotRun += 1;
  clearTimeout(state.pollTimer);
  $('#pollBtn').textContent = 'Start polling';
  $('#pollBtn').classList.remove('danger');
  if ($('#ribbonPollBtn')) {
    if ($('#ribbonPollLabel')) $('#ribbonPollLabel').textContent = 'Poll';
    $('#ribbonPollBtn').classList.remove('polling');
  }
  $('#pollRate').textContent = 'idle';
}

/* -------------------------------------------------------------- faults */

function renderGate(decision, container) {
  if (!decision) { container.innerHTML = ''; return; }
  if (decision.allowed) {
    container.innerHTML = `<div class="gate ok">All preconditions satisfied.</div>`;
    return;
  }
  container.innerHTML = `<div class="gate blocked">
    <b>Blocked.</b>
    <ul>${decision.checks.filter((c) => !c.passed)
      .map((c) => `<li><code>${esc(c.name)}</code> ${esc(c.detail)}</li>`).join('')}</ul>
  </div>`;
}

async function readDtcsWithGuide() {
  if (!(await prepareEngineState('off', 'Read fault memory in a stable key-on, engine-off state.'))) return;
  try { await readDtcs(); } catch (err) { toast(err.message, 'bad'); }
}

async function readDtcs() {
  const data = await api('/api/dtcs');
  const list = data.dtcs;
  $('#faultBadge').textContent = list.length;
  $('#faultBadge').classList.toggle('hidden', !list.length);
  $('#dtcSummary').textContent = list.length
    ? `${list.length} code${list.length > 1 ? 's' : ''} reported`
    : data.format === 'harley-j1850' ? 'No codes reported by responding modules; missing modules are unknown.'
    : data.format === 'obd-stored' ? 'No stored codes reported (pending codes not read).'
    : data.format === 'uds-dtc-19-02' ? 'No UDS DTC records reported for status mask 0xFF (other modules not queried).'
    : data.format === 'kawasaki-ninja7' ? 'No codes reported by the source-described query; other fault states are unknown.' : 'Fault memory is clean.';

  const context = Object.entries(data.context || {});
  const obdHtml = (data.format === 'obd-stored' || data.format === 'uds-dtc-19-02')
    ? `<div class="gate blocked">${esc(data.note || (data.format === 'uds-dtc-19-02' ? 'UDS DTC records only.' : 'Stored codes only.'))}</div>` : '';
  const kawasakiHtml = data.format === 'kawasaki-ninja7' ? `<div class="gate blocked">${esc(data.note || '')}</div>` : '';
  const harleyHtml = data.format === 'harley-j1850' ? `<div class="gate blocked">${esc(data.note || '')}
    ${Object.entries(data.modules || {}).map(([name, module]) => `<span class="tag">${esc(name)}: ${module.responded ? 'responded' : 'no verified response'}</span>`).join(' ')}</div>` : '';
  const legacyHtml = data.format === 'legacy-fault-bitfields'
    ? `<div class="gate blocked"><b>Legacy raw fault flags.</b> ${esc(data.note || '')}
       ${(data.registers || []).map((r) =>
         `<span class="tag">${esc(r.hex_request)} = <b>${esc(r.hex_value)}</b></span>`
       ).join(' ')}</div>`
    : '';
  const contextHtml = context.length
    ? `<div class="fault-context"><span class="muted small">Context observed at read time
        ${data.context_note ? `<span title="${esc(data.context_note)}">(?)</span>` : ''}:</span>
       ${context.map(([k, c]) =>
         `<span class="tag">${esc(c.name)} <b>${esc(Temp.value(c.value, c.unit))}${c.unit ? ' ' + esc(Temp.label(c.unit)) : ''}</b></span>`
       ).join(' ')}</div>`
    : '';

  $('#faultList').innerHTML = obdHtml + harleyHtml + kawasakiHtml + legacyHtml + contextHtml + (list.length ? list.map((d) => `
    <article class="fault ${d.warning_indicator ? 'warn' : ''}">
      <div class="fault-code">${esc(d.code)}</div>
      <div class="fault-info">
        <strong>${esc(d.description || 'No description in the catalog for this code')}</strong>
        ${window.harleyCodeReference?.lookup(d.code).map((description) => `<small class="local-harley-reference">Local Harley reference (fitment unverified): ${esc(description)}</small>`).join('') || ''}
        <small>${d.status_byte == null ? 'status byte not supplied' : `status byte 0x${d.status_byte.toString(16).toUpperCase().padStart(2, '0')}`}${d.ftb ? ` · FTB 0x${esc(d.ftb)}` : ''}
          · kind ${esc(d.kind)}${d.warning_indicator ? ' · warning lamp' : ''}</small>
      </div>
      <div class="fault-status ${d.status}">${esc(d.status)}</div>
    </article>`).join('')
    : `<article class="panel empty"><div class="empty-icon">${data.format === 'harley-j1850' ? '?' : '✓'}</div>
       <h3>No diagnostic trouble codes reported</h3><p>${data.format === 'harley-j1850' ? 'Only verified responses were examined; missing modules and fault status remain unknown.' : data.format === 'obd-stored' ? 'No stored codes reported; pending codes were not read.' : data.format === 'uds-dtc-19-02' ? 'No UDS DTC records reported for status mask 0xFF; other modules were not queried.' : data.format === 'kawasaki-ninja7' ? 'This query reported no codes; other fault states were not established.' : 'The ECU reports a clean fault memory.'}</p></article>`);

  state.clearDecision = data.clear;
  renderGate(data.clear, $('#clearGate'));
  $('#clearDtcBtn').disabled = !data.clear.allowed;
}

async function clearDtcs() {
  if (!(await prepareEngineState('off', 'Clear stored fault history only with the engine stopped.'))) return;
  try { await readDtcs(); } catch (err) { toast(err.message, 'bad'); return; }
  if (!state.clearDecision?.allowed) {
    toast('The safety gate still blocks fault clearing. Review the failed checks.', 'bad');
    return;
  }
  const ok = await confirmDialog('Clear fault memory',
    `<p>This erases stored codes from the ECU. If the underlying fault is still
     present it will come back, but the <b>history is gone</b> — including freeze-frame
     context you may want for diagnosis.</p>
     <p class="muted">Read and export a report first if you have not.</p>`,
    'Clear fault memory');
  if (!ok) return;
  try {
    await api('/api/dtcs/clear', { method: 'POST', body: { token: state.clearDecision.token } });
    toast('Fault memory cleared.', 'ok');
    await readDtcs();
  } catch (err) { toast(err.message, 'bad'); }
}

/* ------------------------------------------------------------- service */

async function loadServiceActions() {
  if (!state.connected) {
    $('#routineList').innerHTML = '<p class="muted">Connect to an ECU first.</p>';
    $('#actuatorList').innerHTML = '';
    return;
  }
  const [routines, actuators] = await Promise.all([
    api('/api/routines'), api('/api/actuators'),
  ]);
  state.actions.clear();
  routines.routines.forEach((item) => state.actions.set(`routine:${item.key}`, item));
  actuators.actuators.forEach((item) => state.actions.set(`actuator:${item.key}`, item));

  $('#routineList').innerHTML = routines.routines.length
    ? routines.routines.map((r) => actionCard(r, 'routine')).join('')
    : '<p class="muted">No adaptation routines are mapped for this ECU family.</p>';

  $('#actuatorList').innerHTML = actuators.actuators.length
    ? actuators.actuators.map((a) => actionCard(a, 'actuator')).join('')
    : '<p class="muted">No actuators are mapped for this ECU family.</p>';

  $$('[data-action]').forEach((btn) => (btn.onclick = () => runAction(
    btn.dataset.action, btn.dataset.key, btn.dataset.token
  )));
}

function actionCard(item, kind) {
  const d = item.decision;
  const blocked = !d.allowed;
  const hardChecks = new Set(['mode', 'capability', 'definition-confidence', 'operation-confidence']);
  const hardBlocked = (d.checks || []).some((check) => !check.passed && hardChecks.has(check.name));
  return `<article class="action ${blocked ? 'blocked' : ''}">
    <div class="action-head">
      <div>
        <strong>${esc(item.name)}</strong>
        <span class="conf ${confidenceClass(item.confidence)}">${esc(item.confidence)}</span>
        <code>0x${item.local_id.toString(16).toUpperCase().padStart(2, '0')}</code>
      </div>
      <button class="btn ${blocked ? '' : 'danger'}" ${hardBlocked ? 'disabled' : ''}
        data-action="${kind}" data-key="${esc(item.key)}" data-token="${esc(d.token || '')}">
        ${blocked ? 'Prepare' : (kind === 'actuator' ? `Pulse ${item.max_pulse_s}s` : 'Run')}
      </button>
    </div>
    ${item.description ? `<p>${esc(item.description)}</p>` : ''}
    ${item.warning ? `<p class="action-warn">⚠ ${esc(item.warning)}</p>` : ''}
    ${item.follow_up ? `<p class="muted small"><b>Afterwards:</b> ${esc(item.follow_up)}</p>` : ''}
    ${blocked ? `<ul class="fail-list">${d.checks.filter((c) => !c.passed)
      .map((c) => `<li><code>${esc(c.name)}</code> ${esc(c.detail)}</li>`).join('')}</ul>` : ''}
  </article>`;
}

async function runAction(kind, key, token) {
  let item = state.actions.get(`${kind}:${key}`) || {};
  const label = kind === 'actuator' ? 'Energise output' : 'Run routine';
  const required = item.requires_engine_running ? 'running' : 'off';
  if (!(await prepareEngineState(
    required,
    `${item.name || key} requires the engine ${required === 'running' ? 'running' : 'stopped'}.`,
  ))) return;

  // Preparation can take longer than a safety token is valid. Re-evaluate all
  // measured conditions now and use a freshly issued operation-bound token.
  try {
    const latest = await api(kind === 'actuator' ? '/api/actuators' : '/api/routines');
    item = (latest[kind === 'actuator' ? 'actuators' : 'routines'] || [])
      .find((candidate) => candidate.key === key) || item;
    if (!item.decision?.allowed) {
      const failed = (item.decision?.checks || []).filter((check) => !check.passed)
        .map((check) => check.detail).join(' ');
      toast(failed || 'The safety gate still blocks this action.', 'bad');
      loadServiceActions();
      return;
    }
    token = item.decision.token;
  } catch (err) {
    toast(`Could not refresh the safety checks: ${err.message}`, 'bad');
    return;
  }

  const ok = await confirmDialog(`${label}: ${item.name || key}`,
    isHostedDemo()
      ? guideBody(
          kind === 'actuator'
            ? 'This pulses a simulated output on the virtual motorcycle.'
            : 'This runs an adaptation against the simulated ECU.',
          [
            'The virtual connector, power supply, and motorcycle state are ready.',
            kind === 'actuator'
              ? `The demo releases the output after ${item.max_pulse_s || '?'} seconds.`
              : 'The demo records the learned-value change in this browser session.',
            'The normal safety decision and operation token still run.',
          ],
          'No physical component can move or energise.',
        )
      : (kind === 'actuator'
        ? guideBody(
            'This command energises a real output on the motorcycle.',
            [
              'Confirm the motorcycle is stable and nobody is touching the component under test.',
              'Keep fuel away from sparks, hot exhaust parts, and electrical connectors.',
              `The workstation will release the output after ${item.max_pulse_s || '?'} seconds.`,
            ],
            item.warning || 'Be ready to use the kill switch if anything unexpected happens.',
            true,
          )
        : guideBody(
            'This changes values the ECU has learned.',
            [
              'Do not touch the throttle or controls while the routine runs.',
              'Keep the ignition key ON and do not unplug the diagnostic cable.',
              'Wait for the completion message before doing the follow-up step.',
            ],
            item.warning || 'The motorcycle may idle or run differently until it relearns.',
            true,
          )),
    label);
  if (!ok) return;

  try {
    const path = kind === 'actuator' ? '/api/actuators/pulse' : '/api/routines/run';
    const result = await api(path, { method: 'POST', body: { key, token } });
    if (kind === 'routine') {
      await infoDialog(
        'Routine complete — next step',
        guideBody(
          `${item.name || key} completed.`,
          [result.follow_up || item.follow_up || 'Keep the key ON and verify the result before starting the engine.'],
          'When the work is finished, use Disconnect before turning the ignition key OFF.',
        ),
        'Continue',
      );
    } else {
      toast(`${item.name || key}: pulse complete and output released.`, 'ok');
    }
    setTimeout(loadServiceActions, kind === 'actuator' ? 1200 : 400);
  } catch (err) {
    toast(err.message, 'bad');
    loadServiceActions();
  }
}

/* ------------------------------------------------------------ discovery */

const parseId = (v) => {
  const n = String(v).trim().toLowerCase().startsWith('0x')
    ? parseInt(v, 16) : parseInt(v, 10);
  return Number.isFinite(n) ? Math.max(0, Math.min(255, n)) : 0;
};

async function runScan() {
  if (isPhysicalSelection()) {
    const wanted = await choiceDialog(
      'Prepare this discovery sweep',
      '<p class="guide-intro">Use a known motorcycle state so two sweeps can be compared honestly.</p>',
      [
        { value: 'off', label: 'Key ON · engine OFF', tone: 'primary' },
        { value: 'running', label: 'Start and idle the engine', tone: 'primary' },
      ],
    );
    if (!wanted || !(await prepareEngineState(wanted, 'Set the motorcycle state for this read-only sweep.'))) return;
  }
  $('#scanBtn').disabled = true;
  $('#scanSummary').textContent = 'sweeping…';
  try {
    state.scan = await api('/api/discover', {
      method: 'POST',
      body: { start: parseId($('#scanStart').value), end: parseId($('#scanEnd').value) },
    });
    renderScan();
    toast(`${state.scan.answered} of ${state.scan.scanned} identifiers answered.`, 'ok');
  } catch (err) { toast(err.message, 'bad'); }
  finally {
    const capabilities = new Set(state.selection?.ecu?.effective_capabilities || []);
    $('#scanBtn').disabled = !state.connected || !capabilities.has('discover');
  }
}

function renderScan() {
  const scan = state.scan;
  if (!scan) return;
  $('#scanSummary').textContent =
    `${scan.answered} answered of ${scan.scanned} scanned (0x${scan.range[0].toString(16)}–0x${scan.range[1].toString(16)})`;
  $('#snapshotBtn').disabled = false;
  $('#exportScanBtn').disabled = false;

  const known = new Map(state.parameters.map((p) => [p.local_id, p]));
  const base = state.baseline
    ? new Map(state.baseline.identifiers.map((i) => [i.local_id, i])) : null;

  $('#scanTable tbody').innerHTML = scan.identifiers.map((i) => {
    const prior = base?.get(i.local_id);
    const changed = prior && prior.answered && i.answered && prior.raw !== i.raw;
    const param = known.get(i.local_id);
    return `<tr class="${changed ? 'changed' : ''} ${i.answered ? '' : 'dim'}">
      <td><code>${esc(i.hex_id)}</code></td>
      <td>${i.answered ? '<span class="yes">yes</span>' : `<span class="no">NRC ${i.nrc ?? '—'}</span>`}</td>
      <td>${i.length ?? '—'}</td>
      <td><code>${esc(i.raw || '')}</code></td>
      <td>${i.int_be ?? ''}</td>
      <td>${changed ? `<code>${esc(prior.raw)}</code> → <code>${esc(i.raw)}</code>` : ''}</td>
      <td>${param ? `${esc(param.name)} <span class="conf ${confidenceClass(param.confidence)}">${esc(param.confidence)}</span>` : '<span class="muted">unmapped</span>'}</td>
    </tr>`;
  }).join('');
}

function download(filename, text, type = 'text/plain') {
  // Inside the desktop app the host writes the file (to your exports folder,
  // never overwriting one that is already there) instead of hoping the
  // webview honours a blob download. In a browser tab: the browser's own
  // download, unchanged.
  const host = window.gobDesktop;
  if (host && host.available) {
    host.saveText(filename, text, type)
      .then((saved) => toast(`Saved ${saved.name} to ${saved.dir}`, 'ok'))
      .catch((err) => toast(`Could not save ${filename}: ${err.message}`, 'bad'));
    return;
  }
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement('a');
  a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}

function printView() {
  // Webviews do not implement window.print() usefully, so the desktop host
  // writes a standalone snapshot and opens it where printing works.
  const host = window.gobDesktop;
  if (host && host.available) {
    host.printView()
      .then((saved) => toast(String(saved.note || `Printable copy: ${saved.path}`), 'ok'))
      .catch((err) => toast(`Could not prepare a printable copy: ${err.message}`, 'bad'));
    return;
  }
  window.print();
}

/* The desktop app gets a small host row in the sidebar: where its files are,
 * and a way out. None of it exists in a browser tab. */
function setupDesktopRow() {
  const host = window.gobDesktop;
  const foot = document.querySelector('.sidebar-foot');
  if (!host || !host.available || !foot) return;
  const row = document.createElement('div');
  row.className = 'desktop-row';
  row.innerHTML = `
    <div class="muted small">Desktop app &middot; files in <code id="deskExportPathCode">${esc(host.exports)}</code></div>
    <div class="toolbar">
      <button class="btn small" id="deskExportsBtn">Open exports</button>
      <button class="btn small" id="deskDataBtn">Data folder</button>
      <button class="btn small" id="deskQuitBtn">Quit</button>
    </div>`;
  const disclaimer = foot.querySelector('.disclaimer');
  foot.insertBefore(row, disclaimer || null);
  row.querySelector('#deskExportsBtn').onclick = () => host.openFolder('exports')
    .then((r) => toast(r.note || `Opened ${r.path}`, r.ok ? 'ok' : 'warn'))
    .catch((err) => toast(err.message, 'bad'));
  row.querySelector('#deskDataBtn').onclick = () => host.openFolder('data')
    .then((r) => toast(r.note || `Opened ${r.path}`, r.ok ? 'ok' : 'warn'))
    .catch((err) => toast(err.message, 'bad'));
  row.querySelector('#deskQuitBtn').onclick = () => host.quit()
    .then((r) => toast(r.note || 'Closing the app.', r.ok ? 'ok' : 'warn'))
    .catch((err) => toast(err.message, 'bad'));
}

/* ------------------------------------------------------------- sessions */

async function loadSessions() {
  const data = await api('/api/sessions');
  state.sessions = data.sessions;
  fillCompareSelects();
  $('#sessionDir').textContent = `${data.sessions.length} recorded session(s)`;
  $('#sessionList').innerHTML = data.sessions.length ? data.sessions.map((s) => `
    <div class="session-item">
      <button class="session-row" data-name="${esc(s.name)}">
        <div><strong>${esc(s.meta.model || s.meta.ecu_family || 'session')}</strong>
          <small>${esc(s.meta.ecu_family || '')} · ${esc(s.meta.transport || '')} · ${esc(s.meta.mode || '')}</small></div>
        <div class="muted small">${(s.size / 1024).toFixed(1)} kB · ${new Date(s.modified * 1000).toLocaleString()}${
          s.partial ? ` · <span class="no">${esc(String(s.corrupt_lines || 1))} unreadable line(s)</span>` : ''}</div>
      </button>
      <div class="toolbar">
        <button class="btn small" data-csv="${esc(s.name)}">Export CSV</button>
        <button class="btn small" data-replay="${esc(s.name)}">Replay</button>
      </div>
    </div>`).join('')
    : '<p class="muted">No sessions recorded yet. Connect to create one.</p>';

  $$('.session-row').forEach((b) => (b.onclick = () => loadSessionEvents(b.dataset.name)));
  $$('#sessionList button[data-csv]').forEach((b) => (b.onclick = () => exportSessionCsv(b.dataset.csv)));
  $$('#sessionList button[data-replay]').forEach((b) => (b.onclick = () => loadReplay(b.dataset.replay)));
}

async function loadSessionEvents(name) {
  const data = await api(`/api/sessions/events?name=${encodeURIComponent(name)}&limit=400`);
  $('#sessionEvents').innerHTML =
    `<div class="muted small">${data.total} events, showing the last ${data.events.length}</div>`
    // A torn recording is served, not hidden: say so above the events, because
    // a log that silently stops is indistinguishable from one that ended.
    + (data.partial ? `<div class="log-line"><span class="no">${esc(data.note || 'this recording has unreadable lines')}</span></div>` : '')
    + data.events.map((e) => {
      const time = new Date(e.t * 1000).toLocaleTimeString();
      let body = '';
      if (e.kind === 'frame') body = `<span class="dir ${e.dir}">${e.dir}</span> <code>${esc(e.hex)}</code>`;
      else if (e.kind === 'sample') body = `${esc(e.key)} = ${Temp.text(e.value, e.unit)} <code>${esc(e.raw)}</code>`;
      else if (e.kind === 'safety') body = `${e.allowed ? '<span class="yes">allowed</span>' : '<span class="no">refused</span>'} ${esc(e.operation)} — ${esc(e.reason)}`;
      else if (e.kind === 'action') body = `<b>${esc(e.name)}</b> ${esc(JSON.stringify(e.detail).slice(0, 160))}`;
      else if (e.kind === 'error') body = `<span class="no">${esc(e.where)}</span> ${esc(e.message)}`;
      else body = esc(JSON.stringify(e).slice(0, 200));
      return `<div class="log-line"><span class="log-t">${time}</span><span class="log-k">${esc(e.kind)}</span>${body}</div>`;
    }).join('');
}

/* ------------------------------------------------------- export, replay */

async function exportSessionCsv(name) {
  try {
    const data = await api(`/api/sessions/export?name=${encodeURIComponent(name)}&format=csv`);
    if (!data.rows) return toast('That session has no samples in it to export.', 'warn');
    download(data.filename, data.content, 'text/csv');
    toast(`${data.rows} sweeps exported.`, 'ok');
  } catch (err) { toast(err.message, 'bad'); }
}

/* Everything polled since the page was opened, as CSV. Same shape as the
 * server-side export, so the two files can sit in the same spreadsheet. */
function csvEscapeCell(val) {
  let s = val === null || val === undefined ? '' : String(val);
  // A spreadsheet runs a cell that begins with =, +, - or @, and some of those
  // formulas reach the network or the filesystem (DDE, HYPERLINK, WEBSERVICE).
  // Channel names, fault text and values can all come from a third-party XDF or
  // a decoder table, so quote the cell rather than trusting it. A leading sign
  // that belongs to a number is left alone so temperature and trim columns keep
  // importing as numbers. Mirrors guzzionboard/csvsafe.py.
  const numeric = /^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?$/.test(s);
  if (!numeric && /^[=+\-@\t\r]/.test(s)) s = `'${s}`;
  if (/[",\r\n]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
  return s;
}

function exportLiveCsv() {
  const log = state.liveLog;
  if (!log.length) return toast('Nothing polled yet.', 'warn');
  const keys = [];
  log.forEach((row) => Object.keys(row.values).forEach((k) => {
    if (!keys.includes(k)) keys.push(k);
  }));
  const units = {};
  log.forEach((row) => Object.entries(row.values).forEach(([k, v]) => {
    if (units[k] === undefined) units[k] = v.unit || '';
  }));
  const t0 = log[0].t;
  const lines = [
    ['time_unix', 'elapsed_s', ...keys, ...keys.map((k) => `${k}_raw`)].map(csvEscapeCell).join(','),
    ['', 's', ...keys.map((k) => units[k]), ...keys.map(() => 'bytes')].map(csvEscapeCell).join(','),
    ...log.map((row) => [
      row.t.toFixed(4), (row.t - t0).toFixed(3),
      ...keys.map((k) => (row.values[k]?.value ?? '')),
      ...keys.map((k) => (row.values[k]?.raw ?? '')),
    ].map(csvEscapeCell).join(',')),
  ];
  download(`guzzionboard-live-${Date.now()}.csv`, lines.join('\n'), 'text/csv');
  toast(`${log.length} sweeps exported.`, 'ok');
}

async function loadReplay(name) {
  try {
    state.replay = await api(`/api/sessions/replay?name=${encodeURIComponent(name)}`);
  } catch (err) { return toast(err.message, 'bad'); }
  if (state.replay.definition?.warning) toast(state.replay.definition.warning, 'warn');
  else if (state.replay.definition && state.replay.definition.matched === false && state.replay.definition.recorded) {
    toast(`Replaying a recording made with ${state.replay.definition.recorded}.`, 'info');
  }
  if (state.replay.partial) toast('This recording has unreadable lines; the replay starts from what survived.', 'warn');
  const frames = state.replay.frames;
  if (!frames.length) {
    $('#replayClock').textContent = 'this session recorded no samples';
    return toast('That session has no samples to replay.', 'warn');
  }
  $('#replayScrub').max = String(frames.length - 1);
  $('#replayScrub').value = '0';
  $('#replayScrub').disabled = false;
  $('#replayPlayBtn').disabled = false;
  showReplayFrame(0);
  toast(`${frames.length} sweeps over ${state.replay.duration_s} s.`, 'ok');
}

function showReplayFrame(index) {
  const frame = state.replay?.frames?.[index];
  if (!frame) return;
  $('#replayClock').textContent =
    `${frame.elapsed.toFixed(1)} s of ${state.replay.duration_s} s · sweep ${index + 1}/${state.replay.frames.length}`;

  const measured = Object.values(frame.values).map((v) => `
    <article class="metric">
      <small>${esc(v.key)}</small>
      <strong>${Temp.text(v.value, v.unit)}</strong>
      <label>${esc(v.raw || '—')}</label>
    </article>`).join('');
  const derived = frame.derived.map((c) => `
    <article class="metric derived">
      <small>${esc(c.name)}</small>
      <strong>${esc(Temp.valueFor(c.value, c.unit, c.delta))} <em>${esc(Temp.labelFor(c.unit))}</em></strong>
      <label>${esc(c.sources.join(' + '))}</label>
    </article>`).join('');
  $('#replayGrid').innerHTML = measured + derived;

  $('#replayFindings').innerHTML = frame.findings.map((f) => `
    <div class="finding ${esc(f.level)}">
      <div class="finding-head"><b>${esc(f.title)}</b>
        <span class="finding-level ${esc(f.level)}">${esc(f.level)}</span></div>
      <p class="small">${esc(f.detail)}</p>
    </div>`).join('');
}

function toggleReplayPlay() {
  if (state.replayTimer) {
    clearInterval(state.replayTimer);
    state.replayTimer = null;
    $('#replayPlayBtn').textContent = 'Play';
    return;
  }
  $('#replayPlayBtn').textContent = 'Pause';
  state.replayTimer = setInterval(() => {
    const scrub = $('#replayScrub');
    const next = Number(scrub.value) + 1;
    if (next > Number(scrub.max)) return toggleReplayPlay();
    scrub.value = String(next);
    showReplayFrame(next);
  }, 300);
}

/* --------------------------------------------------------------- report */

async function buildReport() {
  try {
    state.report = await api(`/api/report?temp_unit=${Temp.unit()}`);
    $('#reportText').textContent = state.report.text;
    $('#downloadReportBtn').disabled = false;
    $('#downloadJsonBtn').disabled = false;
    toast('Report built.', 'ok');
  } catch (err) { toast(err.message, 'bad'); }
}

/* ----------------------------------------------------------------- wire */
/* Brand/year/model onchange handlers are wired in fillYears/fillModels. */

$('#printBtn').onclick = () => printView();
$('#tempUnit').onchange = (e) => {
  Temp.setUnit(e.target.value);
  if (state.lastSamples.length) renderLive(state.lastSamples);
  renderLivePlot();
  if (state.lastAnalysis) renderAnalysis(state.lastAnalysis.derived, state.lastAnalysis.findings);
  toast(`Temperatures shown in ${Temp.unit() === 'F' ? 'Fahrenheit' : 'Celsius'}.`, 'ok');
};
$('#ecuOverride').onchange = updateConnectEnabled;
$('#checklistAccept').onchange = updateConnectEnabled;
$('#connectBtn').onclick = connect;
$('#selectOfflineBtn').onclick = selectForOfflineMaps;
$('#disconnectBtn').onclick = disconnect;
$('#identifyBtn').onclick = identifyWithGuide;
$('#pollBtn').onclick = prepareAndStartPolling;
$('#readDtcBtn').onclick = readDtcsWithGuide;
$('#clearDtcBtn').onclick = clearDtcs;
$('#scanBtn').onclick = runScan;
$('#snapshotBtn').onclick = () => { state.baseline = state.scan; toast('Baseline kept. Change the engine state and sweep again.', 'ok'); renderScan(); };
$('#exportScanBtn').onclick = () => download(`guzzionboard-scan-${Date.now()}.json`, JSON.stringify(state.scan, null, 2), 'application/json');
$('#simRunBtn').onclick = () => simEngine({ running: !(state.sim?.engine?.running) });
$('#simWarmBtn').onclick = () => simEngine({ advance_s: 300 });
$('#simThrottle').oninput = (e) => {
  $('#simThrottleLabel').textContent = `${e.target.value}%`;
  simEngine({ throttle_pct: Number(e.target.value) });
};
$('#simAmbient').oninput = (e) => simEngine({ ambient_c: Number(e.target.value) });
$('#simBattery').oninput = (e) => simEngine({ battery_health: Number(e.target.value) / 100 });
$('#simInGear').onchange = (e) => simEngine({ in_gear: e.target.checked });
$('#simAutoBlip').onchange = (e) => simEngine({ auto_blip: e.target.checked });
$('#simDrop').oninput = (e) => simComms({ drop_rate: Number(e.target.value) / 100 });
$('#simCorrupt').oninput = (e) => simComms({ corrupt_rate: Number(e.target.value) / 100 });
$('#simPending').oninput = (e) => simComms({ pending_rate: Number(e.target.value) / 100 });
$('#simLatency').oninput = (e) => simComms({ extra_latency: Number(e.target.value) / 1000 });
$('#exportLiveBtn').onclick = exportLiveCsv;
$('#replayScrub').oninput = (e) => showReplayFrame(Number(e.target.value));
$('#replayPlayBtn').onclick = toggleReplayPlay;
$('#refreshSessionsBtn').onclick = loadSessions;
$('#buildReportBtn').onclick = buildReport;
$('#downloadReportBtn').onclick = () => download(`guzzionboard-report-${Date.now()}.txt`, state.report.text);
$('#downloadJsonBtn').onclick = () => download(`guzzionboard-report-${Date.now()}.json`, JSON.stringify(state.report.report, null, 2), 'application/json');

window.addEventListener('beforeunload', () => {
  if (state.connected) navigator.sendBeacon?.('/api/disconnect', '{}');
});

(async function boot() {
  try {
    setupDesktopRow();
    $('#tempUnit').value = Temp.unit();
    await loadCatalog();
    await refreshStatus();
    await loadProtocol();
    setInterval(() => { if (!state.polling) refreshStatus().catch(() => {}); }, 5000);
    if (!isHostedDemo()) setInterval(pollAutomaticProtocolUpdate, 30000);
  } catch (err) {
    toast(`Could not reach the local server: ${err.message}`, 'bad');
    updateConnectionGates();
  }
})();


/* ------------------------------------------------- protocol evidence
 * The catalog is data, and a confirmed capability is a data update. Two
 * things are shown here, and they are deliberately separate:
 *
 *   * what this install is running - the shipped catalog, or a signed pack
 *     somebody applied against a pinned key, with its provenance;
 *   * what this session could contribute - a frozen confirmation the operator
 *     attaches to an issue themselves. Nothing is uploaded from here.
 *
 * The local server checks for signed packs in the background; this window
 * refreshes its catalog when an applied pack changes.
 */

const protocol = { state: null, preview: null, envelope: null, bundle: null, busy: false };

let seenAutomaticPack = null;
async function pollAutomaticProtocolUpdate() {
  try {
    const data = await api('/api/protocol-updates');
    const auto = data.automatic || {};
    const digest = data.status?.applied_status?.pack?.sha256 || '';
    if (auto.state === 'applied' && digest && digest !== seenAutomaticPack) {
      seenAutomaticPack = digest;
      await loadCatalog();
      await refreshStatus();
      await loadProtocol();
      toast('A signed read-level protocol update was applied. Existing sessions are unchanged.', 'info');
    }
  } catch (_) { /* offline/local API failures will be shown by the normal status UI */ }
}

async function loadProtocol() {
  const out = $('#protocolOut');
  if (!out) return;
  try {
    const data = await api('/api/protocol-updates');
    protocol.state = data;
    const status = data.status || {};
    const applied = status.applied_status || { state: 'none' };
    const pack = (applied.pack || {});
    const keys = Object.keys(status.trusted_keys || {});
    const stateText = status.applied
      ? `<b>Applied:</b> pack <code>${esc(pack.id || '')}</code> `
        + `(sequence ${esc(pack.sequence ?? '')}), signed by ${esc(pack.key_id || '')}, `
        + `verified ${esc(status.applied_status?.applied_at || '')}`
      : (applied.state === 'refused'
        ? `<b class="bad">An applied pack was refused:</b> ${esc(applied.reason || '')}`
        : '<b>Shipped catalog:</b> no protocol update is applied on this machine.');

    const promotions = Object.entries(applied.promotions || {});
    const selection = data.selection;
    const promoted = selection && selection.field_confirmation
      && Object.keys(selection.field_confirmation).length
      ? `<div class="gate-card ok"><h4>${esc(selection.family)} has a signed field update</h4>`
        + `<p class="small">Update references `
        + `<b>${esc(selection.field_confirmation.independent_sessions || 0)}</b> `
        + `reported field session(s); hardware origin is not independently provable. Check its effects for scope. Family confidence stays `
        + `<b>${esc(selection.confidence)}</b>, so control actions are unchanged.</p></div>`
      : '';

    const confirmations = (data.confirmations || []);
    const session = data.session;
    const canBuild = Boolean(session && session.hardware);

    out.innerHTML = `
      <div class="gate-card ${status.applied ? 'ok' : ''}">
        <h4>What this install is running</h4>
        <p class="small">${stateText}</p>
        <p class="small">Automatic updates: <b>${esc(data.automatic?.state || 'unknown')}</b>${data.automatic?.detail ? ` — ${esc(data.automatic.detail)}` : ''}</p>
        <p class="small">Read-report sharing: <b>${data.sharing?.configured ? 'configured' : 'not configured'}</b>; ${esc(data.sharing?.queued || 0)} queued. ${esc(data.sharing?.note || '')}</p>
        ${promotions.length ? `<p class="small">Promotions in force: ${promotions.map(([ecu, effects]) =>
          `<code>${esc(ecu)}</code> (${effects.map(esc).join(', ')})`).join(' · ')}</p>` : ''}
        <p class="small">Trusted keys: ${keys.length ? keys.map((k) => `<code>${esc(k)}</code>`).join(', ')
          : '<b>none pinned</b> — so no pack can be applied at all'}. `
        + `Source: <code>${esc(status.source_url || '')}</code></p>
      </div>
      ${promoted}
      <div class="gate-card ${canBuild ? '' : 'warn'}">
        <h4>This session</h4>
        <p class="small">${session
          ? (canBuild
            ? `Recording hardware frames to <code>${esc(session.path)}</code>: ${esc(JSON.stringify(session.counts))}. Freeze it to build a confirmation.`
            : 'This session runs against the simulator. The simulator is this project\'s reference implementation, not evidence about a motorcycle, so it cannot confirm anything about hardware.')
          : 'Not recording a session yet. Connect, reproduce the behaviour you are confirming, then freeze the session.'}</p>
      </div>
      <div class="gate-card">
        <h4>Confirmations on this machine (${confirmations.length})</h4>
        ${confirmations.length ? confirmations.map((c) => `
          <p class="small"><code>${esc(c.id)}</code> · ${esc(c.ecu || '')} ·
          ${c.claims.map(esc).join(', ')} ·
          <button class="link-btn" data-verify="${esc(c.id)}">recompute</button>
          <button class="link-btn" data-submit="${esc(c.id)}">submit link</button></p>`).join('')
        : '<p class="small">None yet. A confirmation is local until you attach it to an issue.</p>'}
      </div>`;

    $$('[data-verify]', out).forEach((btn) => {
      btn.onclick = async () => {
        try {
          const report = await api('/api/confirmations/verify', {
            method: 'POST', body: { bundle_path: confirmations
              .find((c) => c.id === btn.dataset.verify).path },
          });
          toast(`Recomputed ${report.report.claims.length} claim(s) from the capture: intact.`, 'ok');
          $('#protocolActionOut').innerHTML =
            `<p class="muted small">${esc(report.bundle_path)}: ${report.report.claims.map(esc).join(', ')} · `
            + `${report.report.frames} frame(s), ${report.report.events} event(s) recomputed.</p>`;
        } catch (err) { toast(err.message, 'bad'); }
      };
    });
    $$('[data-submit]', out).forEach((btn) => {
      btn.onclick = () => {
        const entry = confirmations.find((c) => c.id === btn.dataset.submit);
        window.open(`${data.submission.url}?template=${encodeURIComponent(data.submission.template)}`
          + `&title=${encodeURIComponent('Protocol confirmation: ' + entry.id)}`, '_blank');
        toast('Attach the .json bundle and its .session.jsonl capture to that issue.', 'info');
      };
    });

    const keysOut = $('#protocolKeysOut');
    if (keysOut) {
      const names = Object.keys(status.trusted_keys || {});
      keysOut.innerHTML = names.length
        ? names.map((name) => `<p><code>${esc(name)}</code> · `
          + `${esc(status.trusted_keys[name])} `
          + `<button class="link-btn" data-unpin="${esc(name)}">forget</button></p>`).join('')
        : '<p>No key is pinned, so no pack can be applied on this machine. '
          + 'Pin a trusted key to receive updates.</p>';
      $$('[data-unpin]', keysOut).forEach((btn) => {
        btn.onclick = async () => {
          try {
            await api('/api/protocol-updates/unpin-key',
              { method: 'POST', body: { key_id: btn.dataset.unpin } });
            toast(`Forgot ${btn.dataset.unpin}. Packs signed by it are refused.`, 'info');
            protocol.preview = null;
            protocol.envelope = null;
            await loadCatalog();
            await refreshStatus();
            await loadProtocol();
          } catch (err) { toast(err.message, 'bad'); }
        };
      });
    }

    const revert = $('#protocolRevertBtn');
    if (revert) revert.disabled = !status.applied;
    const build = $('#confirmationBuildBtn');
    if (build) build.disabled = !canBuild || protocol.busy;
  } catch (err) {
    out.innerHTML = `<p class="muted">${esc(err.message)}</p>`;
  }
}

async function protocolCheck() {
  if (!protocol.preview) {
    const url = ($('#protocolUrl')?.value || '').trim();
    try {
      const result = await api('/api/protocol-updates/check',
        { method: 'POST', body: { url: url || undefined } });
      protocol.preview = result.preview;
      protocol.envelope = result.envelope;      // apply exactly what was shown
      $('#protocolActionOut').innerHTML = protocolPreviewHtml(result);
      if (!result.preview.already_applied) {
        const apply = $('#protocolApplyBtn');
        if (apply) apply.disabled = false;
      }
      toast('Pack verified against a pinned key. Read what it changes, then apply.', 'ok');
    } catch (err) {
      protocol.preview = null;
      protocol.envelope = null;
      $('#protocolActionOut').innerHTML = `<p class="muted">${esc(err.message)}</p>`;
      toast(err.message, 'bad');
    }
    return;
  }
  try {
    const result = await api('/api/protocol-updates/apply', {
      method: 'POST',
      body: { expected_sha256: protocol.preview.sha256, envelope: protocol.envelope },
    });
    toast(`Applied ${result.pack.id}: ${result.changes.length} promotion(s).`, 'ok');
    protocol.preview = null;
    protocol.envelope = null;
    $('#protocolActionOut').innerHTML = '';
    await loadCatalog();
    await refreshStatus();
    await loadProtocol();
  } catch (err) {
    toast(err.message, 'bad');
    protocol.preview = null;
    protocol.envelope = null;
    $('#protocolActionOut').innerHTML = `<p class="muted">${esc(err.message)}</p>`;
  }
}

function protocolPreviewHtml(result) {
  const preview = result.preview;
  if (preview.already_applied) {
    return `<div class="gate-card ok"><h4>Already applied</h4>
      <p class="small">Pack <code>${esc(preview.pack.id)}</code> is what this install is running.</p></div>`;
  }
  return `<div class="gate-card ok">
    <h4>Reviewed pack ${esc(preview.pack.id)} — not applied yet</h4>
    <p class="small">Signed by <code>${esc(preview.key_id)}</code>, reviewer
    <b>${esc(preview.pack.reviewer || '(unnamed)')}</b>, valid until
    ${esc(preview.pack.expires_at)}, payload <code>${esc(preview.sha256.slice(0, 16))}…</code></p>
    <p class="small">${esc(preview.message)}</p>
    <ul class="small">${preview.changes.map((change) =>
      `<li><code>${esc(change.ecu)}</code> ${esc(change.claim)} from
      ${esc(change.confirmations)} confirmation(s): ${change.effects.map(esc).join(', ')}</li>`).join('')}</ul>
    <button class="btn primary" id="protocolApplyBtn" ${preview.already_applied ? 'disabled' : ''}>
      Apply exactly this pack (${esc(preview.sha256.slice(0, 12))}…)</button>
  </div>`;
}

async function buildConfirmation() {
  protocol.busy = true;
  $('#confirmationBuildBtn').disabled = true;
  try {
    const result = await api('/api/confirmations/build', {
      method: 'POST',
      body: { include_fitment: Boolean($('#confirmationNoteChk')?.checked) },
    });
    const claims = Object.keys(result.bundle.claims);
    $('#protocolActionOut').innerHTML = `<div class="gate-card ok">
      <h4>Confirmation ${esc(result.bundle.id)} frozen</h4>
      <p class="small">Claims: ${claims.map((c) => `<code>${esc(c)}</code>`).join(', ') || 'none'} ·
      ${esc(result.bundle.session.frames)} frame(s) · capture
      <code>${esc(result.bundle.session.capture_sha256.slice(0, 16))}…</code></p>
      <p class="small">${esc(result.stored.bundle_path)}<br>${esc(result.stored.capture_path)}</p>
      <p class="small">${esc(result.note)}</p>
      <p><a href="${esc(result.submission.url)}" target="_blank" rel="noopener">Open the pre-filled submission issue</a></p>
      </div>`;
    toast('Confirmation written to disk. Attach both files to the issue.', 'ok');
    await loadProtocol();
  } catch (err) {
    $('#protocolActionOut').innerHTML = `<p class="muted">${esc(err.message)}</p>`;
    toast(err.message, 'bad');
    protocol.busy = false;
    $('#confirmationBuildBtn').disabled = false;
    return;
  }
  protocol.busy = false;
}

async function pinProtocolKey() {
  const id = ($('#protocolKeyId')?.value || '').trim();
  const hex = ($('#protocolKeyHex')?.value || '').trim().toLowerCase();
  const out = $('#protocolActionOut');
  if (!id) return toast('Give the key a name you will recognise (e.g. release).', 'bad');
  if (!/^[0-9a-f]{64}$/.test(hex)) {
    return toast('A public key is 64 hexadecimal characters, pasted from a source you trust.', 'bad');
  }
  const already = Object.keys(protocol.state?.status?.trusted_keys || {}).includes(id);
  if (already) {
    return toast(`${id} is already pinned. Forget it first if you mean to replace it, `
      + 'so the change is two visible steps rather than one silent overwrite.', 'bad');
  }
  try {
    const result = await api('/api/protocol-updates/pin-key',
      { method: 'POST', body: { key_id: id, public_key: hex } });
    out.innerHTML = `<div class="gate-card ok"><h4>Pinned <code>${esc(result.pinned)}</code></h4>
      <p class="small">A pack signed by this key can now be checked and applied. Nothing is
      applied yet. Automatic checks use only a pinned key: a pin is a file you can read and a
      key you can forget again.</p></div>`;
    if ($('#protocolKeyHex')) $('#protocolKeyHex').value = '';
    toast('Key pinned. Check a pack to preview exactly what it would change.', 'ok');
    await loadCatalog();
    await refreshStatus();
    await loadProtocol();
  } catch (err) {
    out.innerHTML = `<p class="muted">${esc(err.message)}</p>`;
    toast(err.message, 'bad');
  }
}

$('#protocolRefreshBtn')?.addEventListener('click', () => loadProtocol());
$('#protocolPinBtn')?.addEventListener('click', () => pinProtocolKey());
$('#protocolCheckBtn')?.addEventListener('click', () => protocolCheck());
$('#confirmationBuildBtn')?.addEventListener('click', () => buildConfirmation());
$('#protocolRevertBtn')?.addEventListener('click', async () => {
  try {
    const result = await api('/api/protocol-updates/revert', { method: 'POST', body: {} });
    toast(result.reverted ? 'Back to the shipped catalog.' : result.reason, 'ok');
    protocol.preview = null;
    protocol.envelope = null;
    $('#protocolActionOut').innerHTML = '';
    await loadCatalog();
    await refreshStatus();
    await loadProtocol();
  } catch (err) { toast(err.message, 'bad'); }
});

/* --------------------------------------------------------------- firmware */
/* ECU memory: adapter pre-flight, backup, validation and the write opt-in.
 * Reads take twenty minutes or more, so they run as a server-side job and
 * this view polls for progress rather than holding a request open. */

const fw = { caps: null, job: null, timer: null, lastImage: null, baseMap: null, acknowledgement: '' };

function renderMemoryCapabilities(data) {
  fw.caps = data;
  const c = data.capabilities;
  const yesno = (v) => (v ? '<b class="ok">yes</b>' : '<b class="bad">no</b>');
  const rows = [
    ['ECU', `${esc(c.family)} <span class="muted">(${esc(c.ecu)})</span>`],
    ['Protocol', `<code>${esc(c.protocol)}</code>`],
    ['Read supported', c.research_read_only ? (c.ecu === 'honda_pgmfi_flash_research' ? '<b class="warn">experimental: 60 source-derived Honda candidates only</b>' : '<b class="warn">experimental MGZ-A03/C02/C03/D02 only</b>') : c.partial_read_note ? '<b class="warn">experimental partial read</b>' : yesno(c.read_supported)],
    ['Write supported', c.simulated
      ? (c.write_supported ? '<b class="ok">yes <span class="muted">(sim&nbsp;)</span></b>' : yesno(false))
      : yesno(c.write_supported)],
    ['SecurityAccess', !c.read_supported ? 'unknown — no memory reader implemented' : c.research_read_only ? 'fixed source exchange; unverified on hardware' : c.security_required
      ? (c.security_available
        ? '<b class="ok">required, provider available</b>'
        : '<b class="bad">required, no key provider</b>')
      : 'not required by the implemented reader'],
  ];
  if (c.estimated_read_minutes) {
    rows.push(['Estimated read', `about ${c.estimated_read_minutes} minutes`]);
  }
  if (!c.read_supported) rows.push(['Why memory read is unavailable', esc(c.read_blocked_reason || 'No ECU memory reader is implemented for this profile.')]);
  if (c.ecu === 'harley_delphi_can_uds') rows.push(['Separate experimental tool', 'Tools → Harley Delphi CAN live memory: source-scoped read and reviewed tune write using a user-supplied authorized capture. Authentication sends an opaque download; synthetic-tested only.']);
  if (c.write_blocked_reason) rows.push(['Why not writable', esc(c.write_blocked_reason)]);
  if (c.hardware_note) rows.push(['Hardware notes', esc(c.hardware_note)]);
  if (c.fresh_pre_write_identity_required) rows.push(['Final identity check', 'Fresh 5AM hardware/software identifiers must match the identified session before programming. Missing or changed identifiers revoke the old backup authorization; identical identifiers do not prove a unique physical ECU.']);
  if (c.fresh_pre_write_voltage_required) rows.push(['Final power check', 'A fresh 5AM battery-voltage reply must meet the configured minimum before entering programming. Failed, malformed or low-voltage replies refuse the write; a prior dashboard reading is insufficient.']);
  if (c.fresh_pre_write_rpm_required) rows.push(['Final engine-state check', 'A fresh 5AM RPM reply must be exactly zero immediately before entering the programming session. Failed or malformed replies refuse the write; cached stopped state is insufficient.']);
  if (c.partial_read_note) rows.push(['Partial read warning', esc(c.partial_read_note)]);

  $('#memCaps').innerHTML = rows
    .map(([k, v], i) => `<div${i >= 5 ? ' class="full"' : ''}>`
      + `<span>${k}</span><b>${v}</b></div>`)
    .join('');

  const simBody = (c.simulation_note || '').replace(/^Simulated ECU:\s*/, '');
  $('#memCapsNote').innerHTML = simBody
    ? `<p class="tip"><b>Simulated ECU.</b> ${esc(simBody.charAt(0).toUpperCase() + simBody.slice(1))}</p>`
    : '';

  // Demo-only: fixture files that exist to be refused. The hosted demo puts
  // an image from the wrong hardware family on the virtual bench so the
  // brick-prevention gate can be watched at work; the local workstation
  // never sends this key.
  const hazards = data.demo_images || [];
  if (hazards.length) {
    $('#memCapsNote').innerHTML += hazards.map((h) => `
      <p class="tip"><b>Watch the hardware-family gate refuse a file.</b>
        ${esc(h.note)}<br>Path: <code>${esc(h.path)}</code></p>`).join('');
  }

  const select = $('#memRegion');
  select.innerHTML = Object.entries(c.regions).map(([name, r]) => {
    const size = c.ecu === 'honda_pgmfi_flash_research' ? '48 KiB–1 MiB candidate by ECM ID' : r.size ? `${(r.size / 1024).toFixed(0)} KiB` : 'geometry unknown';
    return `<option value="${esc(name)}">${esc(name)} — ${size}</option>`;
  }).join('');

  const canRead = c.read_supported;
  const sourceAuthorization = c.source_write_authorization || {};
  const writerUnlocked = Boolean(c.unverified_hardware_writer_unlocked || sourceAuthorization.enabled);
  $('#backupBtn').disabled = !canRead || c.research_read_only || (!!c.partial_read_note && !writerUnlocked);
  $('#readBtn').disabled = !canRead;
  const showExtra5am = c.ecu === '5am' && !c.simulated && !!c.partial_read_note;
  $('#extra5amReadOption').classList.toggle('hidden', !showExtra5am);
  if (!showExtra5am) $('#extra5amRead').checked = false;
  $('#validateBtn').disabled = false;

  // Implemented hardware writer unlock gate & external verified backup attestation
  const previousWriterAck = fw.writerAck;
  fw.useSourceWriter = !c.simulated && Boolean(sourceAuthorization.eligible);
  fw.writerAck = fw.useSourceWriter ? c.source_writer_acknowledgement
    : (c.unverified_writer_acknowledgement || 'I have an external recovery plan and accept unverified ECU write risk');
  if (previousWriterAck !== fw.writerAck && $('#writerAckCheck')) $('#writerAckCheck').checked = false;
  fw.externalBackupAck = c.external_backup_acknowledgement
    || 'I confirm this file is a verified full backup from this exact ECU';
  if ($('#writerAckText')) $('#writerAckText').textContent = fw.writerAck;
  if ($('#externalBackupAckText')) $('#externalBackupAckText').textContent = fw.externalBackupAck;
  if ($('#externalBackupAttestBtn')) {
    $('#externalBackupAttestBtn').disabled = Boolean(c.research_read_only);
  }
  const writerDetails = $('#writerUnlockDetails');
  if (writerDetails) {
    const badge = $('#writerUnlockBadge');
    const unlockBtn = $('#unlockWriterBtn');
    const lockBtn = $('#lockWriterBtn');
    const statusOut = $('#writerUnlockOut');
    const isUnlocked = Boolean(c.unverified_hardware_writes_enabled || sourceAuthorization.enabled);
    if (badge) {
      badge.textContent = c.simulated
        ? (isUnlocked ? 'Unlocked (sim)' : 'Simulated ECU')
        : (isUnlocked ? 'Unlocked' : (c.implemented_writer_available ? 'Locked · available' : 'N/A'));
      badge.className = `pill ${isUnlocked ? 'warn' : 'ghost'}`;
    }
    if (unlockBtn) { unlockBtn.disabled = isUnlocked || !c.implemented_writer_available; unlockBtn.textContent = fw.useSourceWriter ? 'Authorize documented source path' : 'Unlock hardware writer'; }
    if (lockBtn) lockBtn.disabled = !isUnlocked;
    if (!c.write_supported && c.implemented_writer_available) {
      writerDetails.open = true;
    }
    if (statusOut) {
      statusOut.textContent = fw.useSourceWriter
        ? `${sourceAuthorization.enabled ? 'Authorized' : 'Eligible'} · documented-source 5AM flash path. GuzziOnBoard bench testing is not a prerequisite. Engine stopped, compatible image, backup, programming enable and one-use token are still required. Default physical readback is partial and cannot certify a complete write. Source: ${sourceAuthorization.source}`
        : isUnlocked
        ? `Implemented hardware writer unlocked for regions: ${(c.implemented_writer_regions || []).join(', ') || 'flash'}. Verified backup and safety token still required.`
        : (c.implemented_writer_available
          ? `Implemented protocol writer available for regions: ${(c.implemented_writer_regions || []).join(', ')}. Currently gated behind explicit operator unlock.`
          : 'No unverified physical writer protocol applies to the connected ECU.');
    }
  }

  // An interrupted write is the single most important thing to surface.
  const pending = Object.entries(data.checkpoints || {})
    .filter(([, v]) => v).map(([region, v]) => `
      <div class="gate-card bad">
        <h4>Unfinished write on ${esc(region)} — phase “${esc(v.phase)}”</h4>
        <ul>${(v.recovery || []).map((l) => `<li>${esc(l)}</li>`).join('')}</ul>
        ${v.backup ? `<p class="small">Backup: <code>${esc(v.backup)}</code></p>` : ''}
        ${v.verification?.readback_path ? `<p class="small">Readback evidence: <code>${esc(v.verification.readback_path)}</code> · sha256 <code>${esc(v.verification.readback_sha256 || '')}</code></p>` : ''}
        ${(v.verification?.incomplete_reasons || []).length ? `<p class="small">Acquisition limits: ${v.verification.incomplete_reasons.map(esc).join('; ')}</p>` : ''}
      </div>`);
  $('#checkpointOut').innerHTML = pending.join('');

  fw.acknowledgement = data.acknowledgement || '';
  renderBaseMap(data.base_map, canRead && !c.research_read_only && (!c.partial_read_note || writerUnlocked));
  renderWriteGate();
}

/* The base map: the one file that makes a write reversible. The panel is
 * deliberately loud when it is missing, because the moment to discover
 * there is no way back is not after the flash. */
function renderBaseMap(status, canRead) {
  fw.baseMap = status || null;
  const box = $('#baseMapOut');
  const saveBtn = $('#baseMapSaveBtn');
  const fileBtn = $('#baseMapFileBtn');
  const restoreBtn = $('#baseMapRestoreBtn');
  if (!box) return;
  if (!status) {
    box.innerHTML = '<p class="muted">Connect to an ECU first.</p>';
    [saveBtn, fileBtn, restoreBtn].forEach((b) => { if (b) b.disabled = true; });
    return;
  }
  if (saveBtn) {
    saveBtn.disabled = !canRead;
    saveBtn.textContent = status.intact
      ? 'Take another verified backup' : 'Save base map now';
  }
  if (fileBtn) fileBtn.disabled = Boolean(fw.caps?.capabilities?.research_read_only);
  if (restoreBtn) restoreBtn.disabled = !status.intact;

  if (status.intact) {
    const points = (status.restore_points || []).length;
    box.innerHTML = `<div class="gate-card ok">
      <h4>Base map on file for ${esc(status.ecu_family || status.ecu_id || 'this ECU')}</h4>
      <p class="small">Saved ${esc(status.saved_at_text || '')} ·
        ${(status.bytes || 0).toLocaleString()} bytes ·
        sha256 ${esc(String(status.sha256 || '').slice(0, 32))}…</p>
      <p class="small"><code>${esc(status.path || '')}</code></p>
      <p class="small">${points
        ? `${points} additional restore point(s) kept alongside it.`
        : 'This is the only copy of the original calibration — keep a backup of the vault directory too.'}</p>
    </div>`;
  } else {
    box.innerHTML = `<div class="gate-card bad">
      <h4>No base map — writing is refused</h4>
      <p class="small">${esc(status.reason || 'none saved for this ECU')}</p>
      <p class="small">A verified backup saves one automatically: it reads the region twice,
        compares both copies and files the result as a restore candidate. Matching reads alone do not prove that an image is complete or restorable.</p>
    </div>`;
  }
}

// Compare locally and independently of the ECU session or write gates.
// Equal files are not automatically promoted to verified backups.
let memoryCompareGeneration = 0;
for (const input of [$('#memoryCompareFirst'), $('#memoryCompareSecond')]) {
  input.onchange = () => { memoryCompareGeneration++; $('#memoryCompareOut').textContent = ''; };
}
$('#memoryCompareBtn').onclick = async () => {
  const generation = ++memoryCompareGeneration;
  const first = $('#memoryCompareFirst').files[0];
  const second = $('#memoryCompareSecond').files[0];
  const out = $('#memoryCompareOut');
  if (!first || !second) {
    out.textContent = 'Choose two image files to compare.';
    return;
  }
  const limit = 16 * 1024 * 1024;
  if (!first.size || !second.size || first.size > limit || second.size > limit) {
    out.textContent = 'Both files must be non-empty and no larger than 16 MiB.';
    return;
  }
  out.textContent = 'Comparing locally…';
  try {
    const [a, b] = await Promise.all([first.arrayBuffer(), second.arrayBuffer()]);
    if (generation !== memoryCompareGeneration) return;
    const x = new Uint8Array(a), y = new Uint8Array(b);
    let changed = 0, firstDiff = -1;
    for (let i = 0; i < Math.min(x.length, y.length); i++) {
      if (x[i] !== y[i]) { changed++; if (firstDiff < 0) firstDiff = i; }
    }
    const extra = Math.abs(x.length - y.length);
    const identical = !changed && !extra;
    if (firstDiff < 0 && extra) firstDiff = Math.min(x.length, y.length);
    out.innerHTML = `<div class="gate-card ${identical ? 'warn' : 'bad'}">
      <h4>${identical ? 'Byte-for-byte identical' : 'Files differ'}</h4>
      <p class="small">${esc(first.name)}: ${x.length.toLocaleString()} bytes · ${esc(second.name)}: ${y.length.toLocaleString()} bytes</p>
      ${identical ? '' : `<p class="small">${changed.toLocaleString()} differing bytes in shared range; ${extra.toLocaleString()} extra bytes; first difference at 0x${firstDiff.toString(16).toUpperCase()}.</p>`}
      <p class="small">Matching files do not prove independent reads, ECU identity, completeness or restoreability. This comparison does not create a verified backup or enable writing.</p>
    </div>`;
  } catch (error) {
    if (generation === memoryCompareGeneration) out.textContent = `Could not read the selected files: ${error.message}`;
  }
};

async function refreshBaseMap() {
  try {
    const region = $('#memRegion').value || 'flash';
    const data = await api(`/api/memory/basemap?region=${encodeURIComponent(region)}`);
    renderBaseMap(data.base_map, !$('#backupBtn').disabled);
    renderWriteGate();
    return data;
  } catch (err) {
    toast(err.message, 'bad');
    return null;
  }
}

function renderMemoryProgress(job) {
  fw.job = job;
  const box = $('#memProgress');
  const running = job && job.running;
  box.classList.toggle('hidden', !running && job?.state !== 'running');

  if (job?.progress) {
    const p = job.progress;
    $('#memBar').style.width = `${(p.fraction * 100).toFixed(1)}%`;
    const eta = p.eta_s > 60
      ? `${Math.round(p.eta_s / 60)} min left`
      : `${Math.round(p.eta_s)} s left`;
    $('#memProgressText').textContent =
      `${p.phase}: ${p.done.toLocaleString()} / ${p.total.toLocaleString()} bytes `
      + `(${(p.fraction * 100).toFixed(1)}%) — ${eta} — ${p.message}`;
  }

  if (job?.state === 'failed') {
    $('#memResult').innerHTML =
      `<div class="gate-card bad"><h4>${esc(job.name)} failed</h4><p>${esc(job.error)}</p></div>`;
    stopMemoryPoll();
  } else if (job?.state === 'done') {
    const r = job.result || {};
    const d = r.describe || {};
    $('#memResult').innerHTML = `
      <div class="gate-card ok">
        <h4>${esc(job.name)} complete</h4>
        ${r.research_only ? '<p><b>Experimental research file — not a verified backup or flash-ready image.</b></p>' : ''}
        ${d.meta?.note ? `<p>${esc(d.meta.note)}</p>` : ''}
        ${d.identity?.['ECM ID candidate'] ? `<p>ECM ID candidate: <code>${esc(d.identity['ECM ID candidate'])}</code> · part candidate: <code>${esc(d.identity['Source part candidate'] || 'unknown')}</code></p>` : ''}
        ${d.identity?.['Source ID conflict'] ? `<p><b>Source conflict:</b> ${esc(d.identity['Source ID conflict'])}</p>` : ''}
        ${d.meta?.source_id_table_status ? `<p class="small">${esc(d.meta.source_id_table_status)} · ${esc(d.meta.id_offset_basis || '')}</p>` : ''}
        ${r.verification
          ? `<p>Write readback: <b>${r.verified ? 'matched target' : 'not verified'}</b>.</p>
             <p class="small">Readback evidence: <code>${esc(r.verification.readback_path || '')}</code></p>
             <p class="small">Flash persistence after power cycling was not verified.</p>`
          : r.verified !== undefined
            ? `<p>Two reads compared: <b>${r.verified ? 'identical' : 'DIFFERENT'}</b>
               (${r.attempts} attempts)</p>` : ''}
        ${r.path ? `<p>Saved to <code>${esc(r.path)}</code></p>` : ''}
        ${d.checksums ? `<p class="small">${d.checksums.length.toLocaleString()} bytes ·
          sum16 0x${d.checksums.sum16.toString(16).toUpperCase()} ·
          sha256 ${esc(d.checksums.sha256.slice(0, 32))}…</p>` : ''}
        ${d.hardware_strings?.length
          ? `<p class="small">Hardware strings: ${d.hardware_strings.map(esc).join(', ')}</p>` : ''}
      </div>`;
    if (r.path) $('#imagePath').value = r.path;
    stopMemoryPoll();
    loadMemory();
    if (r.research_only && r.path && d.meta?.protocol === 'honda-source-id-research') {
      openHondaResearchMap(r.path, d.identity?.['Source part candidate']);
    } else if (r.research_only && r.path && d.ecu_id === '5am') {
      open5amResearchMap(r.path, d.meta?.extra_blocks_attempted === true);
    }
  }
}

function open5amResearchMap(path, extraBlocks) {
  const notice = $('#iaw5amHandoff');
  if (maps.changes.size) {
    notice.innerHTML = '<div class="gate-card warn">5AM research read saved, but existing staged edits were preserved. Finish or clear them before opening the new image.</div>';
    return;
  }
  invalidateLogAnalysis();
  maps.render = null; maps.selection.clear(); maps.selectionAnchor = null;
  maps.undo = []; maps.redo = []; maps.preview = null;
  invalidateResearchPreview();
  $('#mapsImagePath').value = path;
  $('#mapsAddressBase').value = '0x4000';
  $('#mapsOut').innerHTML = '<p class="muted small">Choose and render a matching XDF for the saved research image.</p>';
  notice.innerHTML = `<div class="gate-card warn"><h4>5AM single-read research image</h4><p>${extraBlocks ? 'Blocks 2–5 were attempted but their association and contents are unverified.' : 'Blocks 2–5 are FF placeholders, not read.'} The read is not a verified backup or flash-ready image. Choose a matching XDF and verify its fitment and address base. No 5AM physical write is enabled.</p></div>`;
  syncMapEditorButtons(); renderMapBuildState();
}

async function openHondaResearchMap(path, part) {
  const candidates = {
    '38770-MGE-773': 'HONDA_VFR1200F_MGE_773.xdf',
    '38770-MGE-701': 'HONDA_VFR1200F_MGE_701.xdf',
    '38770-MGE-D41': 'HONDA_VFR1200F_MGE_D41.xdf',
    '38770-MEL-D21': '38770-MEL.xdf', '38770-MEL-F21': '38770-MEL.xdf',
    '38770-MEL-A21': '38770-MEL.xdf', '38770-MEL-A22': '38770-MEL.xdf', '38770-MEL-L22': '38770-MEL.xdf',
    '38770-MGZ-A03': '38770-MGZ.xdf', '38770-MGZ-C02': '38770-MGZ.xdf',
    '38770-MGZ-C03': '38770-MGZ.xdf', '38770-MGZ-D02': '38770-MGZ.xdf',
    '38770-MJW-AQ1': '38770-MJW.xdf', '38770-KYK-D12': '38770-KYK-D12.xdf',
    '38770-K0F-A01': '38770-K0F-A01.xdf', '38770-K26-911': '38770-K26-911.xdf',
    '38770-K26-B13': '38770-K26-B13.xdf', '38770-K26-C31': '38770-K26-C31.xdf',
  };
  const xdf = Object.hasOwn(candidates, part) ? candidates[part] : null;
  if (!xdf) return;
  const notice = $('#hondaVfrHandoff');
  if (maps.changes.size) {
    notice.innerHTML = '<div class="gate-card warn">New Honda research image saved, but existing staged edits were preserved. Finish or clear them before opening the new image.</div>';
    toast('Honda research image saved; existing map edits were preserved.', 'warn');
    return;
  }
  notice.innerHTML = `<div class="gate-card warn"><h4>Honda source-candidate research map · ${esc(part)}</h4><p>One read was saved and is opening for review. This is not a verified backup or flash-ready image. Neither the candidate ID nor this automatic XDF selection confirms fitment. ${part === '38770-MGE-701' ? 'The 701 XDF filename conflicts with its embedded 773 title. ' : ''}${part.startsWith('38770-MGZ-') ? 'The MGZ XDF default byte order conflicts with the A03 example; verify it before use. ' : ''}${part.startsWith('38770-K26-') ? 'The read start is inferred; verify the XDF file offset and memory layout. ' : ''}Some definitions include unsupported elements. Check all maps and scaling. No Honda write or recovery is available.</p></div>`;
  try {
    await loadXdfs();
    if (maps.changes.size) throw new Error('Existing staged edits were preserved; open the saved read after clearing them.');
    if (!maps.byFile[xdf]) throw new Error('Bundled research XDF is unavailable.');
    if ($('#xdfBrand')) $('#xdfBrand').value = '';
    if ($('#xdfOnlyFitting')) $('#xdfOnlyFitting').checked = false;
    renderXdfOptions();
    $('#xdfSelect').value = xdf;
    renderXdfFitNote();
    $('#mapsImagePath').value = path;
    $('#mapsAddressBase').value = '';
    const request = beginMapRender();
    const render = await api('/api/maps/render', { method: 'POST', body: { path, xdf, address_base: null } });
    if (!mapRenderRequestCurrent(request)) throw new Error('Map inputs changed while opening the read; render again.');
    renderMapsResult(render);
    toast('Honda research map opened from the saved read; verify definition and fitment.', 'warn');
  } catch (err) {
    notice.innerHTML += `<div class="gate-card bad">Could not open the research map: ${esc(err.message)}. The saved read is unchanged.</div>`;
  }
}

function startMemoryPoll() {
  stopMemoryPoll();
  fw.timer = setInterval(async () => {
    try { renderMemoryProgress(await api('/api/memory/progress')); } catch (_) {}
  }, 1000);
}
function stopMemoryPoll() { clearInterval(fw.timer); fw.timer = null; }

async function loadMemory() {
  if (state.connected) {
    try {
      renderMemoryCapabilities(await api('/api/memory'));
    } catch (err) {
      $('#memCaps').innerHTML = `<p class="muted">${esc(err.message)}</p>`;
    }
  } else {
    fw.caps = null;
    $('#extra5amReadOption').classList.add('hidden');
    $('#extra5amRead').checked = false;
    $('#memCaps').textContent = 'Connect to an ECU to see available memory operations.';
    $('#memCapsNote').textContent = '';
    for (const id of ['backupBtn', 'readBtn', 'validateBtn', 'baseMapSaveBtn', 'baseMapFileBtn', 'baseMapRestoreBtn', 'writeBtn', 'externalBackupAttestBtn', 'lockWriterBtn']) {
      if ($(`#${id}`)) $(`#${id}`).disabled = true;
    }
    $('#baseMapOut').textContent = 'Connect to an ECU first.';
  }
  try {
    const sec = await api('/api/security');
    const entries = Object.entries(sec.providers);
    $('#securityOut').innerHTML = entries.length
      ? entries.map(([ecu, list]) => list.map((p) => `
          <div class="gate-card ${p.verified ? 'ok' : 'warn'}">
            <h4>${esc(ecu)} — ${esc(p.name)} ${p.verified ? '' : '(unverified)'}</h4>
            <p class="small">${esc(p.note || '')}</p>
          </div>`).join('')).join('')
      : '<p class="muted">No key providers registered.</p>';
    $('#securityOut').innerHTML +=
      `<p class="muted small">Plugin directory: <code>${esc(sec.plugin_dir)}</code></p>`;
    const chk = $('#unverifiedKeysChk');
    if (chk) chk.checked = !!sec.unverified_keys_accepted;
  } catch (_) { /* not fatal */ }
}

const unverifiedKeysChk = $('#unverifiedKeysChk');
if (unverifiedKeysChk) {
  unverifiedKeysChk.onchange = async (ev) => {
    try {
      const res = await api('/api/security/unverified', {
        method: 'POST', body: { accept: ev.target.checked },
      });
      toast(
        res.allow_unverified_keys
          ? 'Unverified key providers accepted for this session (audited).'
          : 'Unverified key providers refused; verified providers only.',
        res.allow_unverified_keys ? 'warn' : 'ok');
    } catch (err) {
      ev.target.checked = !ev.target.checked;
      toast(err.message, 'bad');
    }
    loadMemory();
  };
}

async function renderWriteGate() {
  try {
    const body = { region: $('#memRegion').value || 'flash' };
    // When a candidate image is named, the gate also checks its hardware
    // family against the identified ECU - a cross-family file (an HW1xx
    // image aimed at an HW3xx ECU, say) is refused before the confirmation
    // dialog, and the write button stays disabled.
    const path = $('#imagePath').value.trim();
    if (path) body.path = path;
    const decision = await api('/api/memory/check-write', {
      method: 'POST', body,
    });
    renderGate(decision, $('#writeGate'));
    $('#writeBtn').disabled = !decision.allowed;
    $('#writeBtn').dataset.token = decision.token || '';
  } catch (err) {
    $('#writeGate').innerHTML = `<p class="muted">${esc(err.message)}</p>`;
    $('#writeBtn').disabled = true;
  }
}

$('#adapterBtn').onclick = async () => {
  const port = encodeURIComponent($('#adapterPort').value.trim());
  const data = await api(`/api/adapter?port=${port}`);
  let out = data.text;
  const driver = data.report && data.report.driver;
  if (driver && driver.hint) {
    out += `\n\n[driver · ${driver.os || 'host'}] ${driver.hint}`;
    out += driver.bundle_available
      ? `\n        mirrored bundle: ${driver.bundle_path}` : '';
  }
  $('#adapterOut').textContent = out;
  const likely = (data.ports || []).find((p) => p.likely_adapter);
  if (likely && !$('#adapterPort').value) $('#adapterPort').value = likely.device;
};

$('#j2534Btn').onclick = async () => {
  if (isHostedDemo()) {
    $('#j2534Out').textContent = 'J2534 discovery is available only in the installed workstation on Windows; the demo cannot inspect your computer.';
    return;
  }
  try {
    const result = await api('/api/adapter/j2534');
    const lines = (result.devices || []).map((device) =>
      `${device.name} · J2534 ${device.version} · ${device.registry_view_bits}-bit registry\n  DLL: ${device.library || '(not registered)'}\n  Claimed protocols: ${Object.entries(device.protocol_claims).map(([key, value]) => `${key}=${value}`).join(', ') || '(none listed)'}${device.process_matches_registry_view ? '' : '\n  Registry view differs from this process bitness; DLL compatibility is unverified.'}`);
    $('#j2534Out').textContent = [result.note, `Host process: ${result.process_bits}-bit`, ...lines,
      ...(result.errors || []).map((error) => `Scan error: ${error}`)].join('\n\n');
  } catch (error) { $('#j2534Out').textContent = `Inventory failed: ${error.message}`; }
};

$('#latencyBtn').onclick = async () => {
  const port = $('#adapterPort').value.trim();
  if (!port) return toast('Enter the adapter port first.', 'bad');
  const data = await api('/api/adapter/latency', { method: 'POST', body: { port, value: 1 } });
  if (data.ok) {
    toast(`Latency timer is now ${data.latency_ms} ms.`, 'ok');
    if (isHostedDemo()) $('#adapterBtn').click();
  } else {
    toast('Could not set it from here.', 'bad');
    $('#adapterOut').textContent = data.instructions;
  }
};

$('#backupBtn').onclick = async () => {
  const region = $('#memRegion').value;
  if (!(await prepareEngineState('off', `Prepare to back up the ECU ${region}.`))) return;
  const minutes = fw.caps?.capabilities?.estimated_read_minutes;
  const ready = await confirmDialog(
    isHostedDemo() ? 'Simulate a verified backup' : 'Keep power stable for the whole backup',
    isHostedDemo()
      ? guideBody(
          'The demo will read its synthetic image twice and compare both copies.',
          [
            'The virtual connector and power supply are already attached.',
            'The twenty-minute operation is compressed to a few seconds.',
            'Both copies and their hashes are still checked by the normal workflow.',
          ],
          'No motorcycle, cable, or local file is involved.',
        )
      : guideBody(
          'The workstation reads the region twice and accepts the backup only if both copies match.',
          [
            'Connect an appropriate motorcycle battery charger or stable bench supply.',
            'Disable laptop sleep and connect laptop power.',
            'Leave the ignition key ON, engine stopped, and kill switch in RUN.',
            `Allow ${minutes ? `about ${minutes * 2} minutes` : 'plenty of time'}; do not touch the cable or key.`,
          ],
          'Interrupting a read does not erase the ECU, but the resulting file will not be accepted as a verified backup.',
        ),
    'Start verified backup',
    { tone: 'primary' },
  );
  if (!ready) return;
  const caps = fw.caps?.capabilities || {};
  const physical5amFull = caps.ecu === '5am' && !caps.simulated && Boolean(caps.unverified_hardware_writer_unlocked);
  $('#memResult').innerHTML = '';
  try {
    await api('/api/memory/backup', {
      method: 'POST',
      body: {
        region,
        ...(physical5amFull ? {
          attempt_5am_skipped_blocks: true,
          confirm_experimental_backup: true,
        } : {}),
      },
    });
    startMemoryPoll();
  } catch (err) { toast(err.message, 'bad'); }
};

/* "Save base map now" is the same verified backup as above — one button,
 * no separate concept to learn, because the easiest path has to be the
 * safe one. */
$('#baseMapSaveBtn').onclick = () => $('#backupBtn').click();

$('#baseMapFileBtn').onclick = async () => {
  const path = $('#baseMapPath').value.trim();
  if (!path) return toast('Give the path of a verified image first.', 'bad');
  const region = $('#memRegion').value || 'flash';
  const existing = fw.baseMap && fw.baseMap.intact;
  if (existing) {
    const replace = await confirmDialog(
      'Replace the base map?',
      guideBody(
        'This ECU already has a base map: the first verified image taken from it.',
        [
          'The current base map is kept as a restore point — nothing is deleted.',
          'Only replace it if you are certain the new file is the original calibration.',
          `Current: ${fw.baseMap.path}`,
        ],
        'If in doubt, cancel: the existing base map is already a guaranteed way back.',
      ),
      'Replace base map',
      { tone: 'danger' },
    );
    if (!replace) return;
  }
  try {
    await api('/api/memory/basemap', {
      method: 'POST', body: { path, region, replace: !!existing },
    });
    $('#baseMapPath').value = '';
    toast('Base map filed.', 'ok');
    refreshBaseMap();
  } catch (err) { toast(err.message, 'bad'); }
};

$('#baseMapRestoreBtn').onclick = async () => {
  const region = $('#memRegion').value || 'flash';
  try {
    const data = await api('/api/memory/basemap/restore', {
      method: 'POST', body: { region },
    });
    const plan = data.restore || {};
    $('#baseMapRestoreOut').innerHTML = `<div class="gate-card warn">
      <h4>Restoring the base map</h4>
      <ol>${(plan.steps || []).map((s) => `<li>${esc(s)}</li>`).join('')}</ol>
      <p class="small">The image path has been put in the validate and write fields.
        Restoring is an ordinary write: it goes through the same gate, the same
        acknowledgement and the same validation as any other image.</p>
    </div>`;
    if (plan.path) {
      $('#imagePath').value = plan.path;
      renderWriteGate();
    }
  } catch (err) { toast(err.message, 'bad'); }
};

$('#readBtn').onclick = async () => {
  if (!(await prepareEngineState('off', 'Prepare for a single ECU memory read.'))) return;
  const research = Boolean(fw.caps?.capabilities?.research_read_only);
  const genericHondaRead = fw.caps?.capabilities?.ecu === 'honda_pgmfi_flash_research';
  if (research && !(await confirmDialog(genericHondaRead ? 'Experimental Honda source-ID research read' : 'Experimental MGZ research read',
    `This synthetic-tested implementation sends a fixed security exchange and reads only if the live ECM ID matches ${genericHondaRead ? 'one of 60 source-derived ID candidates' : 'the source-reported MGZ-A03, C02, C03 or D02'}. It has not been tested on a physical ECU; security may be rejected or cause a lockout. ${genericHondaRead ? 'Example- or model-sized bounds and read start addresses are assumptions, including nonzero starts for MSX IDs. Eleven IDs come from named examples, two entries lack independently checked examples, and one family-inferred entry conflicts with its named file. Other source associations are commented or conflicting. A 1 MiB attempt may take a long time; session logs can contain image data. ' : 'The sample-sized read assumes a zero start address. '}No write is sent. Keep power stable and the engine stopped. A returned file is not a verified backup or flash-ready image.`,
    'I understand — attempt the research read', { tone: 'danger' }))) return;
  const physical5am = fw.caps?.capabilities?.ecu === '5am' && !!fw.caps?.capabilities?.partial_read_note;
  const extra5am = physical5am && $('#extra5amRead').checked;
  if (physical5am && !(await confirmDialog(extra5am ? 'Experimental 5AM extra-block read' : 'Experimental 5AM research read',
    `The read uses the source-derived SecurityAccess key; GuzziOnBoard has not tested it on hardware and a rejected key can lock out security access. ${extra5am ? 'The reference reader skips blocks 2–5; a later source describes them as unserved. This attempt applies its read commands to those blocks; support and block association are unknown. A rejection or bad response aborts the entire read.' : 'Blocks 2–5 are FF placeholders, not captured contents.'} This implementation is synthetic-tested only. No firmware write is sent. Keep power stable and the engine stopped. Any result is research-only, not a verified backup or a flash-ready image.`,
    'I understand — attempt the read', { tone: 'danger' }))) return;
  $('#memResult').innerHTML = '';
  try {
    await api('/api/memory/read', { method: 'POST', body: { region: $('#memRegion').value, confirm_research_read: research || extra5am, ...(physical5am ? {confirm_5am_read_key: true} : {}), ...(extra5am ? {attempt_5am_skipped_blocks: true} : {}) } });
    startMemoryPoll();
  } catch (err) { toast(err.message, 'bad'); }
};

$('#validateBtn').onclick = async () => {
  const path = $('#imagePath').value.trim();
  if (!path) return toast('Give the path of an image file.', 'bad');
  const result = await api('/api/memory/validate', {
    method: 'POST', body: { path, region: $('#memRegion').value },
  });
  const level = { ok: 'ok', warn: 'warn', fatal: 'bad' };
  $('#validateOut').innerHTML = `
    <div class="gate-card ${result.ok ? 'ok' : 'bad'}">
      <h4>${result.ok ? 'Image passes validation' : 'Image REJECTED'}</h4>
    </div>`
    + result.findings.map((f) => `
      <div class="gate-card ${level[f.level]}">
        <h4>${esc(f.check)}</h4><p class="small">${esc(f.detail)}</p>
      </div>`).join('');
};

$('#enableProgBtn').onclick = async () => {
  if (!$('#ackCheck').checked) {
    return toast('Review and accept the programming risk before enabling writes.', 'bad');
  }
  try {
    const keyChk = $('#unverifiedKeysChk');
    await api('/api/programming/enable', {
      method: 'POST',
      body: {
        acknowledgement: fw.acknowledgement,
        allow_unverified_keys: !!(keyChk && keyChk.checked),
        allow_unverified_hardware_writes: Boolean(fw.caps?.capabilities?.unverified_hardware_writes_enabled),
      },
    });
    toast('Programming enabled for this session.', 'warn');
  } catch (err) { toast(err.message, 'bad'); }
  loadMemory();
};

if ($('#unlockWriterBtn')) {
  $('#unlockWriterBtn').onclick = async () => {
    if (!$('#writerAckCheck')?.checked) {
      return toast('Check the external recovery plan acknowledgement before unlocking the hardware writer.', 'bad');
    }
    try {
      const keyChk = $('#unverifiedKeysChk');
      await api('/api/programming/unlock-writer', {
        method: 'POST',
        body: {
          basis: fw.useSourceWriter ? 'documented-source' : 'unverified',
          region: 'flash',
          acknowledgement: fw.writerAck || 'I have an external recovery plan and accept unverified ECU write risk',
          allow_unverified_keys: Boolean(keyChk?.checked),
        },
      });
      toast(fw.useSourceWriter ? 'Documented source path authorized for this session; not a bench-tested claim.' : 'Implemented hardware writer unlocked for this session (audited).', 'warn');
      await loadMemory();
    } catch (err) { toast(err.message, 'bad'); }
  };
}

if ($('#lockWriterBtn')) {
  $('#lockWriterBtn').onclick = async () => {
    try {
      await api('/api/programming/lock-writer', { method: 'POST', body: {} });
      if ($('#writerAckCheck')) $('#writerAckCheck').checked = false;
      toast('Implemented hardware writer locked.', 'ok');
      await loadMemory();
    } catch (err) { toast(err.message, 'bad'); }
  };
}

if ($('#externalBackupAttestBtn')) {
  $('#externalBackupAttestBtn').onclick = async () => {
    const path = $('#externalBackupPath')?.value.trim() || '';
    if (!path) return toast('Enter the path to your verified external full backup file.', 'bad');
    if (!$('#externalBackupAckCheck')?.checked) {
      return toast('Confirm that this file is a verified full backup from this exact ECU.', 'bad');
    }
    const region = $('#memRegion')?.value || 'flash';
    const note = $('#externalBackupNote')?.value.trim() || '';
    try {
      const res = await api('/api/memory/attest-backup', {
        method: 'POST',
        body: {
          path,
          region,
          save_base_map: true,
          note,
          acknowledgement: fw.externalBackupAck || 'I confirm this file is a verified full backup from this exact ECU',
        },
      });
      if ($('#externalBackupOut')) {
        $('#externalBackupOut').innerHTML = `<div class="gate-card ok">
          <h4>External backup attested &amp; verified</h4>
          <p class="small">Saved to <code>${esc(res.path || '')}</code> (${Number(res.bytes || 0).toLocaleString()} bytes${res.sliced_from_full_dump ? ' · 304 KiB flash extracted from 320 KiB full dump' : ''})</p>
          <p class="small">SHA-256: <code>${esc(String(res.sha256 || '').slice(0, 32))}…</code></p>
        </div>`;
      }
      toast('External backup attested and filed as verified backup + base map.', 'ok');
      await loadMemory();
    } catch (err) {
      if ($('#externalBackupOut')) {
        $('#externalBackupOut').innerHTML = `<div class="gate-card bad"><h4>Backup attestation refused</h4><p class="small">${esc(err.message)}</p></div>`;
      }
      toast(err.message, 'bad');
    }
  };
}

$('#disableProgBtn').onclick = async () => {
  await api('/api/programming/disable', { method: 'POST', body: {} });
  toast('Programming disabled.', 'ok');
  loadMemory();
};

$('#writeBtn').onclick = async () => {
  const path = $('#imagePath').value.trim();
  if (!path) return toast('Validate an image first.', 'bad');
  if (!(await prepareEngineState('off', 'Prepare for ECU programming.'))) return;
  const ready = await confirmDialog(
    isHostedDemo() ? 'Simulate erase, write, and verification' : 'Final programming check',
    isHostedDemo()
      ? guideBody(
          'This rewrites only the synthetic ECU image in this browser tab.',
          [
            'The verified demo backup and virtual power supply are ready.',
            'Erase, transfer, and read-back verification are time-compressed.',
            'The normal safety token and image checks still run.',
          ],
          'Nothing can be sent to a motorcycle from the hosted demo.',
        )
      : guideBody(
          'This operation erases and rewrites ECU memory.',
          [
            'Confirm the verified backup can be found and restored.',
            'The image must belong to this ECU\'s hardware family — flashing across families (HW1xx into HW3xx, or any other mix) bricks the ECU, and the gate refuses it.',
            'Connect stable battery and laptop power; disable sleep and updates.',
            'Leave the ignition key ON and the engine stopped.',
            'Do not touch the key, kill switch, cable, charger, or laptop until verification completes.',
          ],
          'A power or communication interruption can leave the motorcycle unable to start.',
          true,
        ),
    isHostedDemo() ? 'Run simulated write' : 'Erase and write ECU',
  );
  if (!ready) return;
  await renderWriteGate();
  const token = $('#writeBtn').dataset.token;
  if ($('#writeBtn').disabled || !token) {
    toast('The refreshed safety checks no longer allow this write.', 'bad');
    return;
  }
  $('#memResult').innerHTML = '';
  try {
    await api('/api/memory/write', {
      method: 'POST', body: { path, token, region: $('#memRegion').value },
    });
    startMemoryPoll();
  } catch (err) { toast(err.message, 'bad'); }
};

$('#memRegion').onchange = renderWriteGate;
$$('.nav').forEach((b) => {
  if (b.dataset.view === 'firmware') {
    const previous = b.onclick;
    b.onclick = () => { previous?.(); loadMemory(); };
  }
});

/* ------------------------------------------------------------------ maps */
/* TunerPro XDF definitions turn a raw dump into named tables. The XDFs are
 * third-party files (the GuzziDiag ones live at von-der-salierburg.de) and
 * live in ~/.guzzionboard/xdfs — nothing ships with the app. This view is
 * strictly read-only: it renders and diffs, it never writes. */

const maps = {
  xdfs: [], byFile: {}, vehicle: null, lastDoc: null,
  render: null, changes: new Map(), build: null, baseMap: null,
  selection: new Set(), selectionAnchor: null,
  undo: [], redo: [], preview: null,
  logRows: [], logHeaders: [], logAnalysis: null, logMeta: null, pendingLogProject: null,
  checksumProviders: [], checksumDirectory: '',
  recommendationPackages: [], recommendationDirectory: '',
  activePackage: null,
  buellHandoff: null, harleyHandoff: null, rusefiHandoff: null,
  traceMappings: new Map(),
};

let mapRenderRequestId = 0;

const fmtValue = (v) => {
  if (typeof v === 'boolean') return v ? 'ON' : 'OFF';
  const num = Number(v);
  if (!Number.isFinite(num)) return String(v ?? '');
  return Number.isInteger(num) ? String(num) : String(+num.toPrecision(4));
};
const mapChangeLocation = (change) => change.kind === 'table'
  ? `${esc(change.y)} × ${esc(change.x)}`
  : change.kind === 'axis' ? `${esc(String(change.axis || '').toUpperCase())} axis ${esc(change.index)}`
    : change.kind === 'flag' ? `flag ${esc(change.mask || '')}`
      : change.kind === 'patch' ? 'binary patch'
        : 'constant';

/* The ECU family the bike on the bench actually has. A definition is only
 * "for this bike" if its family matches: an XDF is a map of where the
 * tables live, and the same addresses in another family's calibration are
 * different tables entirely. */
function benchFamilies() {
  const family = (maps.vehicle?.ecu_family
    || state.status?.vehicle?.ecu?.family || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  const tokens = family.match(/(CBR1000RR2012US|CB500MGZA03|CBR1000RRMEL|CB500MJW|CRF110FKYKD12|MSX125K26911|MSX125K26B13|MSX125K26C31|Z125MK0FA01|MIUG3|MIU1|MBC1|5AM2|5AM|16M|15RC|15M|15P|59M|7SM|5SM|5DM|11MP|P7|P8)/g) || [];
  // "IAW 5AM / 5AM2" and "MIU G3" both have to land on the catalog's ids.
  return [...new Set(tokens.map((t) => (t === '5AM2' ? '5AM' : t)))];
}

function xdfFits(entry) {
  const families = benchFamilies();
  if (!families.length) return null;              // nothing identified yet
  return families.includes(String(entry.family || '').toUpperCase().replace(/[^A-Z0-9]/g, ''));
}

function xdfOptionLabel(entry) {
  const bits = [`${entry.family || '??'} · ${entry.label || entry.filename}`];
  if (entry.tables) bits.push(`${entry.tables} tables`);
  // A definition the authoring tool wrote is not an archive-published one, and
  // the shortest honest way to keep them apart is to say so in the label.
  if (entry.authored) bits.push('unreviewed, authored here');
  return bits.join(' — ');
}

/* Build the drop-down: the definitions that match the ECU on the bench
 * first, then everything else grouped by the motorcycles it belongs to.
 * Non-matching entries stay reachable (a workshop sometimes needs to look
 * at another bike's file) but they are labelled, never silently mixed in. */
function renderXdfOptions() {
  const select = $('#xdfSelect');
  const previous = select.value;
  const brand = $('#xdfBrand') ? $('#xdfBrand').value : '';
  const onlyFitting = $('#xdfOnlyFitting') ? $('#xdfOnlyFitting').checked : false;
  const fitting = maps.xdfs.filter((x) => xdfFits(x) === true);
  const others = maps.xdfs.filter((x) => xdfFits(x) !== true);

  const inBrand = (entry) => !brand
    || (entry.fits || []).some((f) => f.brand_label === brand)
    || entry.brand_label === brand;

  const option = (entry, warn) => `<option value="${esc(entry.filename)}">`
    + `${warn ? '⚠ ' : ''}${esc(xdfOptionLabel(entry))}</option>`;

  let html = '';
  const chosen = fitting.filter(inBrand);
  if (chosen.length) {
    const family = benchFamilies().join('/') || 'this ECU';
    html += `<optgroup label="Fits the ECU on the bench (${esc(family)})">`
      + chosen.map((x) => option(x, false)).join('') + '</optgroup>';
  }
  if (!onlyFitting || !chosen.length) {
    const groups = {};
    others.filter(inBrand).forEach((entry) => {
      const labels = (entry.fits || []).length
        ? [...new Set(entry.fits.map((f) => f.brand_label))]
        : [entry.brand_label || 'Uncatalogued'];
      labels.forEach((label) => {
        if (brand && label !== brand) return;
        (groups[label] = groups[label] || []).push(entry);
      });
    });
    Object.keys(groups).sort((a, b) => a.localeCompare(b)).forEach((label) => {
      const suffix = benchFamilies().length ? ' — not this ECU' : '';
      html += `<optgroup label="${esc(label)}${suffix}">`
        + groups[label].sort((a, b) => xdfOptionLabel(a).localeCompare(xdfOptionLabel(b)))
          .map((x) => option(x, benchFamilies().length > 0)).join('')
        + '</optgroup>';
    });
  }
  select.innerHTML = html || '<option value="">— none found —</option>';
  if (previous && maps.byFile[previous]
      && [...select.options].some((o) => o.value === previous)) {
    select.value = previous;
  } else {
    suggestXdf();
  }
  renderXdfFitNote();
}

function renderXdfFitNote() {
  const box = $('#xdfFitNote');
  if (!box) return;
  const entry = maps.byFile[$('#xdfSelect').value];
  if (!entry) { box.innerHTML = ''; return; }
  const fits = xdfFits(entry);
  const bikes = (entry.fits || []).map((f) => f.label).filter(Boolean);
  const tone = fits === false ? 'bad' : (fits === true ? 'ok' : 'warn');
  const headline = fits === true
    ? (entry.family === 'CBR1000RR-2012-US'
      ? 'Matches the selected 2012 US Honda profile; ECU identity not established'
      : entry.family === 'CB500-MGZ-A03'
        ? 'Matches the selected Honda MGZ-A03 profile; ECU identity not established'
        : `Matches the ${benchFamilies().join('/')} on the bench`)
    : (fits === false
      ? `Not for this motorcycle — this is a ${esc(entry.family || 'different')} `
        + `definition and the bench ECU is ${esc(benchFamilies().join('/'))}`
      : 'No ECU identified yet, so nothing can confirm this definition belongs to your bike');
  box.innerHTML = `<div class="gate-card ${tone}">
    <h4>${headline}</h4>
    <p class="small">${esc(entry.label || entry.filename)} · file <code>${esc(entry.filename)}</code>${
      entry.version ? ` · v${esc(entry.version)}` : ''}</p>
    ${bikes.length ? `<p class="small">Published for: ${bikes.map(esc).join(' · ')}</p>` : ''}
    ${entry.family === 'CBR1000RR-2012-US' ? '<p class="small">Offline build also requires the pinned XDF and exact A01 original-image SHA-256. No Honda programming is provided.</p>' : ''}
    ${entry.family === 'CB500-MGZ-A03' ? '<p class="small">Offline build requires the pinned adapted XDF and exact MGZ-A03 original-image SHA-256. Adapted byte order is inferred; no Honda programming is provided.</p>' : ''}
    ${entry.research_only ? '<p class="small">Research only: normal firmware builds are blocked. Source byte order, region sizes and checksum handling require review; a separate purpose-built tool may offer scoped EEPROM writing.</p>' : ''}
    ${fits === false ? '<p class="small">Rendering it is read-only and harmless, but the '
      + 'table names and addresses will not describe your ECU. Do not tune from it.</p>' : ''}
  </div>`;
}

function checksumSelectionCompatible() {
  const declared = maps.render?.checksums || [];
  const selected = $('#mapChecksumProvider').value;
  if (!declared.length) return !selected;
  const provider = maps.checksumProviders.find((candidate) => candidate.id === selected);
  return Boolean(provider && declared.every((title) => provider.supported_checksums.includes(title)));
}

function renderChecksumProviderNote() {
  const provider = maps.checksumProviders.find((candidate) =>
    candidate.id === $('#mapChecksumProvider').value);
  const declared = maps.render?.checksums || [];
  const compatible = provider && declared.length
    && declared.every((title) => provider.supported_checksums.includes(title));
  let detail;
  if (!provider) {
    detail = maps.checksumProviders.length
      ? `${maps.checksumProviders.length} local provider(s) loaded from ${esc(maps.checksumDirectory)}. None selected.`
      : `No local providers in ${esc(maps.checksumDirectory)}.`;
  } else {
    detail = `<b>${esc(provider.name)} ${esc(provider.version)}</b> ·
      ${provider.verified ? 'provider claims hardware verification' : 'unverified provider claim'} ·
      plugin <code>${esc(provider.plugin_sha256)}</code> · ${esc(provider.isolation || 'isolation unknown')}<br>
      Exact supported XDF titles: ${provider.supported_checksums.map(esc).join(' · ')}${
        provider.note ? `<br>${esc(provider.note)}` : ''}`;
  }
  if (declared.length) {
    detail += `<br><b>Rendered XDF declares:</b> ${declared.map(esc).join(' · ')} · ${
      compatible ? 'selected provider is explicitly compatible'
        : '<span class="err">no compatible provider selected; preview/build will be refused</span>'}`;
  } else if (maps.render) {
    detail += '<br>Rendered XDF declares no calibration checksum; selecting a provider would be refused.';
  }
  $('#mapChecksumNote').innerHTML = detail;
}

async function loadXdfs() {
  loadMapTraceMappings();
  try {
    const [data, checksumData, recommendationData, physicalData] = await Promise.all([
      api('/api/maps'), api('/api/checksum-providers'), api('/api/recommendations'),
      api('/api/physical-validation'),
    ]);
    maps.xdfs = data.xdfs || [];
    maps.checksumProviders = checksumData.providers || [];
    maps.checksumDirectory = checksumData.directory || '';
    maps.recommendationPackages = recommendationData.packages || [];
    maps.recommendationDirectory = recommendationData.directory || '';
    maps.vehicle = data.vehicle || null;
    maps.build = data.build || null;
    maps.baseMap = data.base_map || null;
    maps.byFile = {};
    maps.xdfs.forEach((x) => { maps.byFile[x.filename] = x; });
    $('#mapAckText').textContent = maps.build?.acknowledgement || 'Unavailable';
    $('#mapChecksumProvider').innerHTML = '<option value="">None — XDF declares no checksum</option>'
      + maps.checksumProviders.map((provider) => `<option value="${esc(provider.id)}">${esc(provider.name)} ${esc(provider.version)}${provider.verified ? ' · provider claims hardware verification' : ' · unverified'}</option>`).join('');
    $('#mapChecksumProvider').onchange = () => {
      renderChecksumProviderNote();
      renderMapBuildState();
    };
    renderChecksumProviderNote();
    $('#mapPackageSelect').innerHTML = maps.recommendationPackages.length
      ? '<option value="">— choose a local package —</option>' + maps.recommendationPackages.map((pkg, index) =>
        `<option value="${index}">${esc(pkg.title)} · ${esc(pkg.version)} · ${esc(pkg.fitment.motorcycle)}</option>`).join('')
      : '<option value="">— none loaded —</option>';
    $('#mapPackageNote').textContent = maps.recommendationPackages.length
      ? `${maps.recommendationPackages.length} validated, user-supplied package(s) in ${maps.recommendationDirectory}; none are endorsed.`
      : `No packages in ${maps.recommendationDirectory}. GuzziOnBoard bundles no tune values.`;
    $('#mapPackageReviewBtn').disabled = true;
    $('#mapPackageStageBtn').disabled = true;
    $('#physicalValidationOut').innerHTML = `<h4>Physical validation not established by this application</h4>
      <p class="small">${physicalData.records.length} operator record(s) indexed · ${physicalData.complete_evidence_records || 0} locally complete passing evidence set(s). ${esc(physicalData.note)}</p>
      <p class="muted small">Registry: <code>${esc(physicalData.directory)}</code> · protocol: <code>docs/PHYSICAL_VALIDATION.md</code></p>`;
    $('#mapsBaseBtn').disabled = !(maps.baseMap && maps.baseMap.intact);
    $('#mapsXdfDir').textContent = maps.xdfs.length
      ? `${maps.xdfs.length} definition file(s) in ${data.directory}`
      : `none in ${data.directory} yet`;

    const brands = [...new Set(maps.xdfs.flatMap((x) => (x.fits || [])
      .map((f) => f.brand_label).concat([x.brand_label])).filter(Boolean))].sort();
    const brandSelect = $('#xdfBrand');
    if (brandSelect) {
      const keep = brandSelect.value;
      brandSelect.innerHTML = '<option value="">— all motorcycles —</option>'
        + brands.map((b) => `<option value="${esc(b)}">${esc(b)}</option>`).join('');
      if (brands.includes(keep)) brandSelect.value = keep;
      brandSelect.onchange = renderXdfOptions;
    }
    const onlyChk = $('#xdfOnlyFitting');
    if (onlyChk) onlyChk.onchange = renderXdfOptions;

    $('#xdfSelect').onchange = () => {
      invalidateResearchPreview();
      Prefs.set('xdf', $('#xdfSelect').value);
      renderXdfFitNote();
    };
    renderXdfOptions();
  } catch (err) {
    toast(`Could not list XDFs: ${err.message}`, 'bad');
  }
}

// Open one saved Buell read without discarding edits or inferring fitment. The
// caller owns the read token and determines whether it remains current.
async function openBuellResearchMap(read, isCurrent, snapshotTarget, onSaved) {
  if (maps.changes.size) throw new Error('Existing staged map edits were preserved. Clear or finish them first.');
  const previousRender = maps.render, previousVersion = researchPreviewVersion;
  const previousPath = $('#mapsImagePath').value;
  await loadXdfs();
  if (!isCurrent() || maps.changes.size || maps.render !== previousRender ||
      researchPreviewVersion !== previousVersion || $('#mapsImagePath').value !== previousPath)
    throw new Error('The read or map selection changed; existing work was preserved.');
  if (!maps.byFile[read.map_xdf]) throw new Error('The source research definition is unavailable.');
  const request = beginMapRender();
  const render = await api('/api/maps/render', {method:'POST', body:{
    path:read.original_path, xdf:read.map_xdf, address_base:0,
  }});
  if (!mapRenderRequestCurrent(request) || !isCurrent() || maps.changes.size || maps.render !== previousRender ||
      researchPreviewVersion !== previousVersion || $('#mapsImagePath').value !== previousPath)
    throw new Error('The read or map selection changed; existing work was preserved.');
  if (render.source?.path !== read.original_path || render.source?.sha256 !== read.sha256)
    throw new Error('The saved original does not match the read.');
  if ($('#xdfBrand')) $('#xdfBrand').value = '';
  if ($('#xdfOnlyFitting')) $('#xdfOnlyFitting').checked = false;
  renderXdfOptions();
  $('#xdfSelect').value = read.map_xdf;
  $('#mapsImagePath').value = read.original_path;
  $('#mapsAddressBase').value = '0';
  renderXdfFitNote();
  renderMapsResult(render);
  maps.buellHandoff = {path:read.original_path, sha256:read.sha256, xdf:read.map_xdf, isCurrent, snapshotTarget, onSaved};
}

// Neither Delphi identity nor a rusEFI signature selects an XDF. Prefill only
// the saved original; the operator must choose and render their own definition.
async function openUserResearchMap(kind, path, sha256, isCurrent, snapshotTarget, onSaved) {
  if (!isCurrent()) throw new Error('The read is no longer current.');
  if (maps.changes.size) throw new Error('Existing staged map edits were preserved. Clear or finish them first.');
  const previousRender = maps.render, previousVersion = researchPreviewVersion, previousPath = $('#mapsImagePath').value;
  await loadXdfs();
  if (!isCurrent() || maps.changes.size || maps.render !== previousRender ||
      researchPreviewVersion !== previousVersion || $('#mapsImagePath').value !== previousPath)
    throw new Error('The read or map selection changed; existing work was preserved.');
  maps[kind + 'Handoff'] = {path, sha256, isCurrent, snapshotTarget, onSaved};
  invalidateLogAnalysis();
  maps.render = null; maps.selection.clear(); maps.selectionAnchor = null;
  maps.undo = []; maps.redo = []; maps.preview = null;
  invalidateResearchPreview();
  $('#mapsOut').innerHTML = '<p class="muted small">Choose and render a matching XDF for the saved image. Fitment is not established.</p>';
  $('#mapsImagePath').value = path;
  syncMapEditorButtons(); renderMapBuildState();
  show('firmware');
  toast('Saved image path filled. Choose and render your matching XDF; fitment and checksum are not verified.', 'warn');
}
async function openHarleyResearchMap(read, isCurrent, snapshotTarget, onSaved) {
  return openUserResearchMap('harley', read.original_tune_path, read.original_tune_sha256, isCurrent, snapshotTarget, onSaved);
}
async function openRusefiResearchMap(read, isCurrent, snapshotTarget, onSaved) {
  return openUserResearchMap('rusefi', read.original_path, read.sha256, isCurrent, snapshotTarget, onSaved);
}

function suggestXdf() {
  const select = $('#xdfSelect');
  if (!select.options.length) return;
  const last = Prefs.get('xdf');
  if (last && [...select.options].some((o) => o.value === last)) {
    select.value = last;
    return;
  }
  // Prefer a definition that actually belongs to the ECU on the bench,
  // and among those the richest one (most tables).
  const fitting = maps.xdfs.filter((x) => xdfFits(x) === true)
    .sort((a, b) => (b.tables || 0) - (a.tables || 0));
  const first = fitting.find((x) => [...select.options].some((o) => o.value === x.filename));
  if (first) { select.value = first.filename; Prefs.set('xdf', first.filename); }
}

function mapChangeKey(kind, id, row = 0, col = 0, axis = '') {
  return `${kind}:${id}:${axis}:${row}:${col}`;
}

function axisLegendTitle(axis) {
  const legend = axis?.legend;
  if (!legend) return '';
  if (legend.reason) return `Axis labels: ${legend.reason}`;
  const source = legend.title ? `${legend.title} (${legend.id})` : legend.id;
  return `Axis labels come from the linked legend ${source}`;
}

function mapAxisValueHtml(t, axisName, index, label) {
  const axis = t.axes?.[axisName];
  if (!axis?.editable) {
    const legend = axisLegendTitle(axis);
    return legend
      ? `<span class="map-axis-legend" title="${esc(legend)}">${esc(label)}</span>`
      : esc(label);
  }
  const key = mapChangeKey('axis', t.id, index, 0, axisName);
  const staged = maps.changes.get(key);
  const value = staged ? staged.value : Number(label);
  return `<button class="map-axis-value ${staged ? 'modified' : ''}" type="button"
    data-map-kind="axis" data-map-id="${esc(t.id)}" data-map-title="${esc(t.title)}"
    data-map-axis="${axisName}" data-map-row="${index}" data-map-col="0"
    data-map-raw="${esc(axis.raw_values[index])}" data-map-value="${esc(value)}"
    aria-label="Editable ${axisName.toUpperCase()} axis, ${esc(t.title)}, entry ${index + 1}: ${esc(fmtValue(value))} ${esc(axis.units)}"
    title="Editable ${axisName.toUpperCase()} axis · ${esc(axis.units)}">${esc(fmtValue(value))}</button>`;
}

function mapLegendNotesHtml(t) {
  // A legend that cannot label the whole axis: say so, instead of letting the
  // unresolved tail look like it was resolved from the definition.
  return ['x', 'y'].map((axisName) => {
    const legend = t.axes?.[axisName]?.legend;
    if (!legend?.reason) return '';
    return `<p class="muted small">${axisName.toUpperCase()} axis: ${esc(legend.reason)}</p>`;
  }).join('');
}

function traceChannelOptions(selected = '') {
  const parameters = [...state.parameters];
  if (selected && !parameters.some((parameter) => parameter.key === selected)) {
    parameters.unshift({ key: selected, name: `${selected} (not available now)`, unit: '' });
  }
  return '<option value="">— explicit channel required —</option>' + parameters.map((parameter) =>
    `<option value="${esc(parameter.key)}" ${parameter.key === selected ? 'selected' : ''}>${
      esc(parameter.name || parameter.key)} · ${esc(parameter.key)}${parameter.unit ? ` (${esc(parameter.unit)})` : ''}</option>`).join('');
}

function mapTraceMappingHtml(table) {
  const mapping = mapTraceMapping(table) || {
    x: { channel: '', scale: 1, offset: 0 },
    y: { channel: '', scale: 1, offset: 0 },
  };
  const axis = (name) => `<fieldset class="trace-axis"><legend>${name.toUpperCase()} axis · ${esc(table.axes[name].units || 'no units')}</legend>
    <label>Live channel<select data-trace-channel="${name}">${traceChannelOptions(mapping[name]?.channel || '')}</select></label>
    <label>Scale<input type="number" step="any" data-trace-scale="${name}" value="${esc(mapping[name]?.scale ?? 1)}"></label>
    <label>Offset<input type="number" step="any" data-trace-offset="${name}" value="${esc(mapping[name]?.offset ?? 0)}"></label>
    <small class="muted">axis value = channel × scale + offset</small></fieldset>`;
  return `<details class="map-trace-mapping" data-trace-table="${esc(table.id)}">
    <summary>Live trace mapping · ${mapping.x?.channel && mapping.y?.channel ? 'explicitly mapped' : 'not mapped'}</summary>
    <p class="muted small">No unit or channel is guessed. Select two validated ECU channels and enter any documented unit conversion explicitly.</p>
    <div class="trace-axis-grid">${axis('x')}${axis('y')}</div>
    <div class="toolbar"><button class="btn small" type="button" data-trace-save>Save explicit mapping</button>
      <button class="btn small" type="button" data-trace-clear>Clear mapping</button></div>
  </details>`;
}

function mapsTableHtml(t) {
  const head = `<tr><th>${esc(t.units || '')}</th>`
    + t.x.map((x, index) => `<th>${mapAxisValueHtml(t, 'x', index, x)}</th>`).join('') + '</tr>';
  const matrix = currentTableMatrix(t);
  const numeric = matrix.flat().map(Number).filter(Number.isFinite);
  const low = numeric.length ? Math.min(...numeric) : 0;
  const high = numeric.length ? Math.max(...numeric) : low;
  const body = t.values.map((row, r) => `<tr><th>${mapAxisValueHtml(t, 'y', r, t.y[r] ?? '')}</th>`
    + row.map((v, c) => {
      const key = mapChangeKey('table', t.id, r, c);
      const staged = maps.changes.get(key);
      const shown = staged ? staged.value : v;
      const raw = t.raw_values?.[r]?.[c];
      const heat = high === low ? 50 : Math.max(0, Math.min(100,
        (Number(shown) - low) / (high - low) * 100));
      return `<td><button class="map-value ${staged ? 'modified' : ''}" type="button"
        data-map-kind="table" data-map-id="${esc(t.id)}" data-map-title="${esc(t.title)}"
        data-map-row="${r}" data-map-col="${c}" data-map-raw="${esc(raw)}"
        data-map-value="${esc(shown)}" style="--map-heat:${heat.toFixed(1)}%"
        aria-label="${esc(t.title)}, ${esc(t.y[r] ?? r)} by ${esc(t.x[c] ?? c)}: ${esc(fmtValue(shown))}${staged ? ', modified' : ''}"
        title="Select ${esc(t.title)}, ${esc(t.y[r] ?? r)} × ${esc(t.x[c] ?? c)}; double-click to edit">
        ${esc(fmtValue(shown))}</button></td>`;
    }).join('') + '</tr>').join('');
  return `${mapTraceMappingHtml(t)}
    ${mapLegendNotesHtml(t)}
    <div class="table-wrap"><table class="data map-grid"><thead>${head}</thead><tbody>${body}</tbody></table></div>
    ${mapVisualizationHtml(t, matrix, low, high)}`;
}

function mapVisualizationHtml(table, matrix, min, max) {
  if (!matrix.length || !matrix[0]?.length) return '';
  const width = 520; const height = 220; const pad = 24;
  const rows = matrix.length; const cols = matrix[0].length;
  const yPoint = (value) => height - pad
    - (max === min ? 0.5 : (value - min) / (max - min)) * (height - pad * 2);
  const rowStep = Math.max(1, Math.ceil(rows / 12));
  const shownRows = matrix.map((row, r) => ({ row, r }))
    .filter((entry, i) => i % rowStep === 0 || entry.r === rows - 1);
  const profiles = shownRows.map((entry, i) => {
    const points = entry.row.map((value, c) => {
      const x = cols === 1 ? width / 2 : pad + c * (width - pad * 2) / (cols - 1);
      return `${x.toFixed(1)},${yPoint(Number(value)).toFixed(1)}`;
    }).join(' ');
    const hue = shownRows.length === 1 ? 205 : 205 + i * 105 / (shownRows.length - 1);
    return `<polyline points="${points}" fill="none" stroke="hsl(${hue} 72% 55%)" stroke-width="2" opacity=".82"/>`;
  }).join('');

  const project = (r, c, value) => {
    const nx = cols === 1 ? 0 : c / (cols - 1);
    const ny = rows === 1 ? 0 : r / (rows - 1);
    const nz = max === min ? 0.5 : (value - min) / (max - min);
    return [55 + nx * 340 + ny * 75, 170 - nz * 105 - ny * 48 + nx * 8];
  };
  let surface = '';
  const indices = (length) => {
    const step = Math.max(1, Math.ceil((length - 1) / 16));
    const result = [];
    for (let index = 0; index < length; index += step) result.push(index);
    if (result[result.length - 1] !== length - 1) result.push(length - 1);
    return result;
  };
  const surfaceRows = indices(rows); const surfaceCols = indices(cols);
  for (let ri = surfaceRows.length - 2; ri >= 0; ri -= 1) {
    const r = surfaceRows[ri]; const nextRow = surfaceRows[ri + 1];
    for (let ci = 0; ci < surfaceCols.length - 1; ci += 1) {
      const c = surfaceCols[ci]; const nextCol = surfaceCols[ci + 1];
      const values = [matrix[r][c], matrix[r][nextCol], matrix[nextRow][nextCol], matrix[nextRow][c]].map(Number);
      const points = [project(r, c, values[0]), project(r, nextCol, values[1]),
        project(nextRow, nextCol, values[2]), project(nextRow, c, values[3])]
        .map((point) => point.map((value) => value.toFixed(1)).join(',')).join(' ');
      const average = values.reduce((sum, value) => sum + value, 0) / values.length;
      const heat = max === min ? 0.5 : (average - min) / (max - min);
      surface += `<polygon points="${points}" fill="hsl(${215 - heat * 170} 78% 52%)" fill-opacity=".68" stroke="var(--line)" stroke-width=".7"/>`;
    }
  }
  if (rows === 1 || cols === 1) {
    const points = matrix.flatMap((row, r) => row.map((value, c) => project(r, c, Number(value))))
      .map((point) => point.map((value) => value.toFixed(1)).join(',')).join(' ');
    surface = `<polyline points="${points}" fill="none" stroke="var(--accent)" stroke-width="3"/>`;
  }
  return `<div class="map-viz-grid" data-map-viz-id="${esc(table.id)}">
    <figure class="map-viz"><figcaption>2D row profiles · ${esc(table.units || 'value')}</figcaption>
      <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Two-dimensional row profiles">
        <line x1="${pad}" y1="${height - pad}" x2="${width - pad}" y2="${height - pad}" class="map-viz-axis"/>
        <line x1="${pad}" y1="${pad}" x2="${pad}" y2="${height - pad}" class="map-viz-axis"/>${profiles}</svg></figure>
    <figure class="map-viz"><figcaption>Projected 3D surface · staged values</figcaption>
      <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Projected three-dimensional map surface">${surface}</svg></figure>
  </div>`;
}

function mapsNotices(render) {
  const out = [];
  const base = `Rendered with XDF address base 0x${Number(render.address_base || 0).toString(16)}. `
    + 'The base is subtracted from XDF addresses; it does not establish fitment.';
  out.push(`<p class="muted small">${esc(base)}</p>`);
  if (render.unsupported?.length) {
    out.push(`<div class="gate-card warn"><h4>${render.unsupported.length} item(s) not interpreted</h4>`
      + render.unsupported.map((u) => `<p class="small">${esc(u.title || 'untitled')}: ${esc(u.reason)}</p>`).join('')
      + '</div>');
  }
  if (render.errors?.length) {
    out.push(`<div class="gate-card bad"><h4>${render.errors.length} item(s) outside this image</h4>`
      + render.errors.map((e) => `<p class="small">${esc(e.title)}: ${esc(e.reason)}</p>`).join('')
      + '</div>');
  }
  return out.join('');
}

const MAPS_DOC_CSS = `body{font-family:Georgia,serif;margin:24px;color:#111}
h1{font-size:20px}h2{font-size:15px;margin:20px 0 4px}
table{border-collapse:collapse;margin:6px 0 18px}
th,td{border:1px solid #999;padding:3px 8px;font-size:12px;text-align:center}
thead th,tbody th{background:#eee}
.meta{color:#555;font-size:12px}
.cell-note{color:#333;font-size:13px;margin:2px 0 14px;padding-left:8px;border-left:3px solid #999}`;

function mapsTablesHtml(tables) {
  return tables.map((t) => `
    <h2>${esc(t.title)} <small>(${esc(t.category || '')} · ${esc(t.units || '')})</small></h2>
    <table><thead><tr><th>${esc(t.units || '')} \ ${esc(t.x_units || '')}</th>`
    + t.x.map((x) => `<th>${esc(x)}</th>`).join('') + '</tr></thead>'
    + '<tbody>' + t.values.map((row, r) => `<tr><th>${esc(t.y[r] ?? '')}</th>`
      + row.map((v) => `<td>${esc(fmtValue(v))}</td>`).join('') + '</tr>').join('') + '</tbody></table>').join('');
}

function mapsDoc(title, bodyHtml) {
  return `<!doctype html><html><head><meta charset="utf-8"><title>${esc(title)}</title>
<style>${MAPS_DOC_CSS}</style></head><body><h1>${esc(title)}</h1>${bodyHtml}</body></html>`;
}

function mapsResultToolbar() {
  return `<div class="toolbar no-export">
    <button class="btn small" data-act="save-html">Save as HTML</button>
    <button class="btn small" data-act="print">Print / PDF</button>
    <span class="muted small">Saved documents are standalone: tables, units and values, nothing else.</span>
  </div>`;
}

function wireMapsToolbar() {
  document.querySelectorAll('[data-act="save-html"]').forEach((btn) => {
    btn.onclick = () => {
      if (!maps.lastDoc) return;
      download(`guzzionboard-maps-${Date.now()}.html`,
        maps.lastDoc.html, 'text/html');
    };
  });
  document.querySelectorAll('[data-act="print"]').forEach((btn) => {
    btn.onclick = () => printView();
  });
}

function mapChangesSnapshot() {
  return [...maps.changes.entries()].map(([key, value]) => [key, { ...value }]);
}

let researchPreviewVersion = 0;
function invalidateResearchPreview() {
  researchPreviewVersion += 1;
  $('#mapResearchPreviewOut').innerHTML = '';
}

function restoreMapChanges(snapshot) {
  invalidateResearchPreview();
  maps.changes = new Map(snapshot.map(([key, value]) => [key, { ...value }]));
  invalidateLogAnalysis();
  maps.preview = null;
  syncMapEditorButtons();
  renderMapBuildState();
}

function mutateMapChanges(mutator) {
  const before = mapChangesSnapshot();
  const signature = JSON.stringify(before);
  mutator();
  if (JSON.stringify(mapChangesSnapshot()) !== signature) {
    maps.undo.push(before);
    if (maps.undo.length > 50) maps.undo.shift();
    maps.redo = [];
    maps.preview = null;
    invalidateResearchPreview();
    invalidateLogAnalysis();
  }
  syncMapEditorButtons();
  renderMapBuildState();
}

function mapItem(kind, id, axis = '') {
  if (!maps.render) return null;
  if (kind === 'constant') return (maps.render.constants || []).find((item) => item.id === id);
  if (kind === 'flag') return (maps.render.flags || []).find((item) => item.id === id);
  if (kind === 'patch') return (maps.render.patches || []).find((item) => item.id === id);
  const table = (maps.render.tables || []).find((item) => item.id === id);
  if (kind === 'axis' && table) return table.axes?.[axis] || null;
  return table;
}

function mapCellDescriptor(button) {
  const kind = button.dataset.mapKind;
  const id = button.dataset.mapId;
  const axis = button.dataset.mapAxis || '';
  const row = Number(button.dataset.mapRow || 0);
  const col = Number(button.dataset.mapCol || 0);
  const item = mapItem(kind, id, axis);
  if (!item) return null;
  const table = kind === 'axis' ? mapItem('table', id) : null;
  const before = kind === 'table' ? item.values[row][col]
    : kind === 'axis' ? Number(item.values[row]) : item.value;
  const raw = kind === 'table' ? item.raw_values[row][col]
    : kind === 'axis' ? item.raw_values[row] : item.raw;
  const key = mapChangeKey(kind, id, row, col, axis);
  return {
    key, kind, id, axis, index: kind === 'axis' ? row : null,
    row, col, item, before, raw,
    value: maps.changes.get(key)?.value ?? before,
    title: kind === 'axis' ? `${table.title} (${axis} axis)` : item.title,
    units: item.units || '',
    x: kind === 'table' ? String(item.x[col] ?? col) : '',
    y: kind === 'table' ? String(item.y[row] ?? row) : '',
  };
}

function selectedMapCells() {
  return $$('[data-map-change-key]')
    .filter((button) => maps.selection.has(button.dataset.mapChangeKey))
    .map(mapCellDescriptor).filter(Boolean);
}

function setMapValue(cell, value) {
  if (!Number.isFinite(value)) throw new Error(`${cell.title}: value is not finite`);
  if (value === Number(cell.before)) {
    maps.changes.delete(cell.key);
  } else {
    maps.changes.set(cell.key, {
      key: cell.key, kind: cell.kind, id: cell.id,
      axis: cell.axis || '', index: cell.index,
      row: cell.row, col: cell.col, expected_raw: cell.raw,
      before: cell.before, value, title: cell.title, units: cell.units,
      x: cell.x, y: cell.y,
    });
  }
}

function refreshMapVisualizations() {
  (maps.render?.tables || []).forEach((table) => {
    const current = $$('[data-map-viz-id]').find((element) => element.dataset.mapVizId === table.id);
    if (!current) return;
    const matrix = currentTableMatrix(table);
    const numeric = matrix.flat().map(Number).filter(Number.isFinite);
    const low = numeric.length ? Math.min(...numeric) : 0;
    const high = numeric.length ? Math.max(...numeric) : low;
    $$('.map-value').filter((button) => button.dataset.mapKind === 'table'
      && button.dataset.mapId === table.id).forEach((button) => {
      const value = Number(button.dataset.mapValue);
      const heat = high === low ? 50 : Math.max(0, Math.min(100,
        (value - low) / (high - low) * 100));
      button.style.setProperty('--map-heat', `${heat.toFixed(1)}%`);
    });
    const holder = document.createElement('div');
    holder.innerHTML = mapVisualizationHtml(table, matrix, low, high);
    if (holder.firstElementChild) current.replaceWith(holder.firstElementChild);
  });
}

function syncMapEditorButtons() {
  $$('[data-map-change-key]').forEach((button) => {
    const key = button.dataset.mapChangeKey;
    const staged = maps.changes.get(key);
    const original = Number(button.dataset.mapOriginal);
    button.textContent = fmtValue(staged ? staged.value : original);
    button.dataset.mapValue = staged ? staged.value : original;
    button.classList.toggle('modified', !!staged);
    button.classList.toggle('selected', maps.selection.has(key));
    button.setAttribute('aria-selected', maps.selection.has(key) ? 'true' : 'false');
  });
  $$('[data-flag-id]').forEach((button) => {
    const id = button.dataset.flagId;
    const key = mapChangeKey('flag', id, 0, 0);
    const staged = maps.changes.get(key);
    const original = button.dataset.flagOriginal === 'true';
    const shown = staged ? Boolean(staged.value) : original;
    button.textContent = shown ? 'ON (1)' : 'OFF (0)';
    button.classList.toggle('modified', !!staged);
    button.setAttribute('aria-pressed', shown ? 'true' : 'false');
  });
  $$('[data-patch-card]').forEach((card) => {
    const id = card.dataset.patchCard;
    const key = mapChangeKey('patch', id, 0, 0);
    const staged = maps.changes.get(key);
    card.classList.toggle('modified', !!staged);
    const statusEl = $('[data-patch-staged]', card);
    if (statusEl) {
      statusEl.textContent = staged
        ? (staged.value ? ' · staged: APPLY' : ' · staged: REVERT')
        : '';
    }
  });
  refreshMapVisualizations();
  updateMapLiveTrace();
}

function selectMapCell(button, event = {}) {
  const cell = mapCellDescriptor(button);
  if (!cell) return;
  const additive = !!(event.ctrlKey || event.metaKey);
  if (event.shiftKey && maps.selectionAnchor
      && maps.selectionAnchor.kind === 'table' && cell.kind === 'table'
      && maps.selectionAnchor.id === cell.id) {
    if (!additive) maps.selection.clear();
    const r0 = Math.min(maps.selectionAnchor.row, cell.row);
    const r1 = Math.max(maps.selectionAnchor.row, cell.row);
    const c0 = Math.min(maps.selectionAnchor.col, cell.col);
    const c1 = Math.max(maps.selectionAnchor.col, cell.col);
    for (let row = r0; row <= r1; row += 1) {
      for (let col = c0; col <= c1; col += 1) {
        maps.selection.add(mapChangeKey('table', cell.id, row, col));
      }
    }
  } else if (additive) {
    if (maps.selection.has(cell.key)) maps.selection.delete(cell.key);
    else maps.selection.add(cell.key);
    maps.selectionAnchor = cell;
  } else {
    maps.selection.clear();
    maps.selection.add(cell.key);
    maps.selectionAnchor = cell;
  }
  syncMapEditorButtons();
  renderMapBuildState();
}

async function transformMapSelection(mode) {
  const cells = selectedMapCells();
  if (!cells.length) return;
  const labels = {
    set: ['Set selected values', 'New engineering value', 'Set values'],
    add: ['Add to selected values', 'Engineering-value delta', 'Add delta'],
    percent: ['Scale selected values', 'Percent change', 'Apply percent'],
  }[mode];
  const ready = await confirmDialog(
    labels[0],
    `<p class="guide-intro">${cells.length} selected value(s). Calculations use the currently staged values.</p>
     <label class="field"><span>${labels[1]}</span>
       <input type="number" id="mapTransformValue" step="any" value="${mode === 'percent' ? '5' : '0'}"></label>
     <div class="guide-callout danger">The backend will quantize every result through the XDF and refuse values outside the raw data range.</div>`,
    labels[2], { tone: 'danger' },
  );
  if (!ready) return;
  const operand = Number($('#mapTransformValue')?.value);
  if (!Number.isFinite(operand)) return toast('Enter a finite transform value.', 'bad');
  mutateMapChanges(() => cells.forEach((cell) => {
    const current = Number(maps.changes.get(cell.key)?.value ?? cell.before);
    const value = mode === 'set' ? operand
      : mode === 'add' ? current + operand : current * (1 + operand / 100);
    setMapValue(cell, value);
  }));
}

function interpolateMapSelection(direction) {
  const cells = selectedMapCells();
  const ids = new Set(cells.map((cell) => `${cell.kind}:${cell.id}`));
  if (!cells.length || ids.size !== 1 || cells[0].kind !== 'table') {
    return toast('Interpolation needs one rectangular selection in one table.', 'bad');
  }
  const item = cells[0].item;
  const rows = cells.map((cell) => cell.row);
  const cols = cells.map((cell) => cell.col);
  const r0 = Math.min(...rows); const r1 = Math.max(...rows);
  const c0 = Math.min(...cols); const c1 = Math.max(...cols);
  if (cells.length !== (r1 - r0 + 1) * (c1 - c0 + 1)) {
    return toast('Interpolation requires a complete rectangular selection.', 'bad');
  }
  if ((direction === 'rows' && c1 - c0 < 2)
      || (direction === 'cols' && r1 - r0 < 2)) {
    return toast('Select at least three cells across the interpolation direction.', 'bad');
  }
  const axis = direction === 'rows' ? 'x' : 'y';
  const first = direction === 'rows' ? c0 : r0;
  const last = direction === 'rows' ? c1 : r1;
  const values = item.axes?.[axis]?.values || item[axis] || [];
  const currentAxis = values.map((value, index) =>
    maps.changes.get(mapChangeKey('axis', item.id, index, 0, axis))?.value ?? value);
  let positions;
  try {
    positions = AtlasInterpolation.positions(currentAxis, first, last,
      $('#mapInterpSpacing').value === 'axis');
  } catch (error) { return toast(error.message, 'bad'); }
  const method = $('#mapInterpMethod').value;
  const byPosition = new Map(cells.map((cell) => [`${cell.row}:${cell.col}`, cell]));
  const descriptor = (row, col) => byPosition.get(`${row}:${col}`);
  const proposals = [];
  try {
    if (direction === 'rows') {
      for (let row = r0; row <= r1; row += 1) {
        const left = descriptor(row, c0); const right = descriptor(row, c1);
        const a = Number(left.value); const b = Number(right.value);
        for (let col = c0 + 1; col < c1; col += 1) {
          proposals.push([descriptor(row, col), AtlasInterpolation.interpolate(a, b, positions[col - c0], method)]);
        }
      }
    } else {
      for (let col = c0; col <= c1; col += 1) {
        const top = descriptor(r0, col); const bottom = descriptor(r1, col);
        const a = Number(top.value); const b = Number(bottom.value);
        for (let row = r0 + 1; row < r1; row += 1) {
          proposals.push([descriptor(row, col), AtlasInterpolation.interpolate(a, b, positions[row - r0], method)]);
        }
      }
    }
  } catch (error) { return toast(error.message, 'bad'); }
  mutateMapChanges(() => proposals.forEach(([cell, value]) => setMapValue(cell, value)));
}

function currentTableMatrix(table) {
  return table.values.map((row, r) => row.map((value, c) =>
    maps.changes.get(mapChangeKey('table', table.id, r, c))?.value ?? value));
}

function rectangularTableSelection() {
  const cells = selectedMapCells();
  if (!cells.length || cells.some((cell) => cell.kind !== 'table' || cell.id !== cells[0].id)) {
    throw new Error('Select cells from one table.');
  }
  const rows = cells.map((cell) => cell.row);
  const cols = cells.map((cell) => cell.col);
  const bounds = {
    r0: Math.min(...rows), r1: Math.max(...rows),
    c0: Math.min(...cols), c1: Math.max(...cols),
  };
  if (cells.length !== (bounds.r1 - bounds.r0 + 1) * (bounds.c1 - bounds.c0 + 1)) {
    throw new Error('Smoothing and blending require one complete rectangular selection.');
  }
  return { cells, table: mapItem('table', cells[0].id), ...bounds };
}

async function smoothMapSelection() {
  let selection;
  try { selection = rectangularTableSelection(); } catch (err) { return toast(err.message, 'bad'); }
  const ready = await confirmDialog(
    'Smooth selected cells',
    `<p class="guide-intro">Apply a weighted 3 × 3 surface average to ${selection.cells.length} selected cells.</p>
     <label class="field"><span>Smoothing strength (%)</span>
       <input type="number" id="mapSmoothStrength" min="1" max="100" step="1" value="50"></label>
     <p class="muted small">The center and adjacent cells are weighted with a 1–2–1 kernel. Values outside the selection provide boundary context but are not changed.</p>
     <div class="guide-callout danger">Smoothing is mathematical, not a tuning recommendation. Review every resulting value against evidence for this exact configuration.</div>`,
    'Stage smoothed values', { tone: 'danger' },
  );
  if (!ready) return;
  const strength = Number($('#mapSmoothStrength')?.value) / 100;
  if (!Number.isFinite(strength) || strength <= 0 || strength > 1) {
    return toast('Smoothing strength must be from 1 to 100%.', 'bad');
  }
  const source = currentTableMatrix(selection.table);
  const kernel = [[1, 2, 1], [2, 4, 2], [1, 2, 1]];
  mutateMapChanges(() => selection.cells.forEach((cell) => {
    let total = 0; let weight = 0;
    kernel.forEach((weights, kr) => weights.forEach((w, kc) => {
      const row = cell.row + kr - 1; const col = cell.col + kc - 1;
      if (source[row]?.[col] === undefined) return;
      total += Number(source[row][col]) * w; weight += w;
    }));
    const target = total / weight;
    setMapValue(cell, Number(source[cell.row][cell.col]) * (1 - strength) + target * strength);
  }));
}

async function blendMapSelection() {
  let selection;
  try { selection = rectangularTableSelection(); } catch (err) { return toast(err.message, 'bad'); }
  const ready = await confirmDialog(
    'Bilinear blend selected rectangle',
    `<p class="guide-intro">Build a continuous surface between the rectangle's four corner values.</p>
     <label class="field"><span>Blend strength (%)</span>
       <input type="number" id="mapBlendStrength" min="1" max="100" step="1" value="100"></label>
     <p class="muted small">At 100%, interior values become the bilinear interpolation of the staged corner values. One-row or one-column selections use linear interpolation.</p>
     <div class="guide-callout danger">Blending does not establish safe values. Treat the result as a reviewable proposal and attach configuration-specific evidence.</div>`,
    'Stage blended values', { tone: 'danger' },
  );
  if (!ready) return;
  const strength = Number($('#mapBlendStrength')?.value) / 100;
  if (!Number.isFinite(strength) || strength <= 0 || strength > 1) {
    return toast('Blend strength must be from 1 to 100%.', 'bad');
  }
  const source = currentTableMatrix(selection.table);
  const { r0, r1, c0, c1 } = selection;
  const topLeft = Number(source[r0][c0]); const topRight = Number(source[r0][c1]);
  const bottomLeft = Number(source[r1][c0]); const bottomRight = Number(source[r1][c1]);
  mutateMapChanges(() => selection.cells.forEach((cell) => {
    const ty = r1 === r0 ? 0 : (cell.row - r0) / (r1 - r0);
    const tx = c1 === c0 ? 0 : (cell.col - c0) / (c1 - c0);
    const target = topLeft * (1 - tx) * (1 - ty) + topRight * tx * (1 - ty)
      + bottomLeft * (1 - tx) * ty + bottomRight * tx * ty;
    const current = Number(source[cell.row][cell.col]);
    setMapValue(cell, current * (1 - strength) + target * strength);
  }));
}

async function copyMapSelection() {
  const cells = selectedMapCells();
  if (!cells.length) return;
  let text;
  const ids = new Set(cells.map((cell) => `${cell.kind}:${cell.id}`));
  if (ids.size === 1 && cells[0].kind === 'table') {
    const rows = [...new Set(cells.map((cell) => cell.row))].sort((a, b) => a - b);
    const cols = [...new Set(cells.map((cell) => cell.col))].sort((a, b) => a - b);
    text = rows.map((row) => cols.map((col) => {
      const cell = cells.find((candidate) => candidate.row === row && candidate.col === col);
      return cell ? String(maps.changes.get(cell.key)?.value ?? cell.before) : '';
    }).join('\t')).join('\n');
  } else {
    text = cells.map((cell) => [cell.title, cell.y, cell.x,
      maps.changes.get(cell.key)?.value ?? cell.before].join('\t')).join('\n');
  }
  try {
    await navigator.clipboard.writeText(text);
    toast(`${cells.length} value(s) copied as tab-separated text.`, 'ok');
  } catch (_) {
    download(`guzzionboard-map-selection-${Date.now()}.tsv`, text, 'text/tab-separated-values');
    toast('Clipboard unavailable; downloaded a TSV instead.', 'warn');
  }
}

async function pasteMapSelection() {
  const cells = selectedMapCells();
  const ids = new Set(cells.map((cell) => `${cell.kind}:${cell.id}`));
  if (!cells.length || ids.size !== 1 || cells[0].kind !== 'table') {
    return toast('Paste needs one rectangular table selection.', 'bad');
  }
  const rows = [...new Set(cells.map((cell) => cell.row))].sort((a, b) => a - b);
  const cols = [...new Set(cells.map((cell) => cell.col))].sort((a, b) => a - b);
  if (cells.length !== rows.length * cols.length) {
    return toast('Paste needs a complete rectangular selection.', 'bad');
  }
  let clipboard = '';
  try { clipboard = await navigator.clipboard.readText(); } catch (_) { /* paste manually */ }
  const ready = await confirmDialog(
    'Paste table values',
    `<p class="guide-intro">Paste ${rows.length} row(s) × ${cols.length} column(s) of tab- or comma-separated engineering values.</p>
     <label class="field"><span>Values</span><textarea id="mapPasteValues" rows="8">${esc(clipboard)}</textarea></label>
     <div class="guide-callout danger">The pasted matrix must match the selected rectangle exactly. Every cell remains subject to XDF range and quantization checks.</div>`,
    'Stage pasted values', { tone: 'danger' },
  );
  if (!ready) return;
  const matrix = String($('#mapPasteValues')?.value || '').trim().split(/\r?\n/)
    .map((line) => line.split(line.includes('\t') ? '\t' : ',').map((value) => Number(value.trim())));
  if (matrix.length !== rows.length
      || matrix.some((row) => row.length !== cols.length || row.some((value) => !Number.isFinite(value)))) {
    return toast(`Paste must contain exactly ${rows.length} × ${cols.length} numeric values.`, 'bad');
  }
  mutateMapChanges(() => rows.forEach((row, rIndex) => cols.forEach((col, cIndex) => {
    const cell = cells.find((candidate) => candidate.row === row && candidate.col === col);
    if (cell) setMapValue(cell, matrix[rIndex][cIndex]);
  })));
}

function mapProject() {
  return {
    schema: 3,
    layout_revision: 'xdf-item-flags-v1',
    application: 'GuzziOnBoard map project',
    saved_at: new Date().toISOString(),
    source: maps.render?.source || null,
    xdf: {
      filename: $('#xdfSelect').value,
      title: maps.render?.xdf?.title || '',
      path: maps.render?.xdf?.path || '',
      sha256: maps.render?.xdf?.sha256 || '',
    },
    log: maps.logMeta ? { ...maps.logMeta, settings: mapLogSettings() } : null,
    address_base: maps.render?.address_base ?? null,
    checksum_provider: $('#mapChecksumProvider').value || null,
    recommendation_package: maps.activePackage ? { ...maps.activePackage } : null,
    trace_mappings: (maps.render?.tables || []).map((table) => {
      const mapping = mapTraceMapping(table);
      return mapping ? { table_id: table.id, x: { ...mapping.x }, y: { ...mapping.y } } : null;
    }).filter(Boolean),
    changes: [...maps.changes.values()].map((change) => ({ ...change })),
    recommendation: {
      title: $('#mapEvidenceTitle').value,
      url: $('#mapEvidenceUrl').value,
      rationale: $('#mapEvidenceRationale').value,
      quote: $('#mapEvidenceQuote').value,
    },
    note: 'A project is a plan, not a flashable image. It contains local paths, hashes and settings, but no firmware or log data. Reopening verifies image and XDF hashes, address base and expected raw values.',
  };
}

function importMapProject(project) {
  if (!maps.render?.source) throw new Error('Load the project source map before importing edits.');
  if (!project || project.schema !== 3 || project.layout_revision !== 'xdf-item-flags-v1' || !Array.isArray(project.changes)) {
    throw new Error('Project schema 3 with the current XDF layout revision is required; older projects must be recreated and reviewed because their data layout may have been interpreted differently.');
  }
  if (!/^[a-f0-9]{64}$/i.test(String(project.source?.sha256 || ''))
      || project.source.sha256 !== maps.render.source.sha256) {
    throw new Error('The loaded map does not match the project source SHA-256.');
  }
  if (project.xdf?.filename !== $('#xdfSelect').value) {
    throw new Error(`The project needs XDF ${project.xdf?.filename || '(unknown)'}.`);
  }
  if (!/^[a-f0-9]{64}$/i.test(String(project.xdf?.sha256 || ''))
      || project.xdf.sha256 !== maps.render.xdf?.sha256) {
    throw new Error('The loaded XDF content does not match the project SHA-256.');
  }
  if ((project.address_base ?? null) !== (maps.render.address_base ?? null)) {
    throw new Error('The loaded definition uses a different image address base.');
  }
  if (project.log && (!/^[a-f0-9]{64}$/i.test(String(project.log.sha256 || ''))
      || !project.log.settings || typeof project.log.settings !== 'object'
      || Array.isArray(project.log.settings))) {
    throw new Error('Project log metadata is invalid.');
  }
  const projectProvider = project.checksum_provider || '';
  if (projectProvider && !maps.checksumProviders.some((candidate) => candidate.id === projectProvider)) {
    throw new Error(`Project requires checksum provider ${projectProvider}, which is not loaded.`);
  }
  const packageRef = project.recommendation_package || null;
  const projectPackage = packageRef && maps.recommendationPackages.find((pkg) =>
    pkg.id === packageRef.id && pkg.version === packageRef.version
      && pkg.package_sha256 === packageRef.package_sha256);
  if (packageRef && !projectPackage) {
    throw new Error('Project recommendation package is missing or its SHA-256 changed.');
  }
  const imported = new Map();
  project.changes.forEach((change) => {
    const kind = String(change.kind || '');
    const id = String(change.id || '');
    if (kind === 'flag' || kind === 'patch') {
      if (typeof change.value !== 'boolean') {
        throw new Error('A project flag or patch change must have a boolean value.');
      }
      const item = mapItem(kind, id);
      if (!item) throw new Error(`Project item ${id || '(missing)'} is not in this XDF.`);
      const key = mapChangeKey(kind, id, 0, 0);
      if (imported.has(key)) throw new Error('Project contains duplicate changes to the same location.');
      if (kind === 'flag') {
        if (Number(change.expected_raw) !== Number(item.raw)) {
          throw new Error(`${item.title}: expected raw value no longer matches the loaded source.`);
        }
        imported.set(key, {
          ...change, key, id, kind: 'flag', title: item.title, units: '',
          mask: item.mask || '', before: Boolean(item.value), expected_raw: item.raw,
        });
      } else {
        const currentHex = (item.entries || []).map((e) => String(e.current_hex || '').toLowerCase());
        const expectedHex = Array.isArray(change.expected_hex) ? change.expected_hex.map((h) => String(h).toLowerCase()) : [];
        if (expectedHex.length !== currentHex.length || expectedHex.some((h, i) => h !== currentHex[i])) {
          throw new Error(`${item.title}: expected patch bytes no longer match the loaded source.`);
        }
        imported.set(key, {
          ...change, key, id, kind: 'patch', title: item.title, units: '',
          before: Boolean(item.applied), expected_hex: currentHex,
        });
      }
      return;
    }
    if (!['table', 'constant', 'axis'].includes(kind) || !Number.isFinite(Number(change.value))) {
      throw new Error('A project change has an invalid kind or value.');
    }
    const axis = kind === 'axis' ? String(change.axis || '') : '';
    const item = mapItem(kind, id, axis);
    const owner = kind === 'axis' ? mapItem('table', id) : item;
    if (!item || !owner) throw new Error(`Project item ${change.id || '(missing)'} is not in this XDF.`);
    const row = kind === 'axis' ? Number(change.index) : Number(change.row || 0);
    const col = Number(change.col || 0);
    const raw = kind === 'table' ? item.raw_values?.[row]?.[col]
      : kind === 'axis' ? item.raw_values?.[row] : item.raw;
    if (raw === undefined || change.expected_raw === null || change.expected_raw === undefined
        || !Number.isFinite(Number(change.expected_raw)) || Number(change.expected_raw) !== Number(raw)) {
      throw new Error(`${owner.title}: expected raw value no longer matches the loaded source.`);
    }
    const key = mapChangeKey(kind, id, row, col, axis);
    if (imported.has(key)) throw new Error('Project contains duplicate changes to the same location.');
    imported.set(key, {
      ...change, key, id, axis, index: kind === 'axis' ? row : null,
      title: kind === 'axis' ? `${owner.title} (${axis} axis)` : item.title,
      units: item.units || '',
      before: kind === 'table' ? item.values[row][col]
        : kind === 'axis' ? Number(item.values[row]) : item.value,
      expected_raw: raw,
      x: kind === 'table' ? String(item.x[col] ?? col) : '',
      y: kind === 'table' ? String(item.y[row] ?? row) : '',
    });
  });
  if (projectPackage && !mapChangesMatchPackage(projectPackage, [...imported.values()])) {
    throw new Error('Project changes no longer match its recommendation package lock.');
  }
  const importedMappings = [];
  for (const mapping of project.trace_mappings || []) {
    const table = mapItem('table', String(mapping.table_id || ''));
    if (!table) throw new Error(`Trace mapping table ${mapping.table_id || '(missing)'} is not in this XDF.`);
    const normalized = {};
    for (const axisName of ['x', 'y']) {
      const axisMapping = mapping[axisName] || {};
      const scale = Number(axisMapping.scale); const offset = Number(axisMapping.offset);
      if (!axisMapping.channel || !Number.isFinite(scale) || scale === 0 || !Number.isFinite(offset)) {
        throw new Error(`${table.title}: invalid ${axisName.toUpperCase()} live-trace mapping.`);
      }
      normalized[axisName] = { channel: String(axisMapping.channel), scale, offset };
    }
    importedMappings.push([mapTraceMappingKey(table), normalized]);
  }
  mutateMapChanges(() => { maps.changes = imported; });
  importedMappings.forEach(([key, mapping]) => maps.traceMappings.set(key, mapping));
  saveMapTraceMappings();
  maps.pendingLogProject = project.log || null;
  restoreProjectLogSettings();
  maps.activePackage = packageRef ? { ...packageRef } : null;
  if (projectPackage) {
    const packageIndex = maps.recommendationPackages.indexOf(projectPackage);
    $('#mapPackageSelect').value = String(packageIndex);
  } else {
    $('#mapPackageSelect').value = '';
  }
  const evidence = project.recommendation || {};
  if ($('#mapEvidenceMode')) {
    const modeVal = ['external', 'operator', 'dyno', 'afr-log'].includes(evidence.mode) ? evidence.mode : 'external';
    $('#mapEvidenceMode').value = modeVal;
    $('#mapEvidenceMode').dispatchEvent(new Event('change'));
  }
  $('#mapEvidenceTitle').value = evidence.title || '';
  $('#mapEvidenceUrl').value = evidence.url || '';
  $('#mapEvidenceRationale').value = evidence.rationale || '';
  $('#mapEvidenceQuote').value = evidence.quote || '';
  $('#mapChecksumProvider').value = projectProvider;
  renderChecksumProviderNote();
  $$('[data-trace-table]').forEach((panel) => {
    const table = mapItem('table', panel.dataset.traceTable);
    if (table) panel.outerHTML = mapTraceMappingHtml(table);
  });
  wireMapTraceMappings();
  updateMapLiveTrace();
  renderMapBuildState();
}

function renderMapBuildState() {
  if (typeof updateIdeChrome === 'function') updateIdeChrome();
  const source = maps.render?.source;
  const sourceBox = $('#mapBuildSource');
  if (!source) {
    sourceBox.className = 'gate-card warn';
    sourceBox.innerHTML = '<h4>No source loaded</h4><p>Render an image, or load the protected base map.</p>';
  } else {
    sourceBox.className = `gate-card ${source.is_base_map ? 'ok' : 'warn'}`;
    sourceBox.innerHTML = `<h4>${source.is_base_map
      ? 'Protected base map source' : 'Source is not the protected base map'}</h4>
      <p class="small"><code>${esc(source.path)}</code></p>
      <p class="small">sha256 ${esc(String(source.sha256 || '').slice(0, 32))}… ${source.is_base_map
        ? '· the immutable vault copy will not be changed'
        : '· the builder will require the extra non-base acknowledgement'}</p>`;
  }

  const changes = [...maps.changes.values()];
  const activePackage = maps.activePackage && maps.recommendationPackages.find((pkg) =>
    pkg.id === maps.activePackage.id && pkg.version === maps.activePackage.version
      && pkg.package_sha256 === maps.activePackage.package_sha256);
  const packageMatches = !activePackage || mapChangesMatchPackage(activePackage);
  const packageStatus = activePackage ? `<div class="gate-card ${packageMatches ? 'ok' : 'bad'}">
    <h4>${packageMatches ? 'Package-locked plan intact' : 'Package lock no longer matches'}</h4>
    <p class="small">${esc(activePackage.title)} ${esc(activePackage.version)} · <code>${esc(activePackage.package_sha256)}</code></p>
    <p class="small">${packageMatches
      ? 'The server will re-load this package and require exact XDF, evidence, raw locks, target values, and change count.'
      : 'Restage the package or choose “none” in the package selector before creating a different manual plan.'}</p></div>` : '';
  $('#mapBuildChanges').innerHTML = packageStatus + (changes.length ? `
    <div class="gate-card warn"><h4>${changes.length} staged change(s)</h4>
      <div class="table-wrap"><table class="data"><thead><tr>
        <th>Item</th><th>Cell</th><th>Before</th><th>Requested</th><th></th>
      </tr></thead><tbody>${changes.map((c) => `<tr>
        <td>${esc(c.title)}</td><td>${mapChangeLocation(c)}</td>
        <td>${esc(fmtValue(c.before))} ${esc(c.units)}</td>
        <td><b>${esc(fmtValue(c.value))}</b> ${esc(c.units)}</td>
        <td><button class="btn small" data-remove-map-change="${esc(c.key)}">Remove</button></td>
      </tr>`).join('')}</tbody></table></div></div>`
    : '<p class="muted small">No staged changes. Select values, then double-click or use a transformation tool.</p>');
  $$('[data-remove-map-change]').forEach((button) => {
    button.onclick = () => mutateMapChanges(() => {
      maps.changes.delete(button.dataset.removeMapChange);
    });
  });
  const selected = selectedMapCells();
  $('#mapSelectionCount').textContent = `${selected.length} ${selected.length === 1 ? 'value' : 'values'} selected`;
  ['mapSetBtn', 'mapAddBtn', 'mapPercentBtn', 'mapCopyBtn']
    .forEach((id) => { $(`#${id}`).disabled = !selected.length; });
  const oneTable = selected.length && new Set(
    selected.map((cell) => `${cell.kind}:${cell.id}`)).size === 1
    && selected[0].kind === 'table';
  $('#mapInterpolateRowsBtn').disabled = !oneTable;
  $('#mapInterpolateColsBtn').disabled = !oneTable;
  $('#mapSmoothBtn').disabled = !oneTable;
  $('#mapBlendBtn').disabled = !oneTable;
  $('#mapPasteBtn').disabled = !oneTable;
  $('#mapUndoBtn').disabled = !maps.undo.length;
  $('#mapRedoBtn').disabled = !maps.redo.length;
  $('#mapClearChangesBtn').disabled = !changes.length;
  $('#mapResearchPreviewBtn').disabled = !changes.length || !source || !maps.render?.xdf?.sha256;
  $('#mapExportProjectBtn').disabled = !source || !maps.render?.xdf?.sha256;
  const renderedName = String(maps.render?.xdf?.path || '').split(/[\\/]/).pop();
  const researchOnly = !!maps.byFile[renderedName]?.research_only;
  $('#mapBuildBtn').disabled = !changes.length || !source || !packageMatches
    || researchOnly || !checksumSelectionCompatible();
}

async function stageMapEdit(button) {
  if (!maps.render) return;
  const descriptor = mapCellDescriptor(button);
  if (!descriptor) return toast('That XDF item is no longer in the rendered source.', 'bad');
  const { kind, item, key } = descriptor;
  const original = descriptor.before;
  const staged = maps.changes.get(key);
  const current = staged ? staged.value : original;
  const cell = kind === 'table'
    ? `${descriptor.y} × ${descriptor.x}`
    : kind === 'axis' ? `${descriptor.axis.toUpperCase()} axis index ${descriptor.index}`
      : 'constant';
  const ready = await confirmDialog(
    `Change ${descriptor.title}`,
    `<p class="guide-intro">${esc(cell)} · ${esc(item.units || 'no units')}</p>
     ${item.description ? `<p class="muted small">${esc(item.description)}</p>` : ''}
     <p class="small">Current source value: <b>${esc(fmtValue(original))}</b>
       (raw ${esc(descriptor.raw)})</p>
     <label class="field"><span>Recommended value</span>
       <input type="number" id="mapEditValue" step="any" value="${esc(current)}"></label>
     <div class="guide-callout danger">Do not guess. Stage only a value supported by the recommendation source you will attach to this build.</div>`,
    'Stage change',
    { tone: 'danger' },
  );
  if (!ready) return;
  const value = Number($('#mapEditValue')?.value);
  if (!Number.isFinite(value)) return toast('The recommended value must be a finite number.', 'bad');
  const cellDescriptor = mapCellDescriptor(button);
  mutateMapChanges(() => setMapValue(cellDescriptor, value));
}

function wireMapTraceMappings() {
  $$('[data-trace-table]').forEach((panel) => {
    const table = mapItem('table', panel.dataset.traceTable);
    if (!table) return;
    const replacePanel = () => {
      const holder = document.createElement('div');
      holder.innerHTML = mapTraceMappingHtml(table);
      if (holder.firstElementChild) panel.replaceWith(holder.firstElementChild);
      wireMapTraceMappings();
    };
    $('[data-trace-save]', panel).onclick = () => {
      const mapping = {};
      const known = new Set(state.parameters.map((parameter) => parameter.key));
      for (const axisName of ['x', 'y']) {
        const channel = $(`[data-trace-channel="${axisName}"]`, panel).value;
        const scale = Number($(`[data-trace-scale="${axisName}"]`, panel).value);
        const offset = Number($(`[data-trace-offset="${axisName}"]`, panel).value);
        if (!channel || !known.has(channel)) {
          return toast(`${axisName.toUpperCase()} axis needs a currently validated live channel.`, 'bad');
        }
        if (!Number.isFinite(scale) || scale === 0 || !Number.isFinite(offset)) {
          return toast(`${axisName.toUpperCase()} mapping needs a finite, non-zero scale and finite offset.`, 'bad');
        }
        mapping[axisName] = { channel, scale, offset };
      }
      maps.traceMappings.set(mapTraceMappingKey(table), mapping);
      saveMapTraceMappings();
      Object.values(mapping).forEach((axisMapping) =>
        state.selectedChannels.add(axisMapping.channel));
      if ($('#channelList')) renderChannelPicker();
      replacePanel();
      updateMapLiveTrace();
      toast('Explicit trace mapping saved; both channels were added to live polling.', 'ok');
    };
    $('[data-trace-clear]', panel).onclick = () => {
      maps.traceMappings.delete(mapTraceMappingKey(table));
      saveMapTraceMappings();
      replacePanel();
      updateMapLiveTrace();
      toast('Live trace mapping cleared.', 'ok');
    };
  });
}

function wireMapEditors() {
  const buttons = $$('[data-map-kind]');
  buttons.forEach((button) => {
    const key = mapChangeKey(
      button.dataset.mapKind, button.dataset.mapId,
      Number(button.dataset.mapRow || 0), Number(button.dataset.mapCol || 0),
      button.dataset.mapAxis || '');
    button.dataset.mapChangeKey = key;
    if (!button.dataset.mapOriginal) button.dataset.mapOriginal = button.dataset.mapValue;
    button.onclick = (event) => selectMapCell(button, event);
    button.ondblclick = (event) => { event.preventDefault(); stageMapEdit(button); };
    button.onkeydown = (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        stageMapEdit(button);
        return;
      }
      const moves = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] };
      if (!moves[event.key] || button.dataset.mapKind !== 'table') return;
      event.preventDefault();
      const [dr, dc] = moves[event.key];
      const row = Number(button.dataset.mapRow) + dr;
      const col = Number(button.dataset.mapCol) + dc;
      const next = buttons.find((candidate) => candidate.dataset.mapKind === 'table'
        && candidate.dataset.mapId === button.dataset.mapId
        && Number(candidate.dataset.mapRow) === row
        && Number(candidate.dataset.mapCol) === col);
      if (next) {
        next.focus();
        selectMapCell(next, { shiftKey: event.shiftKey, ctrlKey: event.ctrlKey, metaKey: event.metaKey });
      }
    };
  });
  syncMapEditorButtons();
}

function parseMapLogCsv(text) {
  const records = [];
  let row = []; let field = ''; let quoted = false;
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (quoted) {
      if (char === '"' && text[index + 1] === '"') { field += '"'; index += 1; }
      else if (char === '"') quoted = false;
      else field += char;
    } else if (char === '"') quoted = true;
    else if (char === ',') { row.push(field.trim()); field = ''; }
    else if (char === '\n') { row.push(field.trim()); records.push(row); row = []; field = ''; }
    else if (char !== '\r') field += char;
  }
  row.push(field.trim());
  if (row.some((value) => value)) records.push(row);
  if (quoted) throw new Error('CSV has an unterminated quoted field.');
  const headers = records.shift()?.map((value) => value.trim()) || [];
  if (headers.length < 3 || new Set(headers).size !== headers.length || headers.some((value) => !value)) {
    throw new Error('CSV needs at least three unique, non-empty column headings.');
  }
  const rows = records.filter((values) => values.some((value) => value !== '')).map((values) =>
    Object.fromEntries(headers.map((header, index) => [header, values[index] ?? ''])));
  if (!rows.length) throw new Error('CSV has headings but no data rows.');
  if (rows.length > 200000) throw new Error('Log analysis is limited to 200000 rows.');
  return { headers, rows };
}

function renderMapLogControls() {
  const tableSelect = $('#mapLogTable');
  if (!tableSelect) return;
  const chosen = tableSelect.value;
  const tableOptionsHtml = (maps.render?.tables || []).map((table) =>
    `<option value="${esc(table.id)}">${esc(table.title)} · ${esc(table.y_units)} × ${esc(table.x_units)}</option>`).join('');
  tableSelect.innerHTML = tableOptionsHtml;
  if ([...tableSelect.options].some((option) => option.value === chosen)) tableSelect.value = chosen;
  const targetTableSelect = $('#mapLogTargetTable');
  if (targetTableSelect) {
    const prevTargetTable = targetTableSelect.value;
    const afrCandidate = (maps.render?.tables || []).find((t) =>
      /afr|target.*fuel|air.*fuel/i.test(`${t.title} ${t.units || ''}`));
    targetTableSelect.innerHTML = '<option value="">— choose a 2D target AFR table —</option>' + tableOptionsHtml;
    if (prevTargetTable && [...targetTableSelect.options].some((o) => o.value === prevTargetTable)) {
      targetTableSelect.value = prevTargetTable;
    } else if (afrCandidate) {
      targetTableSelect.value = afrCandidate.id;
    }
  }
  const syncTargetModeFields = () => {
    const mode = $('#mapLogTargetMode')?.value || 'channel';
    $('#mapLogTargetColField')?.classList.toggle('hidden', mode !== 'channel');
    $('#mapLogTargetConstField')?.classList.toggle('hidden', mode !== 'constant');
    $('#mapLogTargetTableField')?.classList.toggle('hidden', mode !== 'table');
  };
  if ($('#mapLogTargetMode')) {
    $('#mapLogTargetMode').onchange = syncTargetModeFields;
    syncTargetModeFields();
  }
  const options = maps.logHeaders.map((header) => `<option value="${esc(header)}">${esc(header)}</option>`).join('');
  const previous = Object.fromEntries(['mapLogX', 'mapLogY', 'mapLogMeasured', 'mapLogTarget', 'mapLogTime']
    .map((id) => [id, $(`#${id}`).value]));
  ['mapLogX', 'mapLogY', 'mapLogMeasured', 'mapLogTarget'].forEach((id) => {
    $(`#${id}`).innerHTML = '<option value="">— choose a column —</option>' + options;
  });
  $('#mapLogTime').innerHTML = '<option value="">— no time alignment —</option>' + options;
  const choose = (id, expressions) => {
    const select = $(`#${id}`);
    if (previous[id] && [...select.options].some((option) => option.value === previous[id])) {
      select.value = previous[id]; return;
    }
    const match = maps.logHeaders.find((header) => expressions.some((expression) => expression.test(header)));
    if (match) select.value = match;
  };
  choose('mapLogX', [/rpm/i, /speed/i]);
  choose('mapLogY', [/throttle/i, /tps/i, /^tp$/i, /load/i, /pressure/i, /map/i]);
  // These inputs are AFR, not lambda. Cylinder-specific AFR1/AFR2 must be
  // selected by the operator after checking the chosen table's cylinder.
  choose('mapLogMeasured', [/measured.*afr/i, /afr.*measured/i, /wideband.*afr/i, /^afr$/i]);
  choose('mapLogTarget', [/target.*afr/i, /command.*afr/i, /^(?:set|desired)[ _-]*afr$/i]);
  choose('mapLogTime', [/^time$/i, /timestamp/i, /^time[_ ]?(s|ms)$/i, /elapsed/i]);
  const setTimeControlState = () => {
    const disabled = !$('#mapLogTime').value;
    ['mapLogTimeUnit', 'mapLogDelay', 'mapLogSettle', 'mapLogDuration', 'mapLogGap', 'mapLogXRate', 'mapLogYRate']
      .forEach((id) => { $(`#${id}`).disabled = disabled; });
  };
  $('#mapLogTime').onchange = setTimeControlState;
  setTimeControlState();
  $('#mapLogAnalyzeBtn').disabled = !maps.render || !maps.logRows.length || maps.changes.size > 0;
  $('#mapLogStageBtn').disabled = !(maps.logAnalysis?.proposals || []).length;
}

function drawMapLogOverlay(report) {
  $$('.map-value.log-overlay').forEach((cell) => {
    cell.classList.remove('log-overlay'); cell.style.removeProperty('--log-error');
    if (cell.dataset.logOriginalTitle !== undefined) {
      cell.title = cell.dataset.logOriginalTitle; delete cell.dataset.logOriginalTitle;
    }
  });
  (report?.cells || []).forEach((overlay) => {
    const cell = $$('.map-value').find((candidate) => candidate.dataset.mapId === report.table.id
      && Number(candidate.dataset.mapRow) === overlay.row && Number(candidate.dataset.mapCol) === overlay.col);
    if (!cell) return;
    cell.dataset.logOriginalTitle = cell.title;
    cell.classList.add('log-overlay');
    cell.style.setProperty('--log-error', `${Math.max(-15, Math.min(15, overlay.correction_percent))}`);
    cell.title += ` · log: ${overlay.samples} samples, AFR ${overlay.measured_afr}/${overlay.target_afr}, proposal ${overlay.correction_percent}%`;
  });
}

function tuningTipsHtml(render) {
  const family = String(render.xdf?.title || '').match(/\b(15M|15P|15RC|16M|5AM|59M|7SM|MIUG3|11MP|MBC1)\b/i)?.[1]?.toUpperCase() || 'this ECU';
  const names = (render.tables || []).map((t) => `${t.title} ${t.category || ''}`.toLowerCase());
  const has = (...words) => names.some((name) => words.some((word) => name.includes(word)));
  const tips = [];
  if (has('fuel', 'injection', 'lambda', 'afr')) tips.push('<b>Fuel tables:</b> change only after confirming the table axes and units. Use a measured wideband log, let the engine reach operating temperature, and make small, reversible changes. Closed-loop areas may be corrected by the ECU rather than following the table directly.');
  if (has('ignition', 'spark', 'advance')) tips.push('<b>Ignition tables:</b> treat these as high-risk. Do not add advance without load/RPM data and knock control evidence; verify hot and cold behavior separately. Never use a spark table from another ECU family just because the dimensions match.');
  if (has('idle', 'target', 'stepper', 'throttle')) tips.push('<b>Idle and throttle:</b> solve air leaks, throttle-stop position, synchronization, and sensor calibration before editing targets. An idle target is not a substitute for mechanical setup.');
  if (has('limiter', 'rev')) tips.push('<b>Limiters:</b> leave the factory ceiling in place unless the engine build, valve train, oiling, and instrumentation support a documented change. A higher RPM limit increases mechanical risk, not just performance.');
  if (has('lambda', 'o2', 'closed')) tips.push('<b>Lambda control:</b> distinguish open-loop enrichment from closed-loop correction. A commanded value and measured AFR are different signals; log both before proposing a correction.');
  if (!tips.length) tips.push(`<b>${esc(family)} definition:</b> start with identification, units, axes, and a protected backup. This definition exposes locations; it does not prove that a generic tuning value is safe for every motorcycle using this ECU.`);
  tips.push('<b>For every change:</b> preserve the original image, document hardware and fuel, review the exact diff, and validate checksum handling. No value is recommended here without configuration-specific evidence.');
  return `<div class="map-tips"><h4>Helpful tuning tips</h4><p class="muted small">Context from the loaded definition and established calibration practice. These are guardrails, not canned values.</p><ul>${tips.map((tip) => `<li>${tip}</li>`).join('')}</ul></div>`;
}

function renderMapsResult(render) {
  mapRenderRequestId += 1;
  invalidateLogAnalysis();
  invalidateResearchPreview();
  const meta = render.xdf || {};
  maps.render = render;
  maps.logRenderXdf = $('#xdfSelect').value;
  if (render.source?.path) $('#mapsImagePath').value = render.source.path;
  maps.logRenderInputs = JSON.stringify([$('#mapsImagePath').value.trim(), $('#mapsAddressBase').value.trim(), maps.logRenderXdf]);
  maps.changes.clear();
  maps.selection.clear();
  maps.selectionAnchor = null;
  maps.undo = [];
  maps.redo = [];
  maps.preview = null;
  maps.logAnalysis = null;
  maps.pendingLogProject = null;
  maps.activePackage = null;
  maps.lastDoc = {
    title: `${meta.title || 'Maps'} — rendered tables`,
    html: mapsDoc(`${meta.title || 'Maps'} — rendered tables`,
      `<p class="meta">${esc(render.image ? '' : '')}${render.tables.length} table(s), `
      + `${render.constants.length} constant(s) · image ${(render.image_size / 1024).toFixed(0)} KiB`
      + (render.address_base ? ` · address base 0x${render.address_base.toString(16)} (region read)` : '')
      + `</p>`
      + mapsTablesHtml(render.tables)
      + (render.constants.length ? `<h2>Constants</h2><table><thead><tr><th>Constant</th><th>Value</th><th>Units</th></tr></thead><tbody>`
        + render.constants.map((c) => `<tr><td>${esc(c.title)}</td><td>${esc(fmtValue(c.value))}</td><td>${esc(c.units)}</td></tr>`).join('')
        + '</tbody></table>' : '')),
  };
  const constants = render.constants?.length ? `
    <details class="xdf-section-constants"><summary>Constants (${render.constants.length})</summary>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Constant</th><th>Category</th><th>Value</th><th>Address</th></tr></thead>
        <tbody>${render.constants.map((c) => `
          <tr><td>${esc(c.title)}</td><td>${esc(c.category)}</td>
              <td><button class="map-value" type="button" data-map-kind="constant"
                data-map-id="${esc(c.id)}" data-map-title="${esc(c.title)}"
                data-map-row="0" data-map-col="0"
                data-map-raw="${esc(c.raw)}" data-map-value="${esc(c.value)}"
                aria-label="${esc(c.title)}: ${esc(fmtValue(c.value))} ${esc(c.units)}"
                title="Stage a sourced change to ${esc(c.title)}">${esc(fmtValue(c.value))}</button>
                ${esc(c.units)}</td>
              <td><code>${esc(c.address)}</code></td></tr>`).join('')}
        </tbody></table></div></details>` : '';
  const flagsHtml = render.flags?.length ? `
    <details class="xdf-section-flags"><summary>Flags &amp; Switches (${render.flags.length})</summary>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Flag / Switch</th><th>Category</th><th>State</th><th>Mask · Address</th></tr></thead>
        <tbody>${render.flags.map((f) => `
          <tr><td>${esc(f.title)}${f.description ? `<div class="muted small">${esc(f.description)}</div>` : ''}</td>
              <td>${esc(f.category)}</td>
              <td><button class="map-value flag-toggle-btn" type="button"
                data-flag-id="${esc(f.id)}" data-flag-original="${f.value ? 'true' : 'false'}"
                aria-pressed="${f.value ? 'true' : 'false'}"
                aria-label="Toggle ${esc(f.title)}"
                title="Toggle ${esc(f.title)}">${f.value ? 'ON (1)' : 'OFF (0)'}</button></td>
              <td><code>${esc(f.mask)}</code> @ <code>${esc(f.address)}</code></td></tr>`).join('')}
        </tbody></table></div></details>` : '';
  const patchesHtml = render.patches?.length ? `
    <details class="xdf-section-patches"><summary>Binary Patches (${render.patches.length})</summary>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Patch</th><th>Category</th><th>Current State</th><th>Actions</th><th>Address · Entries</th></tr></thead>
        <tbody>${render.patches.map((p) => `
          <tr data-patch-card="${esc(p.id)}">
            <td><b>${esc(p.title)}</b>${p.description ? `<div class="muted small">${esc(p.description)}</div>` : ''}</td>
            <td>${esc(p.category)}</td>
            <td><span class="pill ${p.applied ? 'ok' : p.state === 'mismatch' ? 'warn' : 'ghost'}">${esc(p.state)}</span><span class="small" data-patch-staged></span></td>
            <td><div class="toolbar">
              <button type="button" class="btn small" data-patch-id="${esc(p.id)}" data-patch-action="apply" ${(!p.can_apply && p.state !== 'mismatch') ? 'disabled' : ''}>Stage Apply</button>
              <button type="button" class="btn small" data-patch-id="${esc(p.id)}" data-patch-action="revert" ${!p.can_revert ? 'disabled' : ''}>Stage Revert</button>
            </div></td>
            <td><code>${esc(p.address)}</code> · ${p.entry_count} span(s)</td>
          </tr>`).join('')}
        </tbody></table></div></details>` : '';
  const flagCountSummary = render.flags?.length ? ` · ${render.flags.length} flag(s)` : '';
  const patchCountSummary = render.patches?.length ? ` · ${render.patches.length} patch(es)` : '';
  $('#mapsOut').innerHTML = mapsResultToolbar() + `
    <div class="gate-card ok">
      <h4>${esc(meta.title || 'Definitions')}</h4>
      <p class="small">${esc(meta.description || '')}</p>
      <p class="muted small">${render.tables.length} table(s) · ${render.constants.length} constant(s)${flagCountSummary}${patchCountSummary}
        · image ${(render.image_size / 1024).toFixed(0)} KiB</p>
    </div>`
    + mapsNotices(render)
    + tuningTipsHtml(render)
    + `<div class="map-navigator"><div><span class="section-kicker">CALIBRATION EXPLORER</span><h3>Tables <span class="muted" id="mapTableCount">${render.tables.length} available</span></h3></div>
       <label><span class="sr-only">Search table names or categories</span><input id="mapTableSearch" type="search" placeholder="Search tables or categories…" autocomplete="off"></label></div>`
    + render.tables.map((t, i) => `
      <details class="map-table-entry" data-map-search="${esc(`${t.title} ${t.category || ''}`.toLowerCase())}" ${i === 0 ? 'open' : ''}>
        <summary>${esc(t.title)}
          <span class="muted small"> — ${esc(t.category)} · ${esc(t.units)} · ${t.rows}×${t.cols} · <code>${esc(t.address)}</code></span>
        </summary>${mapsTableHtml(t)}</details>`).join('')
    + constants
    + flagsHtml
    + patchesHtml;
  $$('[data-flag-id]').forEach((btn) => {
    btn.onclick = () => {
      const flag = mapItem('flag', btn.dataset.flagId);
      if (!flag) return;
      const key = mapChangeKey('flag', flag.id, 0, 0);
      const current = maps.changes.has(key) ? Boolean(maps.changes.get(key).value) : Boolean(flag.value);
      const next = !current;
      mutateMapChanges(() => {
        if (next === Boolean(flag.value)) maps.changes.delete(key);
        else {
          maps.changes.set(key, {
            key, kind: 'flag', id: flag.id, expected_raw: flag.raw,
            before: Boolean(flag.value), value: next,
            title: flag.title, units: '', mask: flag.mask || '',
          });
        }
      });
    };
  });
  $$('[data-patch-action]').forEach((btn) => {
    btn.onclick = async () => {
      const patch = mapItem('patch', btn.dataset.patchId);
      if (!patch) return;
      const wantApply = btn.dataset.patchAction === 'apply';
      let allowBaseMismatch = false;
      if (wantApply && patch.state === 'mismatch') {
        const ok = await confirmDialog(
          `Apply ${patch.title} despite base mismatch?`,
          `<p>The bytes currently in this image do not match the XDF patch's declared stock basedata or patchdata. Applying will overwrite ${patch.entry_count} span(s).</p>`,
          'Stage patch with mismatch override', { tone: 'danger' },
        );
        if (!ok) return;
        allowBaseMismatch = true;
      }
      const key = mapChangeKey('patch', patch.id, 0, 0);
      const expectedHex = (patch.entries || []).map((e) => String(e.current_hex || '').toLowerCase());
      mutateMapChanges(() => {
        if (wantApply === Boolean(patch.applied) && patch.state !== 'mismatch') {
          maps.changes.delete(key);
        } else {
          maps.changes.set(key, {
            key, kind: 'patch', id: patch.id, expected_hex: expectedHex,
            before: Boolean(patch.applied), value: wantApply,
            allow_base_mismatch: allowBaseMismatch,
            title: patch.title, units: '',
          });
        }
      });
    };
  });
  $('#mapTableSearch').oninput = (event) => {
    const query = event.target.value.trim().toLowerCase();
    let visible = 0;
    $$('#mapsOut .map-table-entry').forEach((entry) => {
      const matches = !query || entry.dataset.mapSearch.includes(query);
      entry.hidden = !matches;
      if (matches) visible += 1;
    });
    $('#mapTableCount').textContent = `${visible} of ${render.tables.length} shown`;
  };
  wireMapsToolbar();
  wireMapEditors();
  wireMapTraceMappings();
  renderMapBuildState();
  renderMapLogControls();
  renderChecksumProviderNote();
  $('#mapPackageStageBtn').disabled = !selectedRecommendationPackage();
  updateMapLiveTrace();
}

$('#mapsRefreshBtn').onclick = loadXdfs;

$('#mapsBaseBtn').onclick = async () => {
  const xdf = $('#xdfSelect').value;
  if (!xdf) return toast('Choose the definition for this ECU first.', 'bad');
  const request = beginMapRender();
  const addressBase = $('#mapsAddressBase').value.trim() || null;
  $('#mapsOut').innerHTML = `<p class="muted" data-map-render-request="${request.id}">Loading the protected base map…</p>`;
  try {
    const result = await api('/api/maps/render', {
      method: 'POST', body: { use_base_map: true, region: 'flash', xdf, address_base: addressBase },
    });
    if (!mapRenderRequestCurrent(request)) return discardMapRender(request);
    renderMapsResult(result);
    toast('Protected base map loaded. Select values, then edit or transform them.', 'ok');
  } catch (err) {
    if (!mapRenderRequestCurrent(request)) return discardMapRender(request);
    $('#mapsOut').innerHTML = `<div class="gate-card bad"><h4>Could not load base map</h4><p>${esc(err.message)}</p></div>`;
  }
};

$('#mapClearChangesBtn').onclick = () => mutateMapChanges(() => maps.changes.clear());

$('#mapSetBtn').onclick = () => transformMapSelection('set');
$('#mapAddBtn').onclick = () => transformMapSelection('add');
$('#mapPercentBtn').onclick = () => transformMapSelection('percent');
$('#mapInterpolateRowsBtn').onclick = () => interpolateMapSelection('rows');
$('#mapInterpolateColsBtn').onclick = () => interpolateMapSelection('cols');
$('#mapSmoothBtn').onclick = smoothMapSelection;
$('#mapBlendBtn').onclick = blendMapSelection;
$('#mapCopyBtn').onclick = copyMapSelection;
$('#mapPasteBtn').onclick = pasteMapSelection;
$('#mapUndoBtn').onclick = () => {
  if (!maps.undo.length) return;
  maps.redo.push(mapChangesSnapshot());
  restoreMapChanges(maps.undo.pop());
};
$('#mapRedoBtn').onclick = () => {
  if (!maps.redo.length) return;
  maps.undo.push(mapChangesSnapshot());
  restoreMapChanges(maps.redo.pop());
};
$('#mapExportProjectBtn').onclick = () => {
  const project = mapProject();
  if (!/^[a-f0-9]{64}$/i.test(project.xdf.sha256)) return toast('The XDF content hash is unavailable; project export is disabled.', 'bad');
  const stem = ($('#xdfSelect').value || 'map').replace(/\.xdf$/i, '');
  download(`guzzionboard-${stem}-${Date.now()}.tune.json`,
    JSON.stringify(project, null, 2), 'application/json');
};
$('#mapImportProjectBtn').onclick = () => $('#mapProjectFile').click();
$('#mapProjectFile').onchange = async (event) => {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file) return;
  try {
    importMapProject(JSON.parse(await file.text()));
    toast('Map project loaded and checked against this source.', 'ok');
  } catch (err) { toast(`Project refused: ${err.message}`, 'bad'); }
};

$('#mapResearchPreviewBtn').onclick = async () => {
  const source = maps.render?.source;
  if (!source || !maps.render?.xdf?.sha256 || !maps.changes.size) return;
  const out = $('#mapResearchPreviewOut');
  out.innerHTML = '<p class="muted small">Computing research-only edit preview…</p>';
  const version = ++researchPreviewVersion;
  const selectedXdf = $('#xdfSelect').value;
  try {
    const body = {
      xdf: $('#xdfSelect').value, path: source.path, use_base_map: !!source.is_base_map,
      region: 'flash', address_base: maps.render.address_base,
      expected_source_sha256: source.sha256, expected_xdf_sha256: maps.render.xdf.sha256,
      changes: [...maps.changes.values()].map((change) => ({ ...change })),
    };
    const result = await api('/api/maps/research-preview', { method: 'POST', body });
    if (version !== researchPreviewVersion || selectedXdf !== $('#xdfSelect').value) return;
    const rows = result.changes.slice(0, 40).map((c) => `<tr><td>${esc(c.title)}</td>
      <td>${mapChangeLocation(c)}</td><td>${esc(fmtValue(c.before))}</td>
      <td>${esc(fmtValue(c.requested))}</td><td>${esc(fmtValue(c.after))} ${esc(c.units)}</td></tr>`).join('');
    out.innerHTML = `<div class="gate-card warn"><h4>Research preview · no image saved</h4>
      <p class="small">${esc(result.warning)}</p><p class="small">Source SHA-256 <code>${esc(result.source.sha256)}</code><br>
      XDF SHA-256 <code>${esc(result.xdf.sha256)}</code><br>
      Candidate bytes SHA-256 (no checksum repair) <code>${esc(result.candidate_sha256)}</code></p>
      <p class="small">${result.changes.length} change(s); ${result.changes.filter((c) => c.quantized).length} quantized. XDF checksum declarations: ${esc(result.declared_checksums.join(', ') || 'none (does not prove no checksum exists)')}.</p>
      <div class="table-wrap"><table class="data"><thead><tr><th>Item</th><th>Cell</th><th>Before</th><th>Requested</th><th>Stored</th></tr></thead><tbody>${rows}</tbody></table></div>
      ${result.changes.length > 40 ? '<p class="small">Showing the first 40 changes.</p>' : ''}
      ${!isHostedDemo() && maps.buellHandoff?.isCurrent() && maps.buellHandoff.path === result.source.path && maps.buellHandoff.sha256 === result.source.sha256 && maps.buellHandoff.xdf === selectedXdf ? '<button class="btn danger" id="buellMapExportBtn">Save reviewed copy for Buell write review…</button><p class="small">No ECU is contacted. The subsequent review only accepts source-defined fuel/spark and axis bytes, not page zero.</p>' : ''}
      ${!isHostedDemo() && maps.rusefiHandoff?.isCurrent() && maps.rusefiHandoff.path === result.source.path && maps.rusefiHandoff.sha256 === result.source.sha256 ? '<button class="btn danger" id="rusefiMapExportBtn">Save reviewed copy for rusEFI write review…</button><p class="small">No ECU is contacted. The page and user-selected XDF are not verified for fitment.</p>' : ''}
      ${!isHostedDemo() && result.honda_checksum_candidates?.length ? `<div class="gate-card warn"><h4>Honda checksum candidates · research only</h4><p>Matching bytes are not ECU identification or fitment proof. Review the source, ID, layout, checksum location and output hash. Only the displayed whole-file byte sum will be adjusted; no ECU is contacted.</p>${result.honda_checksum_candidates.map((c, index) => `<p class="small"><b>${esc(c.part)}</b> · ID ${esc(c.ecm_id)} · Source ${esc(c.source)} · ID position 0x${c.id_offset.toString(16).toUpperCase()} (${esc(c.id_basis)}) · assumed start 0x${c.read_start.toString(16).toUpperCase()}<br>Checksum byte 0x${c.checksum_offset.toString(16).toUpperCase()}: ${c.before} → ${c.after}<br>Corrected SHA-256 <code>${esc(c.output_sha256)}</code>${c.conflict ? `<br><b>Source conflict:</b> ${esc(c.conflict)}` : ''}${c.commented ? '<br>Association is commented out in one source table.' : ''}<br><button class="btn danger" data-honda-checksum-export="${index}">Export corrected research copy…</button></p>`).join('')}</div>` : ''}
      ${!isHostedDemo() && result.ecu_checksum_candidates?.length ? `<div class="gate-card warn"><h4>ECU image checksum candidates · research only</h4><p>The unedited source image matched a verified structural checksum layout. Review the family, tested models, checksum byte diffs, caveat and corrected SHA-256 before exporting a local copy.</p>${result.ecu_checksum_candidates.map((c, index) => `<p class="small"><b>${esc(c.label)}</b> (<code>${esc(c.family)}</code>) · Reference models: ${esc(c.tested)}<br>${c.byte_changes.length ? c.byte_changes.map((b) => `Offset <code>${esc(b.offset)}</code> (${b.length} B): <code>${esc(b.before_hex)}</code> → <code>${esc(b.after_hex)}</code>`).join(' · ') : 'Checksum already satisfied by edited bytes'}<br>Corrected SHA-256 <code>${esc(c.output_sha256)}</code><br><b>Caveat:</b> ${esc(c.caveat)}<br><button class="btn danger" data-ecu-checksum-export="${index}">Export corrected research copy…</button></p>`).join('')}</div>` : ''}
      ${!isHostedDemo() && [0x4000, 0x28000].includes(result.source.bytes)
        ? '<button class="btn danger" id="harleyResearchExportBtn">Export reviewed Delphi research copy…</button>' : ''}
      ${!isHostedDemo() ? `<div class="toolbar"><label class="inline">Editable file start <input id="researchRegionStart" size="12" placeholder="e.g. 0x4000"></label>
        <label class="inline">End, exclusive <input id="researchRegionEnd" size="12" placeholder="e.g. 0x8000"></label>
        <button class="btn danger" id="userResearchExportBtn">Export within my file range…</button></div>
        <p class="muted small">For other ECU images, enter the intended file offsets (decimal or hex). The range is your assertion, not auto-detected fitment. The result remains research only, not flash-ready.</p>` : ''}</div>`;
    const buellExport = $('#buellMapExportBtn');
    if (buellExport) buellExport.onclick = async () => {
      const handoff = maps.buellHandoff;
      if (!handoff?.isCurrent()) return toast('Buell read is no longer current.', 'bad');
      const targetBefore = handoff.snapshotTarget();
      const accepted = await confirmDialog('Save Buell research copy for review?',
        '<p>The reviewed edits will be saved as a separate copy; the whole image is the selected research range. This does not contact the ECM, establish fitment or authorize writing. The next review checks permitted fuel/spark and axis changes; live writing needs another explicit confirmation.</p>',
        'Save copy for review', {tone:'danger'});
      if (!accepted || version !== researchPreviewVersion || selectedXdf !== $('#xdfSelect').value || maps.buellHandoff !== handoff || !handoff.isCurrent()) return;
      buellExport.disabled = true;
      try {
        const saved = await api('/api/maps/research-export', {method:'POST', body:{
          ...body, region_start:0, region_end:result.source.bytes,
          expected_candidate_sha256:result.candidate_sha256, accept_research_only:true,
        }});
        if (version !== researchPreviewVersion || maps.buellHandoff !== handoff || !handoff.isCurrent()) return;
        const attached = handoff.onSaved(saved.path, targetBefore);
        out.insertAdjacentHTML('beforeend', `<div class="gate-card warn"><h4>Buell research copy saved for write review</h4><p class="small">Image: <code>${esc(saved.path)}</code><br>Manifest: <code>${esc(saved.manifest_path)}</code><br>SHA-256: <code>${esc(saved.manifest.output_sha256)}</code></p><p>${attached ? 'Edited path filled in the Buell panel.' : 'The edited path changed during export and was preserved; enter the saved path manually if desired.'} Return to the Buell panel to acknowledge risks and review differences. No ECM write was sent.</p></div>`);
      } catch (err) { if (version === researchPreviewVersion) toast(`Buell research export refused: ${err.message}`, 'bad'); }
      finally { if (version === researchPreviewVersion) buellExport.disabled = false; }
    };
    const rusefiExport = $('#rusefiMapExportBtn');
    if (rusefiExport) rusefiExport.onclick = async () => {
      const handoff = maps.rusefiHandoff;
      if (!handoff?.isCurrent()) return toast('rusEFI read is no longer current.', 'bad');
      const targetBefore = handoff.snapshotTarget();
      const accepted = await confirmDialog('Save rusEFI research copy for review?',
        '<p>Save the reviewed edits as a separate page-zero copy. The entire page is the selected research range. Your XDF, values, fitment and checksums are not verified. No ECU is contacted; write and burn require a separate review and confirmation.</p>',
        'Save copy for review', {tone:'danger'});
      if (!accepted || version !== researchPreviewVersion || selectedXdf !== $('#xdfSelect').value || maps.rusefiHandoff !== handoff || !handoff.isCurrent()) return;
      rusefiExport.disabled = true;
      try {
        const saved = await api('/api/maps/research-export', {method:'POST', body:{
          ...body, region_start:0, region_end:result.source.bytes,
          expected_candidate_sha256:result.candidate_sha256, accept_research_only:true,
        }});
        if (version !== researchPreviewVersion || maps.rusefiHandoff !== handoff || !handoff.isCurrent()) return;
        const attached = handoff.onSaved(saved.path, targetBefore);
        out.insertAdjacentHTML('beforeend', `<div class="gate-card warn"><h4>rusEFI research copy saved</h4><p class="small">Image: <code>${esc(saved.path)}</code><br>Manifest: <code>${esc(saved.manifest_path)}</code><br>SHA-256: <code>${esc(saved.manifest.output_sha256)}</code></p><p>${attached ? 'Edited path filled in the rusEFI panel.' : 'The edited path changed during export and was preserved; enter the saved path manually if desired.'} Return to rusEFI to acknowledge risks and review differences. No write or burn was sent.</p></div>`);
      } catch (err) { if (version === researchPreviewVersion) toast(`rusEFI research export refused: ${err.message}`, 'bad'); }
      finally { if (version === researchPreviewVersion) rusefiExport.disabled = false; }
    };
    out.querySelectorAll('[data-honda-checksum-export]').forEach(button => {
      button.onclick = async () => {
        const candidate = result.honda_checksum_candidates[Number(button.dataset.hondaChecksumExport)];
        if (!candidate) return;
        const accepted = await confirmDialog('Export Honda checksum research copy?',
          `<p>For candidate <b>${esc(candidate.part)}</b> / <code>${esc(candidate.ecm_id)}</code>, export the reviewed edits and adjust only the byte at <code>0x${candidate.checksum_offset.toString(16).toUpperCase()}</code> so the file sum is zero. The whole file is the selected edit range. Fitment, other checksums and signatures are not verified; this is <b>not flash-ready</b>. The original stays unchanged and no ECU is contacted.</p>`,
          'Export corrected research copy', {tone:'danger'});
        if (!accepted || version !== researchPreviewVersion || selectedXdf !== $('#xdfSelect').value) return;
        button.disabled = true;
        try {
          const saved = await api('/api/maps/research-export', { method:'POST', body:{
            ...body, region_start:0, region_end:result.source.bytes,
            expected_candidate_sha256:result.candidate_sha256, accept_research_only:true,
            honda_checksum_ecm_id:candidate.ecm_id, confirm_honda_checksum:true,
            expected_checksum_output_sha256:candidate.output_sha256,
          }});
          if (version !== researchPreviewVersion) return;
          out.insertAdjacentHTML('beforeend', `<div class="gate-card warn"><h4>Honda research copy saved · not flash-ready</h4><p class="small">Image: <code>${esc(saved.path)}</code><br>Manifest: <code>${esc(saved.manifest_path)}</code><br>SHA-256: <code>${esc(saved.manifest.output_sha256)}</code></p><p class="small">Only the selected checksum byte was adjusted; other checksums, fitment and signatures remain unverified. No ECU was contacted.</p></div>`);
        } catch (err) { if (version === researchPreviewVersion) toast(`Honda research export refused: ${err.message}`, 'bad'); }
        finally { if (version === researchPreviewVersion) button.disabled = false; }
      };
    });
    out.querySelectorAll('[data-ecu-checksum-export]').forEach((button) => {
      button.onclick = async () => {
        const candidate = result.ecu_checksum_candidates[Number(button.dataset.ecuChecksumExport)];
        if (!candidate) return;
        const accepted = await confirmDialog('Export ECU checksum research copy?',
          `<p>For <b>${esc(candidate.label)}</b> (<code>${esc(candidate.family)}</code>), export the reviewed edits and update only its checksum field(s).<br><b>Caveat:</b> ${esc(candidate.caveat)}<br>This copy remains <b>research-only and not flash-ready</b>. The original file stays untouched and no ECU is contacted.</p>`,
          'Export corrected research copy', { tone: 'danger' });
        if (!accepted || version !== researchPreviewVersion || selectedXdf !== $('#xdfSelect').value) return;
        button.disabled = true;
        try {
          const saved = await api('/api/maps/research-export', { method: 'POST', body: {
            ...body, region_start: 0, region_end: result.source.bytes,
            expected_candidate_sha256: result.candidate_sha256, accept_research_only: true,
            ecu_checksum_family: candidate.family, confirm_ecu_checksum: true,
            expected_checksum_output_sha256: candidate.output_sha256,
          } });
          if (version !== researchPreviewVersion) return;
          out.insertAdjacentHTML('beforeend', `<div class="gate-card warn"><h4>ECU research copy saved · not flash-ready</h4><p class="small">Image: <code>${esc(saved.path)}</code><br>Manifest: <code>${esc(saved.manifest_path)}</code><br>SHA-256: <code>${esc(saved.manifest.output_sha256)}</code></p><p class="small">${esc(candidate.caveat)} No ECU was contacted.</p></div>`);
        } catch (err) { if (version === researchPreviewVersion) toast(`ECU research export refused: ${err.message}`, 'bad'); }
        finally { if (version === researchPreviewVersion) button.disabled = false; }
      };
    });
    const userExport = $('#userResearchExportBtn');
    if (userExport) userExport.onclick = async () => {
      const start = $('#researchRegionStart').value.trim();
      const end = $('#researchRegionEnd').value.trim();
      if (!/^(?:0x[0-9a-f]+|[0-9]+)$/i.test(start) || !/^(?:0x[0-9a-f]+|[0-9]+)$/i.test(end)) {
        return toast('Enter the beginning and exclusive end as decimal or hexadecimal file offsets.', 'bad');
      }
      const accepted = await confirmDialog('Export research copy for this file range?',
        `<p>You selected file offsets <code>${esc(start)}</code> to <code>${esc(end)}</code> (end exclusive). `
        + 'The range and definition are your assertion, not proof of ECU fitment. No ECU is contacted, '
        + 'and checksums and signatures are not repaired. This output is <b>not flash-ready</b>.</p>',
        'Export research copy');
      if (!accepted || version !== researchPreviewVersion || selectedXdf !== $('#xdfSelect').value) return;
      userExport.disabled = true;
      try {
        const saved = await api('/api/maps/research-export', { method: 'POST', body: {
          ...body, region_start: start, region_end: end,
          expected_candidate_sha256: result.candidate_sha256, accept_research_only: true,
        } });
        if (version !== researchPreviewVersion) return;
        out.insertAdjacentHTML('beforeend', `<div class="gate-card warn"><h4>Research copy saved · not flash-ready</h4>
          <p class="small">Image: <code>${esc(saved.path)}</code><br>Manifest: <code>${esc(saved.manifest_path)}</code><br>
          SHA-256: <code>${esc(saved.manifest.output_sha256)}</code></p>
          <p class="small">No ECU was contacted and no checksum was repaired.</p></div>`);
      } catch (err) {
        if (version === researchPreviewVersion) toast(`Research export refused: ${err.message}`, 'bad');
      } finally { if (version === researchPreviewVersion) userExport.disabled = false; }
    };
    const exportButton = $('#harleyResearchExportBtn');
    if (exportButton) exportButton.onclick = async () => {
      const handoff = maps.harleyHandoff;
      const handoffMatches = handoff?.isCurrent() && result.source.bytes === 0x4000 &&
        handoff.path === result.source.path && handoff.sha256 === result.source.sha256;
      const targetBefore = handoffMatches ? handoff.snapshotTarget() : null;
      const accepted = await confirmDialog('Export Delphi research copy?',
        '<p>This uses the source-described Delphi 16 KiB tune layout, not automatic bike identification. '
        + 'Fitment, checksums, signatures and ECU writing are not established. '
        + 'The output is a research copy and is <b>not flash-ready</b>; the original remains unchanged.</p>',
        'Export research copy');
      if (!accepted || version !== researchPreviewVersion || selectedXdf !== $('#xdfSelect').value) return;
      exportButton.disabled = true;
      try {
        const saved = await api('/api/maps/harley-research-export', { method: 'POST', body: {
          ...body, expected_candidate_sha256: result.candidate_sha256, accept_research_only: true,
        } });
        if (version !== researchPreviewVersion) return;
        const attached = handoffMatches && maps.harleyHandoff === handoff && handoff.isCurrent()
          ? handoff.onSaved(saved.path, targetBefore) : false;
        out.insertAdjacentHTML('beforeend', `<div class="gate-card warn"><h4>Research copy saved · not flash-ready</h4>
          <p class="small">Image: <code>${esc(saved.path)}</code><br>Manifest: <code>${esc(saved.manifest_path)}</code><br>
          SHA-256: <code>${esc(saved.manifest.output_sha256)}</code></p>
          <p class="small">No ECU was contacted and no checksum was repaired. ${attached ? 'Edited tune path filled for Harley write review.' : handoffMatches ? 'The read or edited path changed; the saved path was not attached.' : ''}</p></div>`);
      } catch (err) {
        if (version === researchPreviewVersion) toast(`Research export refused: ${err.message}`, 'bad');
      } finally { if (version === researchPreviewVersion) exportButton.disabled = false; }
    };
  } catch (err) {
    if (version !== researchPreviewVersion || selectedXdf !== $('#xdfSelect').value) return;
    out.innerHTML = `<div class="gate-card bad"><h4>Research preview refused</h4><p class="small">${esc(err.message)}</p></div>`;
  }
};

if ($('#mapEvidenceMode')) {
  const syncEvidenceModeUi = () => {
    const mode = $('#mapEvidenceMode').value || 'external';
    const urlLabel = $('#mapEvidenceUrlLabel');
    const urlInput = $('#mapEvidenceUrl');
    if (urlLabel) {
      urlLabel.textContent = mode === 'external'
        ? 'Source URL'
        : 'Source URL (optional for custom/dyno/log builds)';
    }
    if (urlInput) {
      urlInput.placeholder = mode === 'external'
        ? 'https://…'
        : 'https://… (optional — leave blank for local dyno/log/operator notes)';
    }
  };
  $('#mapEvidenceMode').addEventListener('change', syncEvidenceModeUi);
  syncEvidenceModeUi();
}

$('#mapBuildBtn').onclick = async () => {
  const source = maps.render?.source;
  const changes = [...maps.changes.values()];
  if (!source || !changes.length) return toast('Load a map and stage at least one change.', 'bad');
  if (!source.sha256 || !maps.render.xdf?.sha256 || !mapLogRenderInputsMatch())
    return toast('Render the selected source and definition again before building.', 'bad');
  const rendered = maps.render;
  const version = mapLogVersion;
  const changesSignature = JSON.stringify(mapChangesSnapshot());
  const buildInputs = () => JSON.stringify(['mapAckCheck', 'mapNonBaseAccept', 'mapEvidenceMode',
    'mapEvidenceTitle', 'mapEvidenceUrl', 'mapEvidenceRationale', 'mapEvidenceQuote',
    'mapChecksumProvider', 'mapPackageSelect'].map((id) => {
    const element = $(`#${id}`);
    return element?.type === 'checkbox' ? element.checked : element?.value;
  }));
  const inputSignature = buildInputs();
  const buildStillCurrent = () => version === mapLogVersion && rendered === maps.render &&
    mapLogRenderInputsMatch() && changesSignature === JSON.stringify(mapChangesSnapshot()) &&
    inputSignature === buildInputs();
  if (!$('#mapAckCheck').checked) {
    return toast('Review and accept the liability acknowledgement before building.', 'bad');
  }
  if (!source.is_base_map && !$('#mapNonBaseAccept').checked) {
    return toast('A non-base source needs the additional source acknowledgement.', 'bad');
  }
  const evidenceMode = $('#mapEvidenceMode')?.value || 'external';
  const evidenceUrl = $('#mapEvidenceUrl').value.trim();
  const urlRequired = evidenceMode === 'external';
  const urlValid = evidenceUrl ? /^https?:\/\/[^/]+/i.test(evidenceUrl) : !urlRequired;
  if ($('#mapEvidenceTitle').value.trim().length < 3
      || $('#mapEvidenceRationale').value.trim().length < 10
      || !urlValid) {
    return toast(
      urlRequired
        ? 'Add a source title, inspectable HTTP(S) URL, and applicability rationale.'
        : 'Add a build title (≥3 chars), local applicability rationale (≥10 chars), and either leave URL blank or enter a valid HTTP(S) URL.',
      'bad',
    );
  }
  const activePackage = maps.activePackage && maps.recommendationPackages.find((pkg) =>
    pkg.id === maps.activePackage.id && pkg.version === maps.activePackage.version
      && pkg.package_sha256 === maps.activePackage.package_sha256);
  if (maps.activePackage && (!activePackage || !mapChangesMatchPackage(activePackage))) {
    return toast('The package-locked plan changed. Restage it or detach the package first.', 'bad');
  }
  const body = {
    xdf: $('#xdfSelect').value,
    path: source.path,
    use_base_map: !!source.is_base_map,
    expected_source_sha256: source.sha256,
    expected_xdf_sha256: maps.render.xdf.sha256,
    region: 'flash',
    address_base: maps.render.address_base,
    checksum_provider: $('#mapChecksumProvider').value || null,
    recommendation_package: activePackage ? maps.activePackage : null,
    changes,
    accept_non_base_source: $('#mapNonBaseAccept').checked,
    acknowledgement: maps.build?.acknowledgement || '',
    recommendation: {
      mode: evidenceMode,
      title: $('#mapEvidenceTitle').value,
      url: $('#mapEvidenceUrl').value,
      rationale: $('#mapEvidenceRationale').value,
      quote: $('#mapEvidenceQuote').value,
    },
  };
  $('#mapBuildOut').innerHTML = '<p class="muted">Quantizing values and building a review diff…</p>';
  let preview;
  try {
    preview = await api('/api/maps/preview', { method: 'POST', body });
  } catch (err) {
    $('#mapBuildOut').innerHTML = `<div class="gate-card bad"><h4>Preview refused</h4><p class="small">${esc(err.message)}</p></div>`;
    return;
  }
  if (!buildStillCurrent()) {
    $('#mapBuildOut').innerHTML = '<div class="gate-card warn">Map inputs changed during preview; preview again.</div>';
    return;
  }
  maps.preview = preview;
  const quantized = preview.changes.filter((change) => change.quantized).length;
  const rows = preview.changes.slice(0, 40).map((change) => `<tr>
    <td>${esc(change.title)}</td>
    <td>${mapChangeLocation(change)}</td>
    <td>${esc(fmtValue(change.before))}</td><td>${esc(fmtValue(change.requested))}</td>
    <td><b>${esc(fmtValue(change.after))}</b> ${esc(change.units)}</td>
  </tr>`).join('');
  const ready = await confirmDialog(
    'Review the exact tuning plan',
    `<p class="guide-intro">No file has been written. These are the values that the XDF can actually store.</p>
     <div class="preview-scroll"><table class="data"><thead><tr>
       <th>Item</th><th>Cell</th><th>Before</th><th>Requested</th><th>Stored</th>
     </tr></thead><tbody>${rows}</tbody></table></div>
     ${preview.changes.length > 40 ? `<p class="small muted">First 40 of ${preview.changes.length} changes shown; export the project for the complete plan.</p>` : ''}
     <p class="small">${preview.changes.length} change(s) · ${quantized} quantized · output sha256
       <code>${esc(preview.output_sha256.slice(0, 24))}…</code></p>
     ${preview.recommendation_package ? `<p class="small"><b>Server-verified package:</b>
       ${esc(preview.recommendation_package.title)} ${esc(preview.recommendation_package.version)} ·
       <code>${esc(preview.recommendation_package.package_sha256)}</code></p>` : ''}
     ${preview.checksum_provider ? `<details><summary>Checksum plugin byte review ·
       ${esc(preview.checksum_provider.changed_bytes)} changed byte(s)</summary>
       <p class="small"><b>${esc(preview.checksum_provider.name)} ${esc(preview.checksum_provider.version)}</b> ·
       plugin <code>${esc(preview.checksum_provider.plugin_sha256)}</code> · ${esc(preview.checksum_provider.status)}</p>
       <div class="preview-scroll"><table class="data"><thead><tr><th>Offset</th><th>Length</th><th>Before</th><th>After</th></tr></thead><tbody>
       ${preview.checksum_provider.byte_changes.map((change) => `<tr><td><code>${esc(change.offset)}</code></td>
         <td>${esc(change.length)}</td><td><code>${esc(change.before_hex)}</code></td><td><code>${esc(change.after_hex)}</code></td></tr>`).join('')}
       </tbody></table></div></details>` : ''}
     ${(!preview.checksum_provider && (preview.checksum_declarations || []).length)
       ? `<div class="gate-card warn">
     <h4>This definition labels a checksum this app cannot compute</h4>
     <p class="small">${preview.checksum_declarations.filter((item) => !item.is_complement)
       .map((item) => `${esc(item.title)} at <code>0x${Number(item.address).toString(16).toUpperCase()}</code>${item.size_bits ? ` (${Number(item.size_bits)}-bit)` : ''}`)
       .join(' · ')}</p>
     <p class="small">The definition names where the value lives but not how it is calculated, and no checksum family here covers this one. The built file's checksum value is unchanged from the source and unverified: check it with a tool that knows this ECU before programming.</p>
   </div>` : ''}
     <div class="guide-callout danger">Incorrect fuel, ignition, lambda, idle, or limiter values can damage the engine or make the motorcycle unsafe. Recommendation evidence is traceable, not endorsed.</div>`,
    'Accept plan and build file',
    { tone: 'danger' },
  );
  if (!ready) {
    $('#mapBuildOut').innerHTML = '<div class="gate-card warn"><h4>Plan previewed; no file built</h4><p class="small">Change the staged values or build again when the plan is ready.</p></div>';
    return;
  }
  if (!buildStillCurrent()) {
    $('#mapBuildOut').innerHTML = '<div class="gate-card warn">Map inputs changed during review; preview again.</div>';
    return;
  }
  body.expected_plan_sha256 = preview.plan_sha256;
  $('#mapBuildOut').innerHTML = '<p class="muted">Building the reviewed map file…</p>';
  try {
    const result = await api('/api/maps/build', { method: 'POST', body });
    if (!buildStillCurrent()) {
      $('#mapBuildOut').innerHTML = `<div class="gate-card warn"><h4>File built; current work preserved</h4><p class="small">Inputs changed while the build was running. The earlier reviewed file was saved at <code>${esc(result.path)}</code>; it was not staged in the current editor.</p></div>`;
      return;
    }
    $('#imagePath').value = result.path;
    $('#mapsDiffPath').value = result.path;
    const quantized = (result.changes || []).filter((c) => c.quantized).length;
    $('#mapBuildOut').innerHTML = `<div class="gate-card ok">
      <h4>Modified map built — source unchanged</h4>
      <p class="small"><code>${esc(result.path)}</code></p>
      <p class="small">${result.changes.length} explicit change(s) · sha256
        ${esc(String(result.image?.checksums?.sha256 || '').slice(0, 32))}…</p>
      ${quantized ? `<p class="small">${quantized} value(s) were quantized to the nearest raw value; review the exact stored values below.</p>` : ''}
      ${result.manifest?.recommendation_package ? `<p class="small"><b>Package provenance recorded:</b>
        ${esc(result.manifest.recommendation_package.id)} ${esc(result.manifest.recommendation_package.version)} ·
        <code>${esc(result.manifest.recommendation_package.package_sha256)}</code></p>` : ''}
      ${result.manifest?.checksum_provider ? `<p class="small"><b>Checksum plugin recorded:</b>
        ${esc(result.manifest.checksum_provider.id)} ${esc(result.manifest.checksum_provider.version)} ·
        ${esc(result.manifest.checksum_provider.changed_bytes)} changed byte(s) ·
        <code>${esc(result.manifest.checksum_provider.plugin_sha256)}</code></p>` : ''}
      <p class="small">The build is now in the Validate/Write image field. Building did not enable programming.</p>
      <div class="toolbar">
        <button type="button" class="btn small" data-stage-built="ecu">Stage in ECU Write Gate</button>
        <button type="button" class="btn small" data-stage-built="harley">Stage for Harley Delphi Write</button>
        <button type="button" class="btn small" data-stage-built="buell">Stage for Buell EEPROM Write</button>
        <button type="button" class="btn small" data-stage-built="rusefi">Stage for rusEFI Write</button>
      </div>
    </div>
    <details open><summary>Review exact build changes</summary>
      <div class="table-wrap"><table class="data"><thead><tr>
        <th>Item</th><th>Cell</th><th>Before</th><th>Requested</th><th>Stored</th><th>Raw</th>
      </tr></thead><tbody>${result.changes.map((c) => `<tr>
        <td>${esc(c.title)}</td><td>${mapChangeLocation(c)}</td>
        <td>${esc(fmtValue(c.before))}</td><td>${esc(fmtValue(c.requested))}</td>
        <td><b>${esc(fmtValue(c.after))}</b> ${esc(c.units)}</td>
        <td><code>${esc(c.before_raw)} → ${esc(c.after_raw)}</code></td>
      </tr>`).join('')}</tbody></table></div>
      <p class="muted small">Named diff: ${(result.diff?.tables || []).length} table(s), ${(result.diff?.constants || []).length} constant(s)${(result.diff?.flags || []).length ? `, ${result.diff.flags.length} flag(s)` : ''}${(result.diff?.patches || []).length ? `, ${result.diff.patches.length} patch(es)` : ''}. Source and output paths are prefilled in the Diff controls above.</p>
    </details>`;
    $$('#mapBuildOut [data-stage-built]').forEach((stageBtn) => {
      stageBtn.onclick = () => {
        const dest = stageBtn.dataset.stageBuilt;
        if (dest === 'ecu') {
          $('#imagePath').value = result.path;
          renderWriteGate();
          $('#writePanel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
          toast('Built map staged in ECU Validate & Write Gate.', 'ok');
          return;
        }
        const mapDest = {
          harley: { input: '#hdMemEdited', details: '#hdMemWritePanel', panel: '#harleyMemory' },
          buell: { input: '#buellWriteEdited', details: '#buellWriteDetails', panel: '#buellPanel' },
          rusefi: { input: '#rusefiTuneEdited', details: '#rusefiWriteDetails', panel: '#rusefiReadPanel' },
        }[dest];
        if (!mapDest) return;
        $('.nav[data-view="tools"]')?.click();
        const inputEl = $(mapDest.input);
        if (inputEl) {
          inputEl.value = result.path;
          inputEl.dispatchEvent(new Event('input', { bubbles: true }));
          inputEl.dispatchEvent(new Event('change', { bubbles: true }));
        }
        const detailsEl = $(mapDest.details);
        if (detailsEl && detailsEl.tagName === 'DETAILS') detailsEl.open = true;
        $(mapDest.panel)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        toast(`Built map staged in ${stageBtn.textContent.replace(/^Stage for /, '')}.`, 'ok');
      };
    });
    maps.changes.clear();
    renderMapsResult(maps.render);
    renderWriteGate();
    toast('New map built. Validate and review its diff before any write.', 'ok');
  } catch (err) {
    $('#mapBuildOut').innerHTML = `<div class="gate-card bad"><h4>Build refused</h4><p class="small">${esc(err.message)}</p></div>`;
  }
};

function packageChangeIdentity(change) {
  const kind = String(change.kind || '');
  if (kind === 'table') return `${kind}:${change.id}:${Number(change.row)}:${Number(change.col)}`;
  if (kind === 'axis') return `${kind}:${change.id}:${change.axis}:${Number(change.index)}`;
  return `${kind}:${change.id}`;
}

function mapChangesMatchPackage(pkg, changes = [...maps.changes.values()]) {
  if (!pkg || changes.length !== pkg.changes.length) return false;
  const current = new Map(changes.map((change) =>
    [packageChangeIdentity(change), change]));
  if (current.size !== pkg.changes.length) return false;
  return pkg.changes.every((expected) => {
    const actual = current.get(packageChangeIdentity(expected));
    return actual && Number(actual.expected_raw) === Number(expected.expected_raw)
      && Math.abs(Number(actual.value) - Number(expected.value)) <= 1e-12;
  });
}

function selectedRecommendationPackage() {
  const value = $('#mapPackageSelect').value;
  return value === '' ? null : maps.recommendationPackages[Number(value)] || null;
}

$('#mapPackageSelect').onchange = () => {
  maps.activePackage = null;
  const available = Boolean(selectedRecommendationPackage());
  $('#mapPackageReviewBtn').disabled = !available;
  $('#mapPackageStageBtn').disabled = !available || !maps.render;
  $('#mapPackageOut').innerHTML = '';
  renderMapBuildState();
};

$('#mapPackageReviewBtn').onclick = () => {
  const pkg = selectedRecommendationPackage();
  if (!pkg) return;
  const validation = (kind) => pkg.validation?.[kind]?.status || 'not-provided';
  $('#mapPackageOut').innerHTML = `<div class="gate-card warn"><h4>${esc(pkg.title)} · ${esc(pkg.version)}</h4>
    <p class="small"><b>Unendorsed package:</b> ${esc(pkg.id)} · SHA-256 <code>${esc(pkg.package_sha256 || 'not recorded')}</code></p>
    <p class="small"><b>Fitment:</b> ${esc(pkg.fitment.motorcycle)} · ${esc(pkg.fitment.ecu_family)} · ${esc(pkg.fitment.hardware)}<br>${esc(pkg.fitment.configuration)}</p>
    <p class="small"><b>XDF lock:</b> ${esc(pkg.xdf.filename)} · <code>${esc(pkg.xdf.sha256)}</code></p>
    <p class="small"><b>Changes:</b> ${pkg.changes.length} · <b>Real ECU:</b> ${esc(validation('real_ecu'))} · <b>Dyno:</b> ${esc(validation('dyno'))}</p>
    <p class="small"><b>Maintainers:</b> ${pkg.maintainers.map((maintainer) =>
      `<a href="${esc(maintainer.url)}" target="_blank" rel="noopener">${esc(maintainer.name)}</a>`).join(' · ')}</p>
    ${(pkg.evidence || []).map((source) => `<p class="small"><b>Evidence:</b> <a href="${esc(source.url)}" target="_blank" rel="noopener">${esc(source.title)}</a><br>${esc(source.rationale)}</p>`).join('')}
    <p class="muted small">Package metadata and maintainer claims are validated for structure, not endorsed or independently proven by GuzziOnBoard.</p></div>`;
};

$('#mapPackageStageBtn').onclick = async () => {
  const pkg = selectedRecommendationPackage();
  if (!pkg || !maps.render) return toast('Render the exact source map before staging a package.', 'bad');
  const renderedFilename = String(maps.render.xdf?.path || '').split(/[\\/]/).pop();
  if (renderedFilename !== pkg.xdf.filename || maps.render.xdf?.sha256 !== pkg.xdf.sha256) {
    return toast('Package refused: the rendered XDF filename or SHA-256 does not match its lock.', 'bad');
  }
  const packageFamily = String(pkg.fitment.ecu_family || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  if (benchFamilies().length && !benchFamilies().some((family) => packageFamily.includes(family))) {
    return toast('Package refused: its ECU-family fitment does not match the bike on the bench.', 'bad');
  }
  const bike = `${maps.vehicle?.make || ''} ${maps.vehicle?.model || ''}`.toLowerCase().replace(/[^a-z0-9]/g, '');
  const packageBike = String(pkg.fitment.motorcycle || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  if (bike && packageBike && !bike.includes(packageBike) && !packageBike.includes(bike)) {
    return toast('Package refused: its named motorcycle does not match the current selection.', 'bad');
  }
  const hardwareValues = Object.entries(maps.render.image?.identity || {})
    .filter(([key, value]) => /hardware/i.test(key) && String(value).trim())
    .map(([, value]) => String(value).toUpperCase().replace(/[^A-Z0-9]/g, ''));
  const packageHardware = String(pkg.fitment.hardware || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  if (!hardwareValues.length) {
    return toast('Package refused: the rendered source has no recorded hardware identity.', 'bad');
  }
  if (!hardwareValues.some((known) => known.includes(packageHardware) || packageHardware.includes(known))) {
    return toast('Package refused: its hardware fitment does not match the rendered source identity.', 'bad');
  }
  const staged = [];
  try {
    pkg.changes.forEach((change) => {
      const kind = change.kind; const axis = change.axis || '';
      const item = mapItem(kind, change.id, axis);
      const owner = kind === 'axis' ? mapItem('table', change.id) : item;
      if (!item || !owner) throw new Error(`Package item ${change.id} is absent from this XDF.`);
      const row = kind === 'axis' ? Number(change.index) : Number(change.row || 0);
      const col = Number(change.col || 0);
      const raw = kind === 'table' ? item.raw_values?.[row]?.[col]
        : kind === 'axis' ? item.raw_values?.[row] : item.raw;
      if (Number(raw) !== Number(change.expected_raw)) {
        throw new Error(`${owner.title}: source raw value does not match the package lock.`);
      }
      const before = kind === 'table' ? item.values[row][col]
        : kind === 'axis' ? Number(item.values[row]) : item.value;
      if (Number(before) === Number(change.value)) {
        throw new Error(`${owner.title}: package target is unchanged from the source.`);
      }
      staged.push({
        key: mapChangeKey(kind, change.id, row, col, axis), kind, id: change.id,
        axis, index: kind === 'axis' ? row : null, row, col, item, before, raw,
        value: before, title: kind === 'axis' ? `${owner.title} (${axis} axis)` : item.title,
        units: item.units || '',
        x: kind === 'table' ? String(item.x[col] ?? col) : '',
        y: kind === 'table' ? String(item.y[row] ?? row) : '',
        target: Number(change.value),
      });
    });
  } catch (err) { return toast(`Package refused: ${err.message}`, 'bad'); }
  const ready = await confirmDialog(
    'Stage an unendorsed recommendation package',
    `<p class="guide-intro">${esc(pkg.title)} proposes ${staged.length} source-locked changes.</p>
     <p class="small"><b>Declared configuration:</b> ${esc(pkg.fitment.configuration)}</p>
     <p class="small"><b>Physical evidence:</b> real ECU ${esc(pkg.validation.real_ecu.status)} · dyno ${esc(pkg.validation.dyno.status)}</p>
     <div class="guide-callout danger">Confirm the hardware, engine, intake, exhaust, fuel, and operating conditions yourself. A package's provenance and validation are maintainer claims, not GuzziOnBoard endorsements.</div>`,
    'Stage locked changes', { tone: 'danger' },
  );
  if (!ready) return;
  mutateMapChanges(() => staged.forEach((cell) => setMapValue(cell, cell.target)));
  maps.activePackage = {
    id: pkg.id, version: pkg.version, package_sha256: pkg.package_sha256,
  };
  const source = pkg.evidence[0];
  $('#mapEvidenceTitle').value = source.title;
  $('#mapEvidenceUrl').value = source.url;
  $('#mapEvidenceRationale').value = source.rationale;
  renderMapBuildState();
  toast('Package changes staged with their source locks. Preview and review every stored value.', 'ok');
};

const MAP_LOG_SETTINGS = ['mapLogTable', 'mapLogX', 'mapLogY', 'mapLogMeasured', 'mapLogTarget',
  'mapLogTime', 'mapLogTimeUnit', 'mapLogDelay', 'mapLogSettle', 'mapLogDuration',
  'mapLogGap', 'mapLogXRate', 'mapLogYRate', 'mapLogMinSamples', 'mapLogCap', 'mapLogStddev'];
let mapLogVersion = 0;
let mapLogFileVersion = 0;
function invalidateLogAnalysis(message = true) {
  const wasActive = !!maps.logAnalysis || $('#mapLogOut').textContent.includes('Binning in-range');
  mapLogVersion += 1;
  maps.logAnalysis = null;
  drawMapLogOverlay(null);
  $('#mapLogStageBtn').disabled = true;
  if (message && wasActive) $('#mapLogOut').textContent = 'Analysis inputs changed; analyze the log again.';
  if ($('#mapLogAnalyzeBtn')) $('#mapLogAnalyzeBtn').disabled = !maps.render || !maps.logRows.length || maps.changes.size > 0;
}

[...MAP_LOG_SETTINGS, 'mapLogTargetMode', 'mapLogTargetConst', 'mapLogTargetTable',
  'xdfSelect', 'mapsImagePath', 'mapsAddressBase', 'imagePath'].forEach((id) => {
  const element = $(`#${id}`);
  element?.addEventListener('input', () => invalidateLogAnalysis());
  element?.addEventListener('change', () => invalidateLogAnalysis());
});
function currentMapRenderInputs() {
  return JSON.stringify([$('#xdfSelect').value, $('#mapsImagePath').value.trim(),
    $('#imagePath').value.trim(), $('#mapsAddressBase').value.trim()]);
}
function beginMapRender() {
  invalidateLogAnalysis();
  return { id: ++mapRenderRequestId, version: mapLogVersion, render: maps.render,
    inputs: currentMapRenderInputs(), changes: JSON.stringify(mapChangesSnapshot()) };
}
function mapRenderRequestCurrent(request) {
  return request.id === mapRenderRequestId && request.version === mapLogVersion &&
    request.render === maps.render && request.inputs === currentMapRenderInputs() &&
    request.changes === JSON.stringify(mapChangesSnapshot());
}
function discardMapRender(request) {
  const pending = $(`#mapsOut [data-map-render-request="${request.id}"]`);
  if (pending) pending.textContent = 'Map inputs changed during rendering; render again.';
}
function mapLogRenderInputsMatch() {
  return maps.logRenderInputs === JSON.stringify([$('#mapsImagePath').value.trim(),
    $('#mapsAddressBase').value.trim(), $('#xdfSelect').value]);
}
function mapLogSettings() {
  const base = Object.fromEntries(MAP_LOG_SETTINGS.map((id) => [id, $(`#${id}`).value]));
  if ($('#mapLogTargetMode')) base.mapLogTargetMode = $('#mapLogTargetMode').value;
  if ($('#mapLogTargetConst')) base.mapLogTargetConst = $('#mapLogTargetConst').value;
  if ($('#mapLogTargetTable')) base.mapLogTargetTable = $('#mapLogTargetTable').value;
  return base;
}
function restoreProjectLogSettings() {
  const pending = maps.pendingLogProject;
  if (!pending) return;
  if (!maps.logMeta || pending.sha256 !== maps.logMeta.sha256) {
    $('#mapLogSummary').textContent = 'Project log settings waiting for the exact original CSV (SHA-256 must match).';
    return;
  }
  const settings = pending.settings;
  const available = MAP_LOG_SETTINGS.every((id) => {
    const element = $(`#${id}`); const value = settings[id];
    if (typeof value !== 'string' || value.length > 1000) return false;
    return element.tagName !== 'SELECT' || [...element.options].some((option) => option.value === value);
  });
  if (!available) {
    $('#mapLogSummary').textContent = 'Project log settings do not match the loaded table or CSV columns; map them manually.';
    maps.pendingLogProject = null;
    return;
  }
  MAP_LOG_SETTINGS.forEach((id) => { $(`#${id}`).value = settings[id]; });
  if (typeof settings.mapLogTargetMode === 'string' && $('#mapLogTargetMode')) {
    $('#mapLogTargetMode').value = settings.mapLogTargetMode;
    $('#mapLogTargetMode').dispatchEvent(new Event('change'));
  }
  if (typeof settings.mapLogTargetConst === 'string' && $('#mapLogTargetConst')) {
    $('#mapLogTargetConst').value = settings.mapLogTargetConst;
  }
  if (typeof settings.mapLogTargetTable === 'string' && $('#mapLogTargetTable')
      && [...$('#mapLogTargetTable').options].some((o) => o.value === settings.mapLogTargetTable)) {
    $('#mapLogTargetTable').value = settings.mapLogTargetTable;
  }
  maps.pendingLogProject = null;
  $('#mapLogSummary').textContent = `${maps.logMeta.name} · ${maps.logRows.length} row(s) · project settings restored (SHA-256 matched)`;
}

window.guzziLoadJetDriveOverlay = ({ headers, rows, sampleCount = 0 } = {}) => {
  if (!Array.isArray(headers) || headers.length < 2 || !Array.isArray(rows) || !rows.length) {
    toast('JetDrive capture needs at least one complete multi-channel frame to populate the AFR overlay.', 'bad');
    return;
  }
  mapLogFileVersion += 1;
  invalidateLogAnalysis(false);
  maps.logHeaders = headers;
  maps.logRows = rows;
  maps.logMeta = null;
  maps.logAnalysis = null;
  $('.nav[data-view="firmware"]')?.click();
  const logDetails = $('details.map-log-tools');
  if (logDetails) logDetails.open = true;
  if ($('#mapLogTimeUnit')) $('#mapLogTimeUnit').value = 'milliseconds';
  $('#mapLogSummary').textContent = `JetDrive capture · ${rows.length} aligned frame(s) from ${sampleCount} sample(s) · ${headers.length} columns`;
  $('#mapLogOut').innerHTML = '';
  renderMapLogControls();
  if ($('#mapLogTime') && headers.includes('timestamp_ms')) {
    $('#mapLogTime').value = 'timestamp_ms';
    $('#mapLogTime').dispatchEvent(new Event('change'));
  }
  if (!$('#mapLogTarget').value && $('#mapLogTargetMode')) {
    $('#mapLogTargetMode').value = ($('#mapLogTargetTable')?.value) ? 'table' : 'constant';
    $('#mapLogTargetMode').dispatchEvent(new Event('change'));
  }
  logDetails?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  toast('JetDrive capture pivoted into Map AFR Overlay. Confirm axes and target AFR before analyzing.', 'ok');
};

$('#mapLogFile').onchange = async () => {
  const file = $('#mapLogFile').files?.[0];
  if (!file) return;
  const fileVersion = ++mapLogFileVersion;
  invalidateLogAnalysis(false);
  maps.logRows = []; maps.logHeaders = []; maps.logMeta = null;
  $('#mapLogOut').innerHTML = '';
  renderMapLogControls();
  try {
    const bytes = await file.arrayBuffer();
    const parsed = parseMapLogCsv(new TextDecoder('utf-8').decode(bytes));
    const digest = globalThis.crypto?.subtle
      ? await crypto.subtle.digest('SHA-256', bytes) : null;
    if (fileVersion !== mapLogFileVersion) return;
    maps.logMeta = digest ? { name: file.name, sha256: [...new Uint8Array(digest)]
      .map((byte) => byte.toString(16).padStart(2, '0')).join('') } : null;
    maps.logHeaders = parsed.headers;
    maps.logRows = parsed.rows;
    maps.logAnalysis = null;
    $('#mapLogSummary').textContent = `${file.name} · ${parsed.rows.length} row(s) · ${parsed.headers.length} columns`;
    $('#mapLogOut').innerHTML = '';
    renderMapLogControls();
    restoreProjectLogSettings();
    toast('Offline log loaded. Map each required column before analysis.', 'ok');
  } catch (err) {
    if (fileVersion !== mapLogFileVersion) return;
    maps.logRows = []; maps.logHeaders = []; maps.logAnalysis = null; maps.logMeta = null;
    $('#mapLogSummary').textContent = 'No usable log loaded.';
    renderMapLogControls();
    toast(err.message, 'bad');
  }
};

$('#mapLogAnalyzeBtn').onclick = async () => {
  if (!maps.render?.source || !maps.logRows.length) return toast('Render a source map and load a CSV first.', 'bad');
  if (maps.changes.size) return toast('Clear staged map changes before analyzing the source map.', 'bad');
  if (!maps.render.source.sha256 || !maps.render.xdf?.sha256) return toast('Render a source and definition with hashes before analysis.', 'bad');
  if (!mapLogRenderInputsMatch()) return toast('Render the selected source and definition again before analysis.', 'bad');
  invalidateLogAnalysis(false);
  $('#mapLogOut').innerHTML = '';
  const version = mapLogVersion;
  const rendered = maps.render;
  const settings = JSON.stringify(mapLogSettings());
  const timeColumn = $('#mapLogTime').value;
  const measured = $('#mapLogMeasured').value;
  const targetMode = $('#mapLogTargetMode')?.value || 'channel';
  const target = $('#mapLogTarget').value;
  const targetConst = Number($('#mapLogTargetConst')?.value);
  const targetTable = $('#mapLogTargetTable')?.value || '';
  if (!$('#mapLogX').value || !$('#mapLogY').value) {
    return toast('Choose the X and Y log columns to match the selected table axes.', 'bad');
  }
  if (!measured) {
    return toast('Choose an explicit Measured AFR log column.', 'bad');
  }
  if (targetMode === 'channel' && (!target || measured === target)) {
    return toast('Measured AFR and target AFR must be separate, explicit log columns.', 'bad');
  }
  if (targetMode === 'constant' && (!Number.isFinite(targetConst) || targetConst < 9 || targetConst > 22)) {
    return toast('Target AFR constant must be between 9.0 and 22.0.', 'bad');
  }
  if (targetMode === 'table' && !targetTable) {
    return toast('Choose a 2D target AFR table from the loaded XDF.', 'bad');
  }
  const targetPayload = targetMode === 'constant'
    ? { target_afr_constant: targetConst }
    : targetMode === 'table'
      ? { target_afr_table: targetTable }
      : { target_afr_channel: target };
  $('#mapLogOut').innerHTML = '<p class="muted small">Binning in-range log samples…</p>';
  try {
    const report = await api('/api/maps/analyze-log', {
      method: 'POST',
      body: {
        path: maps.render.source.path,
        expected_source_sha256: maps.render.source.sha256,
        expected_xdf_sha256: maps.render.xdf.sha256,
        xdf: $('#xdfSelect').value,
        address_base: maps.render.address_base || null,
        table: $('#mapLogTable').value,
        rows: maps.logRows,
        x_channel: $('#mapLogX').value,
        y_channel: $('#mapLogY').value,
        measured_afr_channel: measured,
        ...targetPayload,
        min_samples: Number($('#mapLogMinSamples').value),
        max_correction_percent: Number($('#mapLogCap').value),
        max_afr_stddev: Number($('#mapLogStddev').value),
        time_channel: timeColumn,
        timestamp_unit: $('#mapLogTimeUnit').value,
        wideband_delay_ms: Number($('#mapLogDelay').value),
        settle_time_ms: Number($('#mapLogSettle').value),
        max_time_gap_ms: Number($('#mapLogGap').value),
        min_cell_duration_ms: Number($('#mapLogDuration').value),
        max_x_rate_per_s: $('#mapLogXRate').value === '' ? null : Number($('#mapLogXRate').value),
        max_y_rate_per_s: $('#mapLogYRate').value === '' ? null : Number($('#mapLogYRate').value),
      },
    });
    if (version !== mapLogVersion || rendered !== maps.render || maps.changes.size ||
        settings !== JSON.stringify(mapLogSettings()) || !mapLogRenderInputsMatch()) return;
    maps.logAnalysis = report;
    drawMapLogOverlay(report);
    renderMapLogControls();
    $('#mapLogTime').value = timeColumn;
    $('#mapLogTime').onchange();
    const skipped = Object.values(report.skipped || {}).reduce((sum, value) => sum + value, 0);
    $('#mapLogOut').innerHTML = `<div class="gate-card warn"><h4>Review-only overlay · no image changed</h4>
      <p class="small">${report.rows_used} of ${report.rows_received} rows binned · ${report.time_alignment?.enabled ? `${report.rows_used_in_selected_visits ?? report.rows_used} in selected visits · ` : ''}${skipped} skipped ·
        ${report.cells.length} populated cells · <b>${report.proposals.length} eligible bounded proposals</b>.</p>
      <p class="small"><b>Alignment:</b> ${esc(report.time_alignment?.method || 'not reported')}
        ${report.time_alignment?.enabled ? ` · delay ${esc(report.time_alignment.wideband_delay_ms)} ms · settle ${esc(report.time_alignment.settle_time_ms)} ms · minimum dwell ${esc(report.time_alignment.min_cell_duration_ms)} ms · max gap ${esc(report.time_alignment.max_time_gap_ms)} ms` : ''}</p>
      ${report.time_alignment?.enabled ? `<p class="small"><b>Timeline:</b> ${esc(report.time_alignment.timeline_points)} unique state points · ${esc(report.time_alignment.duplicate_timestamps)} duplicate timestamp(s) found · ${esc(report.time_alignment.state_only_rows)} state-only row(s) retained</p>` : ''}
      <p class="small"><b>Skipped:</b> ${Object.entries(report.skipped || {}).map(([reason, count]) => `${esc(reason)} ${count}`).join(' · ') || 'none'}</p>
      <p class="small"><code>${esc(report.formula)}</code></p></div>
      <div class="preview-scroll"><table class="data"><thead><tr><th>Cell</th><th>${report.time_alignment?.enabled ? 'Selected visit samples / span' : 'Samples (no dwell evaluated)'}</th><th>Measured / target AFR</th><th>Fuel proposal</th><th>Status</th></tr></thead><tbody>
        ${report.cells.map((cell) => `<tr><td>${esc(cell.y)} × ${esc(cell.x)}</td><td>${cell.samples}${cell.time_span_s === null || cell.time_span_s === undefined ? '' : ` · ${esc(cell.time_span_s)} s`}${cell.visit_count > 1 ? ` · ${esc(cell.visit_count)} visits, ${esc(cell.excluded_other_visit_samples)} other samples excluded` : ''}</td>
          <td>${esc(cell.measured_afr)} ± ${esc(cell.measured_afr_stddev)} / ${esc(cell.target_afr)} ± ${esc(cell.target_afr_stddev)}</td>
          <td>${cell.correction_percent > 0 ? '+' : ''}${esc(cell.correction_percent)}%</td>
          <td>${cell.eligible ? (cell.clamped ? 'eligible · capped' : 'eligible') : esc(cell.eligibility)}</td></tr>`).join('')}
      </tbody></table></div>
      ${(report.warnings || []).map((warning) => `<p class="muted small">• ${esc(warning)}</p>`).join('')}`;
  } catch (err) {
    if (version !== mapLogVersion) return;
    maps.logAnalysis = null; renderMapLogControls();
    $('#mapLogTime').value = timeColumn;
    $('#mapLogTime').onchange();
    $('#mapLogOut').innerHTML = `<div class="gate-card bad"><h4>Log analysis refused</h4><p>${esc(err.message)}</p></div>`;
  }
};

$('#mapLogStageBtn').onclick = async () => {
  const report = maps.logAnalysis;
  if (!report?.proposals?.length || maps.changes.size || !mapLogRenderInputsMatch()) return;
  const version = mapLogVersion;
  const rendered = maps.render;
  const settings = JSON.stringify(mapLogSettings());
  const ready = await confirmDialog(
    'Stage bounded log proposals',
    `<p class="guide-intro">Stage ${report.proposals.length} mathematical fuel proposals in the normal review pipeline?</p>
     <ul><li>The selected table must actually control fuel quantity.</li><li>Measured and target AFR must represent steady, synchronized conditions.</li><li>Eligible cells have AFR standard deviation more than 1e-9 below ${esc(report.max_afr_stddev)}${report.time_alignment?.enabled ? ` and at least ${esc(report.time_alignment.min_cell_duration_ms)} ms in the selected single visit` : ''}.</li><li>The correction cap is ${esc(report.max_correction_percent)}%; every stored value will still be quantized and previewed.</li></ul>
     <div class="guide-callout danger">This does not turn log math into a verified tuning recommendation. Attach inspectable, configuration-specific evidence and review every cell.</div>`,
    'Stage proposals', { tone: 'danger' },
  );
  if (!ready) return;
  if (version !== mapLogVersion || report !== maps.logAnalysis || rendered !== maps.render ||
      maps.changes.size || settings !== JSON.stringify(mapLogSettings()) || !mapLogRenderInputsMatch())
    return toast('Analysis inputs changed; analyze the log again.', 'bad');
  const table = mapItem('table', report.table.id);
  if (!table) return toast('The analyzed table is no longer rendered.', 'bad');
  mutateMapChanges(() => report.proposals.forEach((proposal) => {
    const cell = {
      key: mapChangeKey('table', table.id, proposal.row, proposal.col),
      kind: 'table', id: table.id, row: proposal.row, col: proposal.col,
      item: table, before: table.values[proposal.row][proposal.col],
      raw: table.raw_values[proposal.row][proposal.col],
      value: table.values[proposal.row][proposal.col], title: table.title, units: table.units || '',
      x: String(table.x[proposal.col] ?? proposal.col), y: String(table.y[proposal.row] ?? proposal.row),
    };
    setMapValue(cell, proposal.proposed_value);
  }));
  toast('Eligible log proposals staged. Review the exact preview before any build.', 'ok');
};

$('#mapsValidateDefinitionBtn').onclick = async () => {
  const xdf = $('#xdfSelect').value;
  const path = $('#mapsImagePath').value.trim() || $('#imagePath').value.trim();
  if (!xdf) return toast('Choose an XDF definition first.', 'bad');
  $('#xdfValidationOut').innerHTML = '<p class="muted small">Validating definition structure and renderability…</p>';
  try {
    const report = await api('/api/maps/validate-definition', {
      method: 'POST', body: { xdf, ...(path ? { path } : {}), address_base: $('#mapsAddressBase').value.trim() || null },
    });
    const levelLabel = { fatal: 'FAIL', warn: 'WARN', ok: 'OK' };
    $('#xdfValidationOut').innerHTML = `<details open class="gate-card ${report.ok ? (report.warnings ? 'warn' : 'ok') : 'bad'}">
      <summary><b>Definition validation: ${report.ok ? 'structurally usable' : 'failed'}</b>
        · ${report.fatal} fatal · ${report.warnings} warning(s)</summary>
      <div class="table-wrap"><table class="data"><thead><tr><th>Level</th><th>Check</th><th>Item</th><th>Finding</th></tr></thead><tbody>
        ${(report.findings || []).map((finding) => `<tr><td><b>${esc(levelLabel[finding.level] || finding.level)}</b></td>
          <td>${esc(finding.check)}</td><td>${esc(finding.item || 'definition')}</td><td>${esc(finding.detail)}</td></tr>`).join('')}
      </tbody></table></div>
      ${report.checksum?.declared_regions?.length ? `<p class="small"><b>Where the definition locates them:</b>
        ${report.checksum.declared_regions.map((region) => `${esc(region.title || region.plugin_id || 'unnamed')}
          at <code>0x${Number(region.store_address ?? 0).toString(16).toUpperCase()}</code> over
          <code>0x${Number(region.data_start ?? 0).toString(16).toUpperCase()}..0x${Number(region.data_end ?? 0).toString(16).toUpperCase()}</code>`).join(' · ')}
        <br>A matching name does not prove a selected provider writes there.</p>` : ''}
      ${report.checksum?.declared?.length ? `<p class="small"><b>Declared calibration checksums:</b>
        ${esc(report.checksum.declared.join(' · '))}<br><b>Compatible local providers:</b>
        ${report.checksum.compatible_providers.length
          ? esc(report.checksum.compatible_providers.map((provider) => `${provider.name} ${provider.version}`).join(' · '))
          : 'none — builds will be refused'}</p>` : ''}
      <p class="muted small">${esc(report.note || '')}</p></details>`;
  } catch (err) {
    $('#xdfValidationOut').innerHTML = `<div class="gate-card bad"><h4>Definition validation failed</h4><p>${esc(err.message)}</p></div>`;
  }
};

$('#mapsRenderBtn').onclick = async () => {
  const path = $('#mapsImagePath').value.trim() || $('#imagePath').value.trim();
  const xdf = $('#xdfSelect').value;
  if (!xdf) return toast('No XDF definitions found — drop .xdf files into ~/.guzzionboard/xdfs/.', 'bad');
  const request = beginMapRender();
  const addressBase = $('#mapsAddressBase').value.trim() || null;
  const entry = maps.byFile[xdf];
  if (entry && xdfFits(entry) === false) {
    const go = await confirmDialog(
      'That definition is for another motorcycle',
      guideBody(
        `${entry.label || entry.filename} is a ${entry.family} definition; the ECU `
        + `on the bench is ${benchFamilies().join('/')}.`,
        [
          'Rendering is read-only, so nothing can be damaged by looking.',
          'The table names, addresses and scaling will not describe your ECU.',
          'Never copy values out of a mismatched definition into a tune.',
        ],
        'Pick a definition from the "Fits the ECU on the bench" group instead.',
      ),
      'Render anyway',
      { tone: 'danger' },
    );
    if (!go) return;
  }
  if (!path) return toast('Give the path of an image to render.', 'bad');
  if (!path.startsWith('/') && !path.startsWith('~') && !/^[a-z]:[\\/]/i.test(path) && !path.startsWith('\\\\')) {
    return toast('Give an absolute image path, such as C:\\Users\\you\\image.bin or /home/you/image.bin.', 'bad');
  }
  if (!mapRenderRequestCurrent(request)) return toast('Map inputs changed; render again.', 'bad');
  $('#mapsOut').innerHTML = `<p class="muted" data-map-render-request="${request.id}">Rendering…</p>`;
  try {
    const result = await api('/api/maps/render', { method: 'POST', body: { path, xdf, address_base: addressBase } });
    if (!mapRenderRequestCurrent(request)) return discardMapRender(request);
    renderMapsResult(result);
  } catch (err) {
    if (!mapRenderRequestCurrent(request)) return discardMapRender(request);
    $('#mapsOut').innerHTML = `<div class="gate-card bad"><h4>Could not render</h4><p class="small">${esc(err.message)}</p></div>`;
  }
};

$('#mapsDiffBtn').onclick = async () => {
  const a = $('#mapsImagePath').value.trim() || $('#imagePath').value.trim();
  const b = $('#mapsDiffPath').value.trim();
  const xdf = $('#xdfSelect').value;
  if (!xdf) return toast('No XDF definitions found — drop .xdf files into ~/.guzzionboard/xdfs/.', 'bad');
  if (!a || !b) return toast('Both images are needed to diff.', 'bad');
  $('#mapsOut').innerHTML = '<p class="muted">Comparing…</p>';
  try {
    const d = await api('/api/maps/diff', {
      method: 'POST', body: { path_a: a, path_b: b, xdf, address_base: $('#mapsAddressBase').value.trim() || null },
    });
    if (d.identical) {
      $('#mapsOut').innerHTML = '<div class="gate-card ok"><h4>No differences</h4>'
        + '<p class="small">Every table and constant in these definitions is identical between the two images.</p></div>';
      return;
    }
    const diffFlags = d.flags || [];
    const diffPatches = d.patches || [];
    maps.lastDoc = {
      title: `${(d.xdf || {}).title || 'Maps'} — diff`,
      html: mapsDoc(`${(d.xdf || {}).title || 'Maps'} — differences`,
        d.tables.map((t) => `<h2>${esc(t.title)} — ${t.changed_cells} cell(s) changed</h2>`
        + `<table><thead><tr><th>Row</th><th>Column</th><th>Before</th><th>After</th></tr></thead><tbody>`
        + (t.cells || []).map((c) => `<tr><td>${esc(c.y)}</td><td>${esc(c.x)}</td>`
          + `<td>${esc(fmtValue(c.before))}</td><td>${esc(fmtValue(c.after))}</td></tr>`).join('')
        + '</tbody></table>').join('')
        + (d.constants.length ? `<h2>Constants</h2><table><thead><tr><th>Constant</th><th>Before</th><th>After</th></tr></thead><tbody>`
          + d.constants.map((c) => `<tr><td>${esc(c.title)}</td><td>${esc(fmtValue(c.before))}</td><td>${esc(fmtValue(c.after))}</td></tr>`).join('')
          + '</tbody></table>' : '')
        + (diffFlags.length ? `<h2>Flags</h2><table><thead><tr><th>Flag</th><th>Before</th><th>After</th></tr></thead><tbody>`
          + diffFlags.map((f) => `<tr><td>${esc(f.title)}</td><td>${esc(fmtValue(f.before))}</td><td>${esc(fmtValue(f.after))}</td></tr>`).join('')
          + '</tbody></table>' : '')
        + (diffPatches.length ? `<h2>Patches</h2><table><thead><tr><th>Patch</th><th>Before</th><th>After</th></tr></thead><tbody>`
          + diffPatches.map((p) => `<tr><td>${esc(p.title)}</td><td>${esc(p.before)}</td><td>${esc(p.after)}</td></tr>`).join('')
          + '</tbody></table>' : '')),
    };
    const extraDiffSummary = `${diffFlags.length ? `, ${diffFlags.length} flag(s)` : ''}${diffPatches.length ? `, ${diffPatches.length} patch(es)` : ''}`;
    $('#mapsOut').innerHTML = mapsResultToolbar() + `
      <div class="gate-card warn"><h4>Images differ</h4>
        <p class="small">${d.tables.length} table(s) and ${d.constants.length} constant(s)${extraDiffSummary} changed.</p></div>`
      + d.tables.map((t) => `
        <details open><summary>${esc(t.title)}
          <span class="muted small"> — ${t.changed_cells} cell(s) changed</span></summary>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>Row</th><th>Column</th><th>Before</th><th>After</th></tr></thead>
          <tbody>${(t.cells || []).map((c) => `
            <tr><td>${esc(c.y)}</td><td>${esc(c.x)}</td>
                <td><b class="bad">${esc(fmtValue(c.before))}</b></td>
                <td><b class="ok">${esc(fmtValue(c.after))}</b></td></tr>`).join('')}
          </tbody></table></div>
        ${t.cells_truncated ? '<p class="muted small">Only the first 512 changed cells are listed.</p>' : ''}
        ${t.error ? `<p class="muted small">${esc(t.error)}</p>` : ''}
        </details>`).join('')
      + (d.constants.length ? `
        <details open><summary>Constants</summary>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>Constant</th><th>Before</th><th>After</th></tr></thead>
          <tbody>${d.constants.map((c) => `
            <tr><td>${esc(c.title)}</td>
                <td><b class="bad">${esc(fmtValue(c.before))}</b> ${esc(c.units)}</td>
                <td><b class="ok">${esc(fmtValue(c.after))}</b></td></tr>`).join('')}
          </tbody></table></div></details>` : '')
      + (diffFlags.length ? `
        <details open><summary>Flags &amp; Switches</summary>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>Flag</th><th>Mask</th><th>Before</th><th>After</th></tr></thead>
          <tbody>${diffFlags.map((f) => `
            <tr><td>${esc(f.title)}</td><td><code>${esc(f.mask || '')}</code></td>
                <td><b class="bad">${esc(fmtValue(f.before))}</b></td>
                <td><b class="ok">${esc(fmtValue(f.after))}</b></td></tr>`).join('')}
          </tbody></table></div></details>` : '')
      + (diffPatches.length ? `
        <details open><summary>Binary Patches</summary>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>Patch</th><th>Before</th><th>After</th></tr></thead>
          <tbody>${diffPatches.map((p) => `
            <tr><td>${esc(p.title)}</td>
                <td><b class="bad">${esc(p.before)}</b></td>
                <td><b class="ok">${esc(p.after)}</b></td></tr>`).join('')}
          </tbody></table></div></details>` : '');
    wireMapsToolbar();
  } catch (err) {
    $('#mapsOut').innerHTML = `<div class="gate-card bad"><h4>Could not diff</h4><p class="small">${esc(err.message)}</p></div>`;
  }
};

$$('.nav').forEach((b) => {
  if (b.dataset.view === 'firmware') {
    const previous = b.onclick;
    b.onclick = () => { previous?.(); loadXdfs(); };
  }
});

/* ---------------------------------------- Manual shim worksheet (offline) */
// Independent arithmetic only: no source presets, specifications or ECU access.
function calculateShimWorksheet(measuredText, currentText, minText, maxText, direction, candidatesText) {
  function microns(text, allowZero, name) {
    const value = String(text).trim();
    if (!/^\d+(?:\.\d{1,3})?$/.test(value)) throw new Error(`${name}: enter millimetres to at most 0.001 mm.`);
    const [whole, fraction = ''] = value.split('.');
    const result = Number(whole) * 1000 + Number(fraction.padEnd(3, '0'));
    if (!Number.isSafeInteger(result) || result > 20000 || (!allowZero && result <= 0)) {
      throw new Error(`${name}: enter ${allowZero ? '0–20' : 'more than 0 and at most 20'} mm.`);
    }
    return result;
  }
  const measured = microns(measuredText, true, 'Measured clearance');
  const current = microns(currentText, false, 'Current shim');
  const min = microns(minText, true, 'Target minimum');
  const max = microns(maxText, true, 'Target maximum');
  if (min > max) throw new Error('Target minimum cannot exceed the maximum.');
  if (!['decrease', 'increase'].includes(direction)) throw new Error('Confirm how a thicker shim affects clearance for this exact mechanism.');
  const sign = direction === 'decrease' ? -1 : 1;
  const target = (min + max) / 2;
  const ideal = current + (target - measured) / sign;
  if (ideal <= 0 || ideal > 20000) throw new Error('The calculated shim is outside 0–20 mm; recheck the measurements and direction.');
  let candidates = [];
  if (String(candidatesText).trim()) {
    const parts = String(candidatesText).split(',');
    if (parts.length > 40) throw new Error('Enter at most 40 available shim sizes.');
    candidates = [...new Set(parts.map((part) => microns(part, false, 'Available shim')))]
      .map((shim) => ({ shim, predicted: measured + sign * (shim - current) }))
      .sort((a, b) => Number(a.predicted < 0) - Number(b.predicted < 0)
        || Math.abs(a.predicted - target) - Math.abs(b.predicted - target) || a.shim - b.shim);
  }
  return { ideal, target, min, max, candidates };
}

$('#shimCalcBtn').onclick = () => {
  const out = $('#shimOut');
  try {
    const result = calculateShimWorksheet($('#shimMeasured').value, $('#shimCurrent').value,
      $('#shimMin').value, $('#shimMax').value, $('#shimDirection').value, $('#shimCandidates').value);
    const mm = (value) => (value / 1000).toFixed(4);
    const choices = result.candidates.length ? `<div class="table-wrap"><table><thead><tr><th>Entered shim (mm)</th><th>Predicted clearance (mm)</th><th>Entered target range</th></tr></thead><tbody>${result.candidates.map((item) => `<tr><td>${mm(item.shim)}</td><td>${mm(item.predicted)}</td><td>${item.predicted < 0 ? 'physically impossible' : item.predicted >= result.min && item.predicted <= result.max ? 'within' : 'outside'}</td></tr>`).join('')}</tbody></table></div>` : '';
    out.innerHTML = `<div class="gate-card warn"><h4>Worksheet only · verify before use</h4><p class="small">Target midpoint: ${mm(result.target)} mm · calculated exact shim: ${mm(result.ideal)} mm. Nonnegative candidates are sorted by distance from the midpoint; negative predicted clearances are physically impossible and must not be used.</p>${choices}</div>`;
  } catch (error) {
    out.innerHTML = `<div class="gate-card bad"><h4>Worksheet not calculated</h4><p class="small">${esc(error.message)}</p></div>`;
  }
};

/* ------------------------------------------------- CAN capture analysis */
/* The CAN id pair is the one unknown on the CAN-era bikes (PRIOR_ART §7
 * item 2). This reads a passive capture — candump, SavvyCAN CSV or CRTD —
 * and reports the pair that behaves like ISO-TP diagnostics, with the
 * evidence, so nobody has to trust a guess. */

function renderCanlog(result) {
  const out = $('#canlogOut');
  const traffic = result.traffic?.length ? `<details><summary>Traffic counts by identifier and frame format</summary><ul>${result.traffic.map((item) => `<li><code>${esc(item.id)}</code> · ${item.extended ? '29-bit' : '11-bit'} · ${item.frames} frame(s)</li>`).join('')}</ul></details>` : '';
  const hexByte = (value) => `0x${Number(value).toString(16).toUpperCase().padStart(2, '0')}`;
  const byteStats = result.byte_stats ? `<details class="gate-card warn" open><summary>Raw byte observations</summary>
    <p class="small">Capture order, grouped by ID, frame format and direction; interface/bus is not retained, so use a single-bus capture. Changes compare successive observations where the byte is present. This is not a signal definition or vehicle identification. ${result.byte_stats.omitted_groups} group(s) omitted.</p>
    ${result.byte_stats.groups.map((group) => `<h4>${esc(group.id)} · ${group.extended ? '29-bit' : '11-bit'} · ${esc(group.direction)}</h4>
      <p class="small">${group.frames} frame(s) · lengths ${esc(group.lengths.join(', '))} · ${group.skipped_frames} empty or oversized frame(s) skipped</p>
      <div class="table-wrap"><table><thead><tr><th>Byte (1-based)</th><th>Samples</th><th>Min</th><th>Max</th><th>Changes</th><th>Observed varying bits</th></tr></thead><tbody>${group.bytes.map((byte) => `<tr><td>${byte.index}</td><td>${byte.samples}</td><td>${hexByte(byte.minimum)}</td><td>${hexByte(byte.maximum)}</td><td>${byte.changes}</td><td>${hexByte(byte.varying_mask)}</td></tr>`).join('')}</tbody></table></div>`).join('')}</details>` : '';
  const monitored = result.monitor ? (() => {
    const m = result.monitor;
    if (m.unavailable) {
      return `<div class="gate-card bad"><h4>Cadence monitoring unavailable</h4><p class="small">${esc(m.unavailable)}</p></div>`;
    }
    const rows = m.findings.length
      ? m.findings.map((f) => `<tr><td>${esc(f.kind === 'disappearance' ? 'went quiet' : 'rate change')}</td><td><code>${esc(f.id)}</code></td><td>${esc(f.detail)}</td></tr>`).join('')
      : `<tr><td colspan="3" class="muted">No cadence change or disappearance was observed.</td></tr>`;
    const unevaluated = m.ids.filter((row) => !row.evaluated);
    return `<details class="gate-card ${m.findings.length ? 'warn' : ''}" open><summary>Cadence monitoring · ${m.evaluated} of ${m.ids.length} identifier(s) judged</summary>
      <p class="small">Each identifier is compared with its own typical arrival rate across ${m.windows} equal windows of the ${esc(m.span_seconds)} s capture. ${m.frames} frame(s). A sustained change needs ${2} consecutive windows; an identifier arriving fewer than ${m.min_frames} times, or irregularly, is left unjudged rather than called healthy.</p>
      <div class="table-wrap"><table><thead><tr><th>Observation</th><th>Identifier</th><th>Detail</th></tr></thead><tbody>${rows}</tbody></table></div>
      ${unevaluated.length ? `<p class="small muted">Not judged: ${unevaluated.map((row) => `<code>${esc(row.id)}</code> (${esc(row.reason)})`).join(' · ')}</p>` : ''}
      ${m.limits.map((limit) => `<p class="muted small">${esc(limit)}</p>`).join('')}
    </details>`;
  })() : '';
  const DECODER_META = {
    'bmw_r1200gs_k25_can': ['BMW R 1200 GS K25 CAN research decoder', 'Not vehicle identification. RealDash-extras / BMW-GS-CAN-Sniffer candidate decode (500 kbit/s); odometer ID diverges (0x3F8 vs 0x3FF) between sources.'],
    'cfmoto_450mt_can_broadcast': ['CFMoto 450MT / Ibex 450 CAN research decoder', 'Not vehicle identification. Single 2026MY 450MT DBC observation set (500 kbit/s); checksum bytes are not verified; passive decode only.'],
    'energica_eva_bms': ['Energica Eva Ribelle CAN research decoder', 'Not vehicle identification. Single 2021 Eva Ribelle observation set (cool-eva, 500 kbit/s); 0x200 temps are VCU-seen; passive decode only.'],
    'harley_hdlan_community': ['Harley HDLAN community decoder (best-effort)', 'Not vehicle identification. HDLAN RPM and layouts are tentative in the source.'],
    'indian_springfield_j1939': ['Indian Springfield J1939 CAN research decoder', 'Not vehicle identification. Single 2017 Springfield Thunder Stroke 111 observation set (250 kbit/s, 29-bit J1939); passive decode only.'],
    'kawasaki_kds3_can': ['Kawasaki KDS3 CAN research decoder', 'Not vehicle identification. Single forum observation set; candidate-grade.'],
    'ktm_1390_can_broadcast': ['KTM 1390 Super Duke R EVO CAN research decoder', 'Not vehicle identification. Single 2024+ 1390 SDR EVO observation set (MSB-0 bits, 0x129 clutch ID); rolling checksum bytes not verified.'],
    'ktm_690_can_broadcast': ['KTM 690 CAN research decoder', 'Not vehicle identification. Single 690 Enduro R observation set; candidate-grade.'],
    'triumph_can_broadcast': ['Triumph CAN research decoder', 'Not vehicle identification. Sniffing notes + one forum set; candidate-grade.'],
    'yamaha_cp3_2021_2024': ['Yamaha Tracer 9 / CP3 2021–2024 CAN research decoder', 'Not vehicle identification. Single 2022 EU Tracer 9 RN70 observation set (500 kbit/s, CC BY 4.0 data); GT trims and siblings unchecked.'],
    'yamaha_r9_2026': ['Yamaha R9 2026 research decoder', 'Not vehicle identification. One source motorcycle; no physical test of this integration.'],
    'zero_broadcast': ['Zero Motorcycles 11-bit CAN research decoder', 'Not vehicle identification. Discovery-library ID table (no raw capture bundled upstream); candidate-grade.'],
    'zero_sr_battery_can_broadcast': ['Zero SR battery CAN research decoder', 'Not vehicle identification. DBC-derived candidate decode; emulator TX not implemented.'],
  };
  const decMeta = result.decoder ? (DECODER_META[result.decoder.profile] || ['Ducati Mitsubishi research decoder', 'Not vehicle identification or a Guzzi profile.']) : null;
  const decoded = result.decoder ? `<div class="gate-card warn"><h4>${decMeta[0]} · offline only</h4>
    <p class="small">${decMeta[1]} Verify each signal against the exact vehicle and raw data. ${result.decoder.recognized_frames} matching frame(s); ${result.decoder.invalid_length_frames} invalid-length and ${result.decoder.ignored_tx_frames} transmitted frame(s) ignored; ${result.decoder.omitted_events} additional events omitted. Unknown directions may include transmitted frames.</p>
    <div class="table-wrap"><table><thead><tr><th>Time (s)</th><th>ID / direction</th><th>Raw bytes</th><th>Candidate values</th></tr></thead><tbody>${result.decoder.events.map((event) => `<tr><td>${esc(event.timestamp)}</td><td>${esc(event.id)} / ${esc(event.direction)}</td><td><code>${esc(event.raw)}</code></td><td>${Object.entries(event.values).map(([key, value]) => `${esc(key)}: ${esc(value)}`).join(' · ')}</td></tr>`).join('')}</tbody></table></div></div>` : '';
  const head = `
    <div class="gate-card ${result.diagnostic_traffic_found ? 'ok' : 'warn'}">
      <h4>${result.diagnostic_traffic_found
        ? `${result.pairs.length} candidate pair(s) found`
        : 'No diagnostic traffic recognised'}</h4>
      <p class="small">${result.frames} frames · format <b>${esc(result.format)}</b>
        ${result.span_seconds ? ` · ${(result.span_seconds / 60).toFixed(1)} min` : ''}
        · ${result.bus_ids.length} bus id(s)</p>
    </div>`;

  if (!result.diagnostic_traffic_found) {
    out.innerHTML = head + decoded + byteStats + monitored
      + traffic + result.notes.map((n) => `<p class="muted small">${esc(n)}</p>`).join('');
    return;
  }

  const matchesNote = (p) => p.matches
    ? `<p class="small"><b class="ok">This is ${esc(p.matches)}.</b></p>`
    : `<p class="small"><b class="warn">This is neither standard pair.</b>
       Enter <code>${esc(p.request_id)}</code> / <code>${esc(p.response_id)}</code>
       only for virtual rehearsal${p.extended ? ' (29-bit)' : ''}. A capture candidate alone does not validate a physical ECU profile.</p>`;

  out.innerHTML = head + decoded + byteStats + monitored + traffic
    + result.pairs.map((p, i) => `
      <div class="gate-card ${i === 0 ? 'ok' : ''}">
        <h4>${i === 0 ? 'Best candidate: ' : ''}request <code>${esc(p.request_id)}</code>
          &rarr; response <code>${esc(p.response_id)}</code>
          <span class="conf ${p.confidence === 'strong' ? 'ok' : 'mid'}">${esc(p.confidence)}</span>
        </h4>
        ${matchesNote(p)}
        <p class="muted small">
          ${p.evidence.request_frames} request frame(s) · ${p.evidence.response_frames} response frame(s)
          · ${p.evidence.multi_frame_to_ecu} multi-frame exchange(s) to the ECU
          · ${p.evidence.multi_frame_from_ecu} from it
          ${p.tester_present_interval_s ? ` · tester present every ${p.tester_present_interval_s}s` : ''}
          ${p.padding_byte ? ` · padded with ${esc(p.padding_byte)}` : ''}
        </p>
        ${p.request_sids.length ? `<p class="muted small">Requests: ${esc(p.request_sids.join(', '))}</p>` : ''}
        ${p.response_sids.length ? `<p class="muted small">Responses: ${esc(p.response_sids.join(', '))}</p>` : ''}
      </div>`).join('')
    + result.notes.map((n) => `<p class="muted small">${esc(n)}</p>`).join('');
}

async function analyseCanlog(body) {
  $('#canlogOut').innerHTML = '<p class="muted">Analysing…</p>';
  try {
    renderCanlog(await api('/api/tools/canlog', { method: 'POST', body }));
  } catch (err) {
    $('#canlogOut').innerHTML =
      `<div class="gate-card bad"><h4>Could not analyse</h4><p class="small">${esc(err.message)}</p></div>`;
  }
}

$('#canlogBtn').onclick = () => {
  const path = $('#canlogPath').value.trim();
  if (!path) return toast('Give the path of a capture file.', 'bad');
  analyseCanlog({ path, filter_ids: $('#canlogFilter').value.trim(), decoder: $('#canlogDecoder').value, byte_stats: $('#canlogByteStats').checked, monitor_cadence: $('#canlogMonitor').checked });
};
$('#canlogPasteBtn').onclick = () => {
  const text = $('#canlogText').value.trim();
  if (!text) return toast('Paste some capture lines first.', 'bad');
  analyseCanlog({ text, filter_ids: $('#canlogFilter').value.trim(), decoder: $('#canlogDecoder').value, byte_stats: $('#canlogByteStats').checked, monitor_cadence: $('#canlogMonitor').checked });
};

/* ---------------------------------------------- K-Line capture analysis */
/* The 5AM identifier table in the catalog came from a wire tap, because no
 * published document carries one for any of these families. This makes that
 * method repeatable: characterise what answered, and solve the scalings
 * against the other tool's own CSV so a number earns 'verified-capture'
 * instead of being asserted. */

function renderKlinelog(result) {
  const out = $('#klinelogOut');
  const s = result.summary;
  const solved = result.matches.length;
  const head = `
    <div class="gate-card ${s.answered ? 'ok' : 'warn'}">
      <h4>${s.answered} identifier(s) answered · ${solved} scaling(s) solved</h4>
      <p class="small">${result.frames} frames · ${s.moved} moved · ${s.always_zero} always zero
        · ${s.refused} refused${result.identification.length
          ? ` · ECU says <code>${esc(result.identification[0].ascii)}</code>` : ''}</p>
    </div>`;

  if (!s.answered) {
    out.innerHTML = head + `<p class="muted small">${esc(result.note)}</p>`;
    return;
  }

  const solvedRows = result.matches.map((m) => `
    <tr><td><code>${esc(m.hex)}</code></td><td>${esc(m.channel)}</td>
      <td>${m.length} byte${m.length === 1 ? '' : 's'}${m.signed ? ', signed' : ''}</td>
      <td>× ${m.scale}${m.bias ? ` ${m.bias > 0 ? '+' : '−'} ${Math.abs(m.bias)}` : ''}</td>
      <td class="muted">r² ${m.fit} · ${m.points} pts</td></tr>`).join('');

  const unsolved = result.identifiers.filter(
    (e) => e.answers && !result.matches.some((m) => m.local_id === e.local_id));
  const unsolvedRows = unsolved.map((e) => `
    <tr><td><code>${esc(e.hex)}</code></td>
      <td class="muted">${e.always_zero ? 'always zero — dead slot'
        : e.moved ? 'moved, meaning unknown' : 'answered, never moved'}</td>
      <td>${e.length} byte${e.length === 1 ? '' : 's'}</td>
      <td class="muted">${e.min} … ${e.max}</td>
      <td class="muted">${e.samples} sample(s)</td></tr>`).join('');

  out.innerHTML = head
    + (solved ? `<h4>Solved against the reference log
         <span class="conf ok">verified-capture</span></h4>
       <table class="data"><thead><tr><th>Id</th><th>Channel</th><th>Width</th>
         <th>Scaling</th><th>Fit</th></tr></thead><tbody>${solvedRows}</tbody></table>`
      : `<p class="muted small">No scalings solved. Add the reference CSV the other
         tool wrote during the same capture — without it an identifier can only be
         shown to exist, not to mean anything.</p>`)
    + (unsolved.length ? `<h4>Answered but unsolved
         <span class="conf low">unknown</span></h4>
       <table class="data"><thead><tr><th>Id</th><th>What was seen</th><th>Width</th>
         <th>Range</th><th>Samples</th></tr></thead><tbody>${unsolvedRows}</tbody></table>` : '')
    + (result.services_seen.length ? `<p class="muted small">Services used by that tool:
        ${result.services_seen.map((x) => `${esc(x.name)} (${esc(x.service)})`).join(', ')}</p>` : '')
    + `<details class="advanced"><summary>Draft catalog fragment</summary>
        <p class="muted small">${esc(result.draft.note)}</p>
        <textarea rows="12" spellcheck="false" readonly>${esc(JSON.stringify(result.draft, null, 2))}</textarea>
       </details>`;
}

async function analyseKlinelog(body) {
  $('#klinelogOut').innerHTML = '<p class="muted">Analysing…</p>';
  try {
    renderKlinelog(await api('/api/tools/klinelog', { method: 'POST', body }));
  } catch (err) {
    $('#klinelogOut').innerHTML =
      `<div class="gate-card bad"><h4>Could not analyse</h4><p class="small">${esc(err.message)}</p></div>`;
  }
}

$('#klinelogBtn').onclick = () => {
  const path = $('#klinelogPath').value.trim();
  if (!path) return toast('Give the path of a capture file.', 'bad');
  analyseKlinelog({
    path,
    reference_path: $('#klinelogRefPath').value.trim() || undefined,
    family: $('#klinelogFamily').value.trim() || undefined,
  });
};
$('#klinelogPasteBtn').onclick = () => {
  const text = $('#klinelogText').value.trim();
  if (!text) return toast('Paste a capture first.', 'bad');
  analyseKlinelog({
    text,
    reference_path: $('#klinelogRefPath').value.trim() || undefined,
    family: $('#klinelogFamily').value.trim() || undefined,
  });
};

/* ---------------------------------------------------------- compare view */
/* Two recorded sessions, side by side, channel by channel. Sessions are
 * not aligned in time, so the server compares means, not point-by-point. */

function fillCompareSelects() {
  const sessions = state.sessions || [];
  const options = sessions.length
    ? sessions.map((s) => `<option value="${esc(s.name)}">${esc(s.name)}</option>`).join('')
    : '<option value="">no sessions yet</option>';
  $('#compareA').innerHTML = options;
  $('#compareB').innerHTML = options;
  if (sessions.length >= 2) {
    $('#compareA').value = sessions[1].name;   // newer first: A = older
    $('#compareB').value = sessions[0].name;
  }
}

function fmtStat(s, unit) {
  if (!s) return '<span class="muted">—</span>';
  const v = (x) => esc(Temp.value(x, unit));
  return `${v(s.mean)} <span class="muted small">(${v(s.min)}…${v(s.max)}, n=${s.count})</span>`;
}

$('#compareBtn').onclick = async () => {
  const a = $('#compareA').value, b = $('#compareB').value;
  if (!a || !b) return toast('Two recorded sessions are needed.', 'bad');
  $('#compareOut').innerHTML = '<p class="muted">Comparing…</p>';
  try {
    const d = await api('/api/sessions/compare', { method: 'POST', body: { a, b } });
    const meta = (s) => {
      const m = s.meta || {};
      return `${esc(m.model || m.ecu_family || '?')} · ${esc(m.ecu_family || '?')} · ${esc(s.name)}`;
    };
    const dtcLine = (title, codes) => codes.length
      ? `<p class="small"><b>${title}:</b> ${codes.map((c) => `<code>${esc(c)}</code>`).join(' ')}</p>`
      : '';
    $('#compareOut').innerHTML = `
      <div class="gate-card"><h4>${meta(d.a)} &nbsp;&harr;&nbsp; ${meta(d.b)}</h4></div>`
      + (d.channels_only_in_a.length ? `<p class="muted small">Only in A: ${esc(d.channels_only_in_a.join(', '))}</p>` : '')
      + (d.channels_only_in_b.length ? `<p class="muted small">Only in B: ${esc(d.channels_only_in_b.join(', '))}</p>` : '')
      + (d.dtcs.only_a.length || d.dtcs.only_b.length || d.dtcs.both.length
        ? dtcLine('Codes in both', d.dtcs.both) + dtcLine('Only in A', d.dtcs.only_a) + dtcLine('Only in B', d.dtcs.only_b)
        : '')
      + `<div class="table-wrap"><table class="data">
        <thead><tr><th>Channel</th><th>A (mean, range)</th><th>B (mean, range)</th><th>Δ mean</th></tr></thead>
        <tbody>${d.channels.map((c) => `
          <tr><td><b>${esc(c.key)}</b> ${esc(Temp.label(c.unit))}</td>
              <td>${fmtStat(c.a, c.unit)}</td><td>${fmtStat(c.b, c.unit)}</td>
              <td>${c.delta_mean === null ? '<span class="muted">—</span>'
                : `<b class="${Math.abs(c.delta_mean) < 1e-9 ? '' : 'warn'}">${c.delta_mean > 0 ? '+' : ''}${esc(Temp.delta(c.delta_mean, c.unit))}</b>`}</td>
          </tr>`).join('')}
        </tbody></table></div>`;
  } catch (err) {
    $('#compareOut').innerHTML =
      `<div class="gate-card bad"><h4>Could not compare</h4><p class="small">${esc(err.message)}</p></div>`;
  }
};

/* ------------------------------------------------------------------ tools */
/* Workshop utilities, no ECU connection needed: the gearing/road-speed
 * table with the per-model ratios read out of the mirrored GearSpeed app,
 * the Zeitronix ZT-2 to LogWorks DIF log converter (with the reference
 * tool's documented factor-4 timeline error corrected), and the bench RPM
 * trigger-signal generator (wheel geometry from RPMSensorEmu's configs). */

let toolsInit = false;

async function loadTools() {
  document.dispatchEvent(new Event('gob-tools-opened'));
  if (typeof updateToolsMyBikeBtn === 'function') updateToolsMyBikeBtn();
  if (toolsInit) return;
  toolsInit = true;
  try {
    const data = await api('/api/tools/gearing');
    const presets = data.presets || {};
    state.gearPresets = presets;
    $('#gearPreset').innerHTML =
      '<option value="">— custom ratios —</option>'
      + Object.keys(presets)
        .map((name) => `<option value="${esc(name)}">${esc(name)}</option>`)
        .join('');
    if (!$('#gearRatios').value.trim()) {
      $('#gearRatios').value = (data.gear_ratios_used || []).join(', ');
    }
  } catch (err) {
    $('#gearMeta').textContent = `Could not load presets: ${err.message}`;
  }
}

$('#gearPreset').onchange = (ev) => {
  const preset = (state.gearPresets || {})[ev.target.value];
  if (preset) $('#gearRatios').value = preset.gears.join(', ');
};

$('#gearCalcBtn').onclick = async () => {
  try {
    const params = new URLSearchParams({
      final_drive: $('#gearFinal').value.trim() || '4.125',
      tyre: $('#gearTyre').value.trim() || '180/55-17',
      preset: $('#gearPreset').value,
      gears: $('#gearRatios').value.trim(),
    });
    const data = await api(`/api/tools/gearing?${params}`);
    const gears = Object.entries(data.gears || {});
    if (!gears.length || !(data.rpm || []).length) {
      $('#gearOut').innerHTML = '<p class="muted">Nothing to show — check the gear ratios.</p>';
      return;
    }
    const head = '<th>engine rpm</th>'
      + gears.map(([g]) => `<th>${esc(g.replace('gear', ''))}. gear</th>`).join('');
    const maxRpm = data.max_rpm || Infinity;
    const rows = data.rpm.map((rpm, i) => {
      const cls = rpm > maxRpm ? ' class="dim"' : '';
      return `<tr${cls}><td>${rpm}</td>`
        + gears.map(([, speeds]) => `<td>${speeds[i]}</td>`).join('') + '</tr>';
    }).join('');
    $('#gearOut').innerHTML = `<div class="table-wrap"><table class="data">
      <thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
    $('#gearMeta').textContent =
      `${data.preset ? `Preset: ${data.preset} · ` : ''}`
      + `tyre ${data.tyre} (${data.circumference_m} m rolling) · final drive `
      + `${data.final_drive} · speeds in km/h`
      + (Number.isFinite(maxRpm) ? ` · dimmed rows are above the preset's ${maxRpm} rpm` : '');
  } catch (err) {
    toast(err.message, 'bad');
    $('#gearOut').innerHTML = '';
  }
};

/* -- wideband log converter -------------------------------------------- */

$('#z2ConvertBtn').onclick = async () => {
  const text = $('#z2In').value;
  if (!text.trim()) return toast('Paste a ZDL CSV export first.', 'bad');
  try {
    const data = await api('/api/tools/z2dif', {
      method: 'POST',
      body: {
        text,
        timeline_factor: parseFloat($('#z2Factor').value) || 4,
        sample_rate: parseFloat($('#z2Rate').value) || 65,
      },
    });
    state.z2dif = data.dif;
    $('#z2Out').value = data.dif;
    $('#z2Meta').textContent =
      `${data.rows} rows · ${data.channels.join(' · ')} · ${data.duration_s}s `
      + `at ${data.sample_rate}/s (factor ${data.timeline_factor})`;
    $('#z2DownloadBtn').disabled = false;
    $('#z2CopyBtn').disabled = false;
    toast(`Converted ${data.rows} rows.`, 'ok');
  } catch (err) {
    $('#z2Meta').textContent = err.message;
    toast(err.message, 'bad');
  }
};

$('#z2DownloadBtn').onclick = () => {
  const content = state.z2dif || $('#z2Out').value;
  if (!content) return toast('Convert a ZDL export first.', 'warn');
  download('zt2-converted.dif', content, 'text/plain');
};

$('#z2CopyBtn').onclick = async () => {
  try {
    await navigator.clipboard.writeText($('#z2Out').value);
    toast('DIF table copied to the clipboard.', 'ok');
  } catch (_) {
    toast('Clipboard is blocked; select the text and copy by hand.', 'warn');
  }
};

/* -- bench RPM trigger signal ------------------------------------------ */

$('#sigPreset').onchange = (ev) => {
  $('#sigCustom').classList.toggle('hidden', ev.target.value !== 'custom');
};

function signalWheelBody() {
  const preset = $('#sigPreset').value;
  if (preset !== 'custom') return { pattern: preset };
  return {
    teeth: parseInt($('#sigTeeth').value, 10),
    missing: parseInt($('#sigMissing').value, 10),
    wheel: $('#sigWheel').value,
  };
}

async function generateSignal(body) {
  const data = await api('/api/tools/rpmsignal', { method: 'POST', body });
  $('#sigOut').innerHTML =
    `<div class="tip"><b>Saved:</b> <code>${esc(data.path)}</code><br>`
    + `${esc(data.pattern)} · ${data.duration_s}s of signal`
    + (data.note ? ` · ${esc(data.note)}` : '') + '</div>';
  toast('Signal WAV written — play it through an AC-coupled buffer.', 'ok');
}

$('#sigSimpleBtn').onclick = async () => {
  try {
    const body = signalWheelBody();
    body.rpm = parseFloat($('#sigRpm').value) || 0;
    body.seconds = parseFloat($('#sigSecs').value) || 0;
    await generateSignal(body);
  } catch (err) { toast(err.message, 'bad'); }
};

$('#sigBatchBtn').onclick = async () => {
  try {
    const events = $('#sigBatch').value.split('\n')
      .map((ln) => ln.trim())
      .filter((ln) => ln && !ln.startsWith(';'))
      .map((ln) => ln.split('|').map((v) => parseFloat(v.trim())));
    if (!events.length) return toast('Write at least one batch step first.', 'bad');
    const body = signalWheelBody();
    body.events = events;
    await generateSignal(body);
  } catch (err) { toast(err.message, 'bad'); }
};

/* =====================================================================
 * Top Application Menu (File + View + Tuning + Tools + Quick Settings),
 * Telemetry Ribbon, XDF Explorer Tree, Status Bar & Section Organizers
 * ===================================================================== */
let updateIdeChrome = null;
let updateToolsMyBikeBtn = null;
let updateRibbonTelemetry = null;
{
  const FALLBACK_PREFS = () => ({
    schema: 'guzzionboard.preferences/v1',
    theme: Prefs.get('theme', 'dark') || 'dark',
    layout_density: Prefs.get('layoutDensity', 'comfortable') === 'compact' ? 'compact' : 'comfortable',
    temp_unit: Temp.unit(),
    poll_interval_ms: getPollIntervalMs(),
    confirm_before_exit: Prefs.get('confirmBeforeExit', 'true') !== 'false',
    default_session_mode: Prefs.get('defaultSessionMode', 'simulator') === 'hardware' ? 'hardware' : 'simulator',
    save_presets: [
      { id: 'exports', name: 'Default Exports', path: window.gobDesktop?.exports || '~/Downloads', description: 'Primary folder for exported CSVs, reports, and project files.', builtin: true },
      { id: 'reports', name: 'Service Reports', path: '~/.guzzionboard/reports', description: 'Diagnostic and service report snapshots.', builtin: true },
      { id: 'images', name: 'ECU Images & Backups', path: '~/.guzzionboard/images', description: 'Workstation ECU binary reads and tuned calibration outputs.', builtin: true },
      { id: 'sessions', name: 'Session Captures', path: '~/.guzzionboard/sessions', description: 'Recorded diagnostic sweeps and exported telemetry logs.', builtin: true },
    ],
    active_save_preset: Prefs.get('activeSavePreset', 'exports') || 'exports',
    load_presets: [
      { id: 'images', name: 'ECU Images & BINs', path: '~/.guzzionboard/images', kind: 'images', description: 'Saved ECU flash/EEPROM dumps and candidate calibration files.', builtin: true },
      { id: 'basemaps', name: 'Protected Base Maps', path: '~/.guzzionboard/basemaps', kind: 'basemaps', description: 'Verified two-pass stock base map backups.', builtin: true },
      { id: 'xdfs', name: 'Custom XDF Definitions', path: '~/.guzzionboard/xdfs', kind: 'xdfs', description: 'User-supplied TunerPro .xdf definition files.', builtin: true },
      { id: 'sessions', name: 'Session & Bus Logs', path: '~/.guzzionboard/sessions', kind: 'logs', description: 'Recorded session logs, CAN captures, and K-Line traces.', builtin: true },
      { id: 'downloads', name: 'Downloads / Exports', path: window.gobDesktop?.exports || '~/Downloads', kind: 'any', description: 'Downloaded images, logs, manuals, and map projects.', builtin: true },
    ],
    active_load_preset: Prefs.get('activeLoadPreset', 'images') || 'images',
  });

  let wsPrefs = FALLBACK_PREFS();
  let editingSaveId = null;
  let editingLoadId = null;
  const systemDarkMedia = window.matchMedia ? window.matchMedia('(prefers-color-scheme: light)') : null;

  function resolveEffectiveTheme(mode) {
    if (mode === 'light') return 'light';
    if (mode === 'system') return systemDarkMedia && systemDarkMedia.matches ? 'light' : 'dark';
    return 'dark';
  }

  function applyTheme(mode, { persistLocal = true } = {}) {
    const validMode = ['dark', 'light', 'system'].includes(mode) ? mode : 'dark';
    wsPrefs.theme = validMode;
    if (persistLocal) Prefs.set('theme', validMode);
    const effective = resolveEffectiveTheme(validMode);
    document.documentElement.dataset.theme = effective;
    document.documentElement.dataset.themeMode = validMode;
    const label = $('#menubarThemeLabel');
    if (label) {
      label.textContent = validMode === 'system'
        ? `Auto (${effective === 'light' ? 'Light' : 'Dark'})`
        : `${effective === 'light' ? 'Light' : 'Dark'} mode`;
    }
    $$('[data-qs-theme]').forEach((btn) => btn.classList.toggle('active', btn.dataset.qsTheme === validMode));
    const radio = document.querySelector(`input[name="prefThemeRadio"][value="${validMode}"]`);
    if (radio) radio.checked = true;
  }

  function applyDensity(density, { persistLocal = true } = {}) {
    const val = density === 'compact' ? 'compact' : 'comfortable';
    wsPrefs.layout_density = val;
    document.body.dataset.density = val;
    if ($('#layoutDensity')) $('#layoutDensity').value = val;
    if ($('#prefDensitySelect')) $('#prefDensitySelect').value = val;
    if (persistLocal) Prefs.set('layoutDensity', val);
    $$('[data-qs-density]').forEach((btn) => btn.classList.toggle('active', btn.dataset.qsDensity === val));
  }

  function applyTempUnit(unit, { persistLocal = true, notify = false } = {}) {
    const val = unit === 'F' ? 'F' : 'C';
    wsPrefs.temp_unit = val;
    if (persistLocal) Temp.setUnit(val);
    if ($('#tempUnit')) $('#tempUnit').value = val;
    if ($('#prefTempSelect')) $('#prefTempSelect').value = val;
    $$('[data-qs-temp]').forEach((btn) => btn.classList.toggle('active', btn.dataset.qsTemp === val));
    if (state.lastSamples.length) renderLive(state.lastSamples);
    if (!$('#live')?.classList.contains('hidden')) renderLivePlot();
    if (state.lastAnalysis) renderAnalysis(state.lastAnalysis.derived, state.lastAnalysis.findings);
    if (notify) toast(`Temperatures shown in ${val === 'F' ? 'Fahrenheit' : 'Celsius'}.`, 'ok');
  }

  function applyPollInterval(ms, { persistLocal = true } = {}) {
    const parsed = Number(ms);
    const val = Number.isFinite(parsed) && parsed >= 100 && parsed <= 5000 ? Math.round(parsed) : 250;
    wsPrefs.poll_interval_ms = val;
    if (persistLocal) Prefs.set('pollIntervalMs', String(val));
    if ($('#qsPollInterval')) $('#qsPollInterval').value = String(val);
    if ($('#prefPollIntervalSelect')) $('#prefPollIntervalSelect').value = String(val);
    if ($('#statusBarPoll')) $('#statusBarPoll').textContent = `${val} ms`;
  }

  function activeSavePresetObj() {
    return (wsPrefs.save_presets || []).find((p) => p.id === wsPrefs.active_save_preset) || wsPrefs.save_presets?.[0] || null;
  }

  function activeLoadPresetObj() {
    return (wsPrefs.load_presets || []).find((p) => p.id === wsPrefs.active_load_preset) || wsPrefs.load_presets?.[0] || null;
  }

  function syncPresetSelectorsUI() {
    const saveP = activeSavePresetObj();
    const loadP = activeLoadPresetObj();
    if ($('#qsSavePreset')) {
      $('#qsSavePreset').innerHTML = (wsPrefs.save_presets || [])
        .map((p) => `<option value="${esc(p.id)}">${esc(p.name)} (${esc(p.path)})</option>`).join('');
      if (saveP) $('#qsSavePreset').value = saveP.id;
    }
    if ($('#qsLoadPreset')) {
      $('#qsLoadPreset').innerHTML = (wsPrefs.load_presets || [])
        .map((p) => `<option value="${esc(p.id)}">${esc(p.name)} (${esc(p.path)})</option>`).join('');
      if (loadP) $('#qsLoadPreset').value = loadP.id;
    }
    const summaryText = `Save: ${saveP ? saveP.name : 'Exports'} · Load: ${loadP ? loadP.name : 'Images'}`;
    if ($('#fileSavePresetHint') && saveP) $('#fileSavePresetHint').textContent = saveP.name;
    if ($('#fileLoadPresetHint') && loadP) $('#fileLoadPresetHint').textContent = loadP.name;
    if ($('#menubarPresetText')) $('#menubarPresetText').textContent = summaryText;
    if ($('#statusBarPresets')) $('#statusBarPresets').textContent = summaryText;
    if (saveP && window.gobDesktop?.available) {
      window.gobDesktop.exports = saveP.path;
      const code = $('#deskExportPathCode');
      if (code) code.textContent = saveP.path;
    }
    renderPresetsLists();
  }

  async function persistPreferencesToBackend(patch) {
    try {
      const updated = await api('/api/preferences', { method: 'POST', body: patch });
      if (updated && Array.isArray(updated.save_presets)) wsPrefs.save_presets = updated.save_presets;
      if (updated && Array.isArray(updated.load_presets)) wsPrefs.load_presets = updated.load_presets;
      if (updated?.active_save_preset) {
        wsPrefs.active_save_preset = updated.active_save_preset;
        Prefs.set('activeSavePreset', updated.active_save_preset);
      }
      if (updated?.active_load_preset) {
        wsPrefs.active_load_preset = updated.active_load_preset;
        Prefs.set('activeLoadPreset', updated.active_load_preset);
      }
      syncPresetSelectorsUI();
      return updated;
    } catch (err) {
      toast(`Could not save preferences: ${err.message}`, 'bad');
      throw err;
    }
  }

  // Apply saved visual theme & polling immediately before network settles.
  applyTheme(Prefs.get('theme', 'dark') || 'dark', { persistLocal: false });
  applyDensity($('#layoutDensity')?.value || 'comfortable', { persistLocal: false });
  applyTempUnit(Temp.unit(), { persistLocal: false });
  applyPollInterval(getPollIntervalMs(), { persistLocal: false });
  syncPresetSelectorsUI();

  if (systemDarkMedia?.addEventListener) {
    systemDarkMedia.addEventListener('change', () => {
      if (wsPrefs.theme === 'system') applyTheme('system', { persistLocal: false });
    });
  }

  // Keep existing topbar selects synchronized with Quick Settings & Preferences.
  $('#layoutDensity')?.addEventListener('change', () => {
    applyDensity($('#layoutDensity').value, { persistLocal: true });
    void api('/api/preferences', { method: 'POST', body: { layout_density: wsPrefs.layout_density } }).catch(() => {});
  });
  $('#tempUnit')?.addEventListener('change', () => {
    applyTempUnit($('#tempUnit').value, { persistLocal: false });
    void api('/api/preferences', { method: 'POST', body: { temp_unit: wsPrefs.temp_unit } }).catch(() => {});
  });

  if (window.gobDesktop?.available) {
    $('#fileOpenExports')?.classList.remove('hidden');
    $('#fileOpenData')?.classList.remove('hidden');
  }

  /* --------------------------------------------------- dropdown menus */
  const menuPairs = [
    [$('#fileMenuBtn'), $('#fileMenu')],
    [$('#viewMenuBtn'), $('#viewMenu')],
    [$('#tuningMenuBtn'), $('#tuningMenu')],
    [$('#toolsMenuBtn'), $('#toolsMenu')],
    [$('#quickSettingsBtn'), $('#quickSettingsMenu')],
    [$('#helpMenuBtn'), $('#helpMenu')],
  ].filter(([b, m]) => b && m);

  function anyMenuOpen() {
    return menuPairs.some(([, m]) => !m.hidden);
  }

  function closeMenus() {
    menuPairs.forEach(([b, m]) => {
      if (!m.hidden) {
        m.hidden = true;
        b.setAttribute('aria-expanded', 'false');
      }
    });
  }

  function toggleMenu(btn, menu) {
    if (!btn || !menu) return;
    const opening = menu.hidden;
    closeMenus();
    if (opening) {
      menu.hidden = false;
      btn.setAttribute('aria-expanded', 'true');
    }
  }

  menuPairs.forEach(([btn, menu]) => {
    btn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      toggleMenu(btn, menu);
    });
    btn.addEventListener('mouseenter', () => {
      if (anyMenuOpen() && menu.hidden) toggleMenu(btn, menu);
    });
  });

  document.addEventListener('click', (ev) => {
    if (!$('#appMenubar')?.contains(ev.target)) closeMenus();
  });

  function toggleExplorerDock() {
    document.body.classList.toggle('explorer-collapsed');
  }

  function toggleCompactNotes(force) {
    const next = typeof force === 'boolean' ? force : !document.body.classList.contains('compact-notes');
    document.body.classList.toggle('compact-notes', next);
    Prefs.set('compactNotes', next ? '1' : '0');
    if ($('#compactNotesState')) $('#compactNotesState').textContent = next ? 'On' : 'Off';
  }
  if (Prefs.get('compactNotes') === '1') toggleCompactNotes(true);

  $('#toggleExplorerBtn')?.addEventListener('click', toggleExplorerDock);
  $('#viewToggleExplorer')?.addEventListener('click', () => {
    closeMenus();
    toggleExplorerDock();
  });
  $('#viewToggleCompactNotes')?.addEventListener('click', () => {
    closeMenus();
    toggleCompactNotes();
  });

  $$('[data-menu-view]').forEach((item) => {
    item.addEventListener('click', () => {
      closeMenus();
      navigateToView(item.dataset.menuView);
    });
  });

  $$('[data-menu-tool]').forEach((item) => {
    item.addEventListener('click', () => {
      closeMenus();
      navigateToView('tools');
      setToolsFilter('all', '', 'all');
      const el = $(item.dataset.menuTool);
      if (el) {
        revealToolPanel(el.closest?.('article.panel[data-tool-cat]') || el);
        if (el.tagName === 'DETAILS') el.open = true;
        el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  });

  $('#tuningOpenMaps')?.addEventListener('click', () => {
    closeMenus();
    navigateToView('firmware');
    setFirmwareFilter('maps');
  });
  $('#tuningLoadBaseMap')?.addEventListener('click', () => {
    closeMenus();
    navigateToView('firmware');
    setFirmwareFilter('all');
    if ($('#mapsBaseBtn') && !$('#mapsBaseBtn').disabled) {
      $('#mapsBaseBtn').click();
    } else {
      toast('Select or connect an ECU with a protected base map first.', 'warn');
    }
  });
  $('#tuningOpenBuilder')?.addEventListener('click', () => {
    closeMenus();
    navigateToView('firmware');
    setFirmwareFilter('all');
    $('#mapBuilder')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });
  $('#tuningOpenAfrOverlay')?.addEventListener('click', () => {
    closeMenus();
    navigateToView('firmware');
    setFirmwareFilter('all');
    const details = document.querySelector('.map-log-tools');
    if (details) details.open = true;
    details?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });
  $('#tuningReadBackup')?.addEventListener('click', () => {
    closeMenus();
    navigateToView('firmware');
    setFirmwareFilter('backup');
  });
  $('#tuningCompareImages')?.addEventListener('click', () => {
    closeMenus();
    navigateToView('firmware');
    setFirmwareFilter('all');
    $('#memoryComparePanel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });
  $('#tuningValidateWrite')?.addEventListener('click', () => {
    closeMenus();
    navigateToView('firmware');
    setFirmwareFilter('write');
  });

  $$('#perspectiveBar [data-goto-view]').forEach((tab) => {
    tab.addEventListener('click', () => navigateToView(tab.dataset.gotoView));
  });

  $('#ribbonPollBtn')?.addEventListener('click', () => {
    if (!state.connected) {
      show('garage');
      return;
    }
    show('live');
    void prepareAndStartPolling();
  });

  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') {
      closeMenus();
      if (!$('#presetBrowserModal')?.classList.contains('hidden')) {
        closePresetBrowser();
        return;
      }
      if (!$('#prefsModal')?.classList.contains('hidden')) {
        closePreferencesModal();
      }
    }
    if ((ev.ctrlKey || ev.metaKey) && ev.key === ',') {
      ev.preventDefault();
      closeMenus();
      openPreferencesModal();
    }
    if ((ev.ctrlKey || ev.metaKey) && (ev.key === 'b' || ev.key === 'B')) {
      const tag = document.activeElement?.tagName;
      if (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT') {
        ev.preventDefault();
        toggleExplorerDock();
      }
    }
    if (ev.altKey && (ev.key === 'q' || ev.key === 'Q')) {
      ev.preventDefault();
      closeMenus();
      void exitApplication();
    }
  });

  /* ------------------------------------------- Quick Settings actions */
  $$('[data-qs-theme]').forEach((btn) => {
    btn.onclick = () => {
      applyTheme(btn.dataset.qsTheme);
      void api('/api/preferences', { method: 'POST', body: { theme: wsPrefs.theme } }).catch(() => {});
    };
  });
  $$('[data-qs-density]').forEach((btn) => {
    btn.onclick = () => {
      applyDensity(btn.dataset.qsDensity);
      void api('/api/preferences', { method: 'POST', body: { layout_density: wsPrefs.layout_density } }).catch(() => {});
    };
  });
  $$('[data-qs-temp]').forEach((btn) => {
    btn.onclick = () => {
      applyTempUnit(btn.dataset.qsTemp, { notify: true });
      void api('/api/preferences', { method: 'POST', body: { temp_unit: wsPrefs.temp_unit } }).catch(() => {});
    };
  });
  $('#qsPollInterval')?.addEventListener('change', (ev) => {
    applyPollInterval(ev.target.value);
    void api('/api/preferences', { method: 'POST', body: { poll_interval_ms: wsPrefs.poll_interval_ms } }).catch(() => {});
    toast(`Live polling cadence set to ${wsPrefs.poll_interval_ms} ms.`, 'ok');
  });
  $('#qsSavePreset')?.addEventListener('change', async (ev) => {
    wsPrefs.active_save_preset = ev.target.value;
    Prefs.set('activeSavePreset', wsPrefs.active_save_preset);
    await persistPreferencesToBackend({ active_save_preset: wsPrefs.active_save_preset });
    const p = activeSavePresetObj();
    if (p) toast(`Active save location: ${p.name} (${p.path})`, 'ok');
  });
  $('#qsLoadPreset')?.addEventListener('change', async (ev) => {
    wsPrefs.active_load_preset = ev.target.value;
    Prefs.set('activeLoadPreset', wsPrefs.active_load_preset);
    await persistPreferencesToBackend({ active_load_preset: wsPrefs.active_load_preset });
    const p = activeLoadPresetObj();
    if (p) toast(`Active load location: ${p.name} (${p.path})`, 'ok');
  });
  $('#openPreferencesBtn')?.addEventListener('click', () => {
    closeMenus();
    openPreferencesModal('appearance');
  });
  $('#menubarThemeToggle')?.addEventListener('click', () => {
    const next = resolveEffectiveTheme(wsPrefs.theme) === 'light' ? 'dark' : 'light';
    applyTheme(next);
    void api('/api/preferences', { method: 'POST', body: { theme: next } }).catch(() => {});
  });
  $('#menubarPresetSummary')?.addEventListener('click', () => {
    closeMenus();
    openPreferencesModal('save-presets');
  });

  /* ------------------------------------------- File menu actions */
  function insertPresetPathIntoInput(selector, presetPath) {
    const input = $(selector);
    if (!input || !presetPath) return;
    const base = presetPath.replace(/[/\\]+$/, '');
    const current = input.value.trim();
    const existingLeaf = current && !current.endsWith('/') && !current.endsWith('\\')
      ? current.split(/[/\\]/).pop()
      : '';
    input.value = existingLeaf && /\.[a-z0-9]{2,5}$/i.test(existingLeaf)
      ? `${base}/${existingLeaf}`
      : `${base}/`;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.focus();
  }

  $$('.preset-fill-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const p = activeLoadPresetObj();
      if (!p) return toast('No active Load Location Preset configured.', 'warn');
      insertPresetPathIntoInput(btn.dataset.presetTarget, p.path);
      toast(`Applied load preset “${p.name}”. Complete or select the filename.`, 'ok');
    });
  });

  $('#mapsBrowsePresetBtn')?.addEventListener('click', () => openPresetBrowser());

  $('#fileBrowseLoadPreset')?.addEventListener('click', () => {
    closeMenus();
    openPresetBrowser();
  });

  function navigateToView(view) {
    const navBtn = document.querySelector(`.nav[data-view="${view}"]`);
    if (navBtn) navBtn.click();
    else show(view);
  }

  window.guzziCloseMenus = closeMenus;
  window.guzziOpenWorkspaceTarget = ({ view, selector, openDetails } = {}) => {
    closeMenus();
    if (view) navigateToView(view);
    if (view === 'tools') setToolsFilter('all', '', 'all');
    if (view === 'firmware') setFirmwareFilter('all');
    if (openDetails) {
      const det = document.querySelector(openDetails);
      if (det && det.tagName === 'DETAILS') det.open = true;
    }
    if (selector) {
      const target = document.querySelector(selector);
      if (target) {
        if (view === 'tools') revealToolPanel(target.closest?.('article.panel[data-tool-cat]') || target);
        if (target.tagName === 'DETAILS') target.open = true;
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
        target.classList.add('help-focus-ring');
        setTimeout(() => target.classList.remove('help-focus-ring'), 2200);
      }
    }
  };

  $('#fileApplyLoadPreset')?.addEventListener('click', () => {
    closeMenus();
    navigateToView('firmware');
    setFirmwareFilter('all');
    const p = activeLoadPresetObj();
    if (p) insertPresetPathIntoInput('#mapsImagePath', p.path);
    $('#mapsCard')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    if (p) toast(`Inserted Load Preset “${p.name}” into Maps image path.`, 'ok');
  });

  $('#fileLoadProject')?.addEventListener('click', () => {
    closeMenus();
    navigateToView('firmware');
    setFirmwareFilter('all');
    $('#mapBuilder')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    $('#mapProjectFile')?.click();
  });

  $('#fileLoadCsvLog')?.addEventListener('click', () => {
    closeMenus();
    navigateToView('firmware');
    setFirmwareFilter('all');
    const details = document.querySelector('.map-log-tools');
    if (details) details.open = true;
    details?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    $('#mapLogFile')?.click();
  });

  $('#fileLoadManual')?.addEventListener('click', () => {
    closeMenus();
    show('tools');
    setToolsFilter('all', '', 'all');
    $('#workshopManual')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    $('#manualTextFile')?.click();
  });

  $('#fileLoadDtcRef')?.addEventListener('click', () => {
    closeMenus();
    show('faults');
    $('#harleyCodeReference')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    $('#harleyCodeFile')?.click();
  });

  async function ensureReportReady() {
    if (!state.report) {
      state.report = await api(`/api/report?temp_unit=${Temp.unit()}`);
      if ($('#reportText')) $('#reportText').textContent = state.report.text;
      if ($('#downloadReportBtn')) $('#downloadReportBtn').disabled = false;
      if ($('#downloadJsonBtn')) $('#downloadJsonBtn').disabled = false;
    }
    return state.report;
  }

  $('#fileSaveToPreset')?.addEventListener('click', async () => {
    closeMenus();
    try {
      const rep = await ensureReportReady();
      const saved = await api('/api/preferences/save-file', {
        method: 'POST',
        body: {
          name: `guzzionboard-report-${Date.now()}.txt`,
          content: rep.text,
          preset_id: wsPrefs.active_save_preset,
        },
      });
      toast(`Saved ${saved.name} to ${saved.preset_name} (${saved.dir})`, 'ok');
    } catch (err) {
      toast(`Could not save report to preset: ${err.message}`, 'bad');
    }
  });

  $('#fileSaveProject')?.addEventListener('click', () => {
    closeMenus();
    if (!maps.render) {
      show('firmware');
      toast('Render an ECU map in Maps & tables first to export a project.', 'warn');
      return;
    }
    $('#mapExportProjectBtn')?.click();
  });

  $('#fileExportLiveCsv')?.addEventListener('click', () => {
    closeMenus();
    exportLiveCsv();
  });

  $('#fileSaveReportTxt')?.addEventListener('click', async () => {
    closeMenus();
    try {
      const rep = await ensureReportReady();
      download(`guzzionboard-report-${Date.now()}.txt`, rep.text, 'text/plain');
    } catch (err) { toast(err.message, 'bad'); }
  });

  $('#fileSaveReportJson')?.addEventListener('click', async () => {
    closeMenus();
    try {
      const rep = await ensureReportReady();
      download(`guzzionboard-report-${Date.now()}.json`, JSON.stringify(rep.report, null, 2), 'application/json');
    } catch (err) { toast(err.message, 'bad'); }
  });

  $('#filePrintView')?.addEventListener('click', () => {
    closeMenus();
    printView();
  });

  $('#fileOpenExports')?.addEventListener('click', () => {
    closeMenus();
    window.gobDesktop?.openFolder('exports')
      .then((r) => toast(r.note || `Opened ${r.path}`, r.ok ? 'ok' : 'warn'))
      .catch((err) => toast(err.message, 'bad'));
  });

  $('#fileOpenData')?.addEventListener('click', () => {
    closeMenus();
    window.gobDesktop?.openFolder('data')
      .then((r) => toast(r.note || `Opened ${r.path}`, r.ok ? 'ok' : 'warn'))
      .catch((err) => toast(err.message, 'bad'));
  });

  $('#fileOpenPrefs')?.addEventListener('click', () => {
    closeMenus();
    openPreferencesModal('appearance');
  });

  async function exitApplication() {
    if (wsPrefs.confirm_before_exit) {
      const confirmed = await confirmDialog(
        'Exit GuzziOnBoard?',
        '<p>Disconnect any active motorcycle or simulator session, stop live polling, and exit GuzziOnBoard?</p>',
        'Exit Application',
        { tone: 'danger' },
      );
      if (!confirmed) return;
    }
    stopPolling();
    if (state.connected) {
      try {
        await api('/api/disconnect', { method: 'POST', body: {} });
        await refreshStatus();
      } catch (_) { /* best-effort disconnect before exit */ }
    }
    if (window.gobDesktop?.available) {
      try {
        const res = await window.gobDesktop.quit();
        if (!res.ok) {
          toast(res.note || 'Cannot exit while an operation is active.', 'warn');
          return;
        }
        $('#appExitedDetail').textContent = res.note || 'The desktop workstation is shutting down.';
        $('#appExitedOverlay')?.classList.remove('hidden');
      } catch (err) {
        toast(`Could not exit desktop host: ${err.message}`, 'bad');
      }
      return;
    }
    $('#appExitedOverlay')?.classList.remove('hidden');
  }

  $('#fileExitApp')?.addEventListener('click', () => {
    closeMenus();
    void exitApplication();
  });

  $('#appResumeBtn')?.addEventListener('click', () => {
    $('#appExitedOverlay')?.classList.add('hidden');
    toast('Workstation session resumed.', 'ok');
  });

  /* ------------------------------------------- IDE Chrome, Telemetry Strip & XDF Tree */
  function syncXdfTreeDock() {
    const dock = $('#xdfTreeDock');
    const list = $('#xdfTreeList');
    const titleEl = $('#xdfTreeTitle');
    const countEl = $('#xdfTreeCount');
    if (!dock || !list) return;
    const rendered = maps.render;
    const hasAnyXdfItems = rendered && (
      rendered.tables?.length || rendered.constants?.length
      || rendered.flags?.length || rendered.patches?.length
    );
    if (!hasAnyXdfItems) {
      dock.classList.add('hidden');
      list.innerHTML = '';
      if (countEl) countEl.textContent = '0';
      if (titleEl) titleEl.textContent = 'No definition loaded';
      return;
    }
    dock.classList.remove('hidden');
    const tables = rendered.tables || [];
    const constants = rendered.constants || [];
    const flags = rendered.flags || [];
    const patches = rendered.patches || [];
    const extraGroups = (constants.length ? 1 : 0) + (flags.length ? 1 : 0) + (patches.length ? 1 : 0);
    if (countEl) countEl.textContent = String(tables.length + extraGroups);
    if (titleEl) titleEl.textContent = rendered.xdf?.title || $('#xdfSelect')?.value || 'Loaded XDF';

    const filterQ = ($('#explorerSearchInput')?.value || '').trim().toLowerCase();
    const groupItems = [];
    if (constants.length) {
      groupItems.push({
        idx: -1,
        kind: 'constants',
        label: 'Scalars & Constants',
        dim: String(constants.length),
        search: 'scalars constants parameters',
      });
    }
    if (flags.length) {
      groupItems.push({
        idx: -2,
        kind: 'flags',
        label: 'Flags & Switches',
        dim: String(flags.length),
        search: 'flags switches boolean lambda',
      });
    }
    if (patches.length) {
      groupItems.push({
        idx: -3,
        kind: 'patches',
        label: 'Binary Patches',
        dim: String(patches.length),
        search: 'patches binary code',
      });
    }
    const tableItems = tables.map((t, idx) => ({
      idx,
      kind: 'table',
      label: t.title || `Table ${idx + 1}`,
      dim: `${t.rows}×${t.cols}`,
      search: `${t.title || ''} ${t.category || ''}`.toLowerCase(),
    }));
    const items = [...groupItems, ...tableItems];
    const filtered = filterQ ? items.filter((it) => it.search.includes(filterQ)) : items;
    list.innerHTML = filtered.slice(0, 60).map((it) => `
      <button type="button" class="xdf-tree-item" data-xdf-kind="${esc(it.kind)}" data-xdf-idx="${it.idx}">
        <span>${esc(it.label)}</span>
        <em>${esc(it.dim)}</em>
      </button>`).join('');

    $$('#xdfTreeList .xdf-tree-item').forEach((btn) => {
      btn.addEventListener('click', () => {
        show('firmware');
        setFirmwareFilter('all');
        const idx = Number(btn.dataset.xdfIdx);
        const kind = btn.dataset.xdfKind;
        if (kind === 'table') {
          const entries = $$('#mapsOut .map-table-entry');
          const entry = entries[idx];
          if (entry) {
            entry.hidden = false;
            entry.open = true;
            entry.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }
        } else {
          const selectorMap = {
            constants: '#mapsOut > details.xdf-section-constants',
            flags: '#mapsOut > details.xdf-section-flags',
            patches: '#mapsOut > details.xdf-section-patches',
          };
          const targetDet = $(selectorMap[kind] || '#mapsOut > details:not(.map-table-entry)');
          if (targetDet) {
            targetDet.open = true;
            targetDet.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }
        }
      });
    });
  }

  updateRibbonTelemetry = (samples = []) => {
    const strip = $('#topTelemetryStrip');
    if (!strip) return;
    if (!state.connected || !samples.length) {
      strip.classList.add('offline');
      if ($('#teleRpm')) $('#teleRpm').textContent = '----';
      if ($('#teleTemp')) $('#teleTemp').textContent = '--.-';
      if ($('#teleTps')) $('#teleTps').textContent = '--.-%';
      if ($('#teleVbat')) $('#teleVbat').textContent = '--.-V';
      return;
    }
    strip.classList.remove('offline');
    const findSample = (re) => samples.find((s) => !s.error && s.value !== null && (re.test(s.key) || re.test(s.name || '')));
    const rpmS = findSample(/\brpm\b|engine_speed/i);
    const tempS = findSample(/engine_temp|coolant|clt|head_temp|oil_temp/i);
    const tpsS = findSample(/\btps\b|throttle/i);
    const vbatS = findSample(/batt|volt|vbat/i);
    if ($('#teleRpm')) $('#teleRpm').textContent = rpmS ? String(Math.round(Number(rpmS.value))) : '----';
    if ($('#teleTemp')) $('#teleTemp').textContent = tempS ? Temp.text(tempS.value, tempS.unit) : '--.-';
    if ($('#teleTps')) $('#teleTps').textContent = tpsS ? `${Number(tpsS.value).toFixed(1)}${tpsS.unit || '%'}` : '--.-%';
    if ($('#teleVbat')) $('#teleVbat').textContent = vbatS ? `${Number(vbatS.value).toFixed(1)}V` : '--.-V';
  };

  updateIdeChrome = () => {
    const connected = Boolean(state.connected);
    document.body.classList.toggle('is-connected', connected);
    const ecu = state.selection?.ecu;
    const capabilities = new Set(ecu?.effective_capabilities || []);
    const canLive = connected && capabilities.has('live');
    if ($('#ribbonPollBtn')) {
      $('#ribbonPollBtn').disabled = !canLive;
      if (!connected) updateRibbonTelemetry([]);
    }
    if ($('#statusBarLed')) $('#statusBarLed').classList.toggle('on', connected);
    if ($('#statusBarLink')) {
      const simulated = ['simulator', 'cansim'].includes(state.selection?.transport);
      $('#statusBarLink').textContent = connected
        ? (simulated ? 'ONLINE · SIMULATOR' : `ONLINE · ${(state.selection?.transport || 'HW').toUpperCase()}`)
        : 'OFFLINE';
    }
    if ($('#statusBarEcu')) {
      $('#statusBarEcu').textContent = ecu ? `${ecu.display_name}` : 'none selected';
    }
    if ($('#statusBarXdf')) {
      const rendered = maps.render;
      $('#statusBarXdf').textContent = rendered
        ? `${rendered.xdf?.title || $('#xdfSelect')?.value || 'XDF'} (${rendered.tables?.length || 0} tables)`
        : 'no definition rendered';
    }
    if ($('#statusBarStaged')) {
      const count = maps.changes?.size || 0;
      $('#statusBarStaged').textContent = `${count} cell${count === 1 ? '' : 's'}`;
    }
    syncXdfTreeDock();
  };

  const mapsOutEl = $('#mapsOut');
  if (mapsOutEl && typeof MutationObserver !== 'undefined') {
    new MutationObserver(() => updateIdeChrome()).observe(mapsOutEl, { childList: true });
  }

  $('#explorerSearchInput')?.addEventListener('input', (ev) => {
    const q = ev.target.value.trim().toLowerCase();
    $$('#explorerNav .nav-group').forEach((grp) => {
      let groupVisible = 0;
      $$('.nav', grp).forEach((btn) => {
        const match = !q || btn.textContent.toLowerCase().includes(q) || (btn.dataset.view || '').includes(q);
        btn.classList.toggle('hidden', !match);
        if (match) groupVisible += 1;
      });
      grp.classList.toggle('hidden', groupVisible === 0);
    });
    syncXdfTreeDock();
  });

  /* ------------------------------------------- Section Organizers */
  let activeToolCat = 'all';
  let activeToolBrand = 'all';
  let toolsFocusMode = Prefs.get('toolsFocusMode', '0') === '1';
  let focusedToolId = '';
  let toolsJumpExpanded = false;
  const TOOLS_JUMP_COLLAPSED_LIMIT = 12;
  const collapsedToolBrands = new Set((() => {
    try {
      const parsed = JSON.parse(Prefs.get('toolsCollapsedBrands', '[]'));
      return Array.isArray(parsed) ? parsed.filter((x) => typeof x === 'string') : [];
    } catch (_) { return []; }
  })());
  function saveCollapsedToolBrands() {
    Prefs.set('toolsCollapsedBrands', JSON.stringify([...collapsedToolBrands]));
  }
  const MAKE_TO_TOOL_BRAND = {
    'Aprilia': 'aprilia',
    'Bajaj': 'bajaj',
    'BMW Motorrad': 'bmw',
    'Buell': 'buell',
    'CFMoto': 'cfmoto',
    'Ducati': 'ducati',
    'Harley-Davidson': 'harley',
    'Honda': 'honda',
    'Husqvarna': 'husqvarna',
    'Indian': 'indian',
    'Kawasaki': 'kawasaki',
    'KTM': 'ktm',
    'Moto Guzzi': 'moto-guzzi',
    'Suzuki': 'suzuki',
    'Triumph': 'triumph',
    'Yamaha': 'yamaha',
  };
  function revealToolPanel(panel) {
    if (!panel) return;
    if (panel.tagName === 'DETAILS') panel.open = true;
    const brands = toolBrandOf(panel);
    let changed = false;
    brands.forEach((b) => { if (collapsedToolBrands.delete(b)) changed = true; });
    if (changed) saveCollapsedToolBrands();
    if (toolsFocusMode && panel.id) focusedToolId = panel.id;
    if (changed || toolsFocusMode) setToolsFilter(activeToolCat, $('#toolsSearchInput')?.value || '', activeToolBrand);
  }
  updateToolsMyBikeBtn = () => {
    const btn = $('#toolsMyBikeBtn');
    if (!btn) return;
    const make = $('#makeSelect')?.value || state.resolved?.model?.make || '';
    const brandId = MAKE_TO_TOOL_BRAND[make];
    if (!brandId || !toolBrandById[brandId]) {
      btn.classList.add('hidden');
      btn.dataset.myBrand = '';
      return;
    }
    const label = toolBrandById[brandId].label;
    const active = activeToolBrand === brandId;
    btn.classList.remove('hidden');
    btn.classList.toggle('primary', active);
    btn.dataset.myBrand = brandId;
    btn.textContent = active ? `Showing: ${label}` : `My bike: ${label}`;
    btn.title = active ? 'Click to show all brands again' : `Show only ${label} workshop tools`;
  };

  /* The Tools bench is grouped by manufacturer, with the universal helpers in
   * their own "General" group first. Keep this list and the <select> in
   * index.html in step: the option value is the `data-tool-brand` token, and
   * the order here is the order the groups appear on the page. */
  const TOOL_BRANDS = [
    { id: 'general', label: 'General', note: 'works on any motorcycle, or needs no bike at all' },
    { id: 'aprilia', label: 'Aprilia', note: 'IAW 15P / 5AM / 7SM and MIU G3 definitions', oem: true },
    { id: 'bajaj', label: 'Bajaj', note: "RS200 Dell'Orto image checksum research", oem: true },
    { id: 'bmw', label: 'BMW Motorrad', note: '11-bit CAN broadcast frames', oem: true },
    { id: 'buell', label: 'Buell', note: 'DDFI / DDFI-2 / DDFI-3 serial and EEPROM', oem: true },
    { id: 'cfmoto', label: 'CFMoto', note: 'Bosch MSE6 offline record research', oem: true },
    { id: 'ducati', label: 'Ducati', note: 'Panigale Mitsubishi CAN layout', oem: true },
    { id: 'harley', label: 'Harley-Davidson', note: 'Delphi J1850 / CAN, Power Vision and Centurion files', oem: true },
    { id: 'honda', label: 'Honda', note: 'Keihin PGM-FI frames and source-ID checksums', oem: true },
    { id: 'husqvarna', label: 'Husqvarna', note: 'Keihin KMSK16 KWP2000 identifiers (shared with KTM)', oem: true },
    { id: 'indian', label: 'Indian', note: 'J1939 broadcast PGNs', oem: true },
    { id: 'kawasaki', label: 'Kawasaki', note: 'KDS K-Line identifiers and local IDs', oem: true },
    { id: 'ktm', label: 'KTM', note: 'Keihin KMSK16 KWP2000 identifiers and routines', oem: true },
    { id: 'moto-guzzi', label: 'Moto Guzzi', note: 'IAW 5AM image geometry and definition fit', oem: true },
    { id: 'suzuki', label: 'Suzuki', note: 'SDS K-Line all-sensors answer', oem: true },
    { id: 'triumph', label: 'Triumph', note: 'K-Line ISO 9141 mode 01 frames', oem: true },
    { id: 'yamaha', label: 'Yamaha', note: 'MT image checksum and dashboard stream observation', oem: true },
    { id: 'britek', label: 'BRT Juken', note: 'aftermarket Juken 5 map blocks' },
    { id: 'dynojet', label: 'Dynojet / dyno', note: 'JetDrive telemetry, not an ECU connection' },
    { id: 'rusefi', label: 'rusEFI', note: 'aftermarket controller, .ini definitions and serial pages' },
  ];

  const toolBrandById = Object.fromEntries(TOOL_BRANDS.map((brand) => [brand.id, brand]));

  function toolBrandOf(panel) {
    return (panel.dataset.toolBrand || 'general').split(/\s+/).filter(Boolean);
  }

  /* Group the bench in the DOM itself (not just with CSS order), so the
   * grouping also holds on a narrow screen and when the page is printed:
   * a heading per brand, then that brand's panels. */
  function initToolsBranding() {
    const view = $('#tools');
    if (!view || view.dataset.branded === '1') return;
    view.dataset.branded = '1';
    const panels = $$('#tools > article.panel[data-tool-cat]');
    TOOL_BRANDS.forEach((brand) => {
      const members = panels.filter((panel) => toolBrandOf(panel).includes(brand.id));
      if (!members.length) return;
      const heading = document.createElement('div');
      heading.className = 'tools-brand-heading';
      heading.dataset.brandHeading = brand.id;
      heading.innerHTML = '<button type="button" class="tools-brand-toggle" data-brand-collapse="' + esc(brand.id) + '" aria-expanded="true" title="Collapse or expand ' + esc(brand.label) + ' tools">'
        + '<svg class="ui-ico tools-brand-chev" viewBox="0 0 12 12" aria-hidden="true"><path d="m2.5 4.5 3.5 3.5 3.5-3.5"/></svg>'
        + '<span class="tools-brand-name">' + esc(brand.label) + '</span></button>'
        + '<span class="tools-brand-note">' + esc(brand.note) + '</span>'
        + '<span class="tools-brand-count" data-brand-count="' + esc(brand.id) + '">'
        + members.length + (members.length === 1 ? ' tool' : ' tools') + '</span>'
        + '<button type="button" class="btn small tools-brand-only" data-brand-only="' + esc(brand.id) + '"'
        + ' title="Show only ' + esc(brand.label) + ' tools">Only ' + esc(brand.label) + '</button>';
      view.appendChild(heading);
      members.forEach((panel) => view.appendChild(panel));
    });
    // Any panel whose brand token is not in the list stays visible at the end.
    panels.forEach((panel) => {
      if (!toolBrandOf(panel).some((token) => toolBrandById[token])) view.appendChild(panel);
    });
  }

  function setToolBrand(brand) {
    const next = brand && (brand === 'all' || toolBrandById[brand]) ? brand : 'all';
    activeToolBrand = next;
    const select = $('#toolsBrandSelect');
    if (select && select.value !== next) select.value = next;
    setToolsFilter(activeToolCat, $('#toolsSearchInput')?.value || '', next);
  }

  function renderToolsQuickJump(matchingPanels) {
    const box = $('#toolsQuickJump');
    if (!box) return;
    if (!matchingPanels.length) {
      box.innerHTML = '';
      box.classList.add('hidden');
      return;
    }
    box.classList.remove('hidden');
    // A wall of forty chips is clutter, and a clipped inner scrollbar reads
    // as broken. Show two tidy rows and offer one explicit way to see the
    // rest; short lists (a filtered brand or category) always show in full.
    const collapsible = matchingPanels.length > TOOLS_JUMP_COLLAPSED_LIMIT;
    const collapsed = collapsible && !toolsJumpExpanded;
    const chips = matchingPanels.map((panel) => {
      const title = panel.querySelector('h2, summary')?.textContent?.trim() || panel.id;
      const active = toolsFocusMode && panel.id === focusedToolId ? 'active' : '';
      return `<button type="button" class="tool-jump-chip ${active}" data-jump-tool="${esc(panel.id)}">${esc(title)}</button>`;
    }).join('');
    box.innerHTML = `<div class="tools-jump-chips${collapsed ? ' collapsed' : ''}">${chips}</div>`
      + (collapsible
        ? `<button type="button" class="tools-jump-toggle" id="toolsJumpToggle" aria-expanded="${toolsJumpExpanded}">`
          + `${toolsJumpExpanded ? 'Show less <svg class="ui-ico ui-ico-inline" viewBox="0 0 12 12" aria-hidden="true"><path d="m2.5 7.5 3.5-3.5 3.5 3.5"/></svg>' : `Show all ${matchingPanels.length} tools <svg class="ui-ico ui-ico-inline" viewBox="0 0 12 12" aria-hidden="true"><path d="m2.5 4.5 3.5 3.5 3.5-3.5"/></svg>`}</button>`
        : '');
    $('#toolsJumpToggle')?.addEventListener('click', () => {
      toolsJumpExpanded = !toolsJumpExpanded;
      setToolsFilter(activeToolCat, $('#toolsSearchInput')?.value || '');
    });
    $$('#toolsQuickJump [data-jump-tool]').forEach((chip) => {
      chip.addEventListener('click', () => {
        const id = chip.dataset.jumpTool;
        if (toolsFocusMode) {
          focusedToolId = id;
          setToolsFilter(activeToolCat, $('#toolsSearchInput')?.value || '');
        } else {
          const target = document.getElementById(id);
          if (target) {
            revealToolPanel(target);
            target.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }
        }
      });
    });
  }

  function setToolsFilter(category = activeToolCat, query = $('#toolsSearchInput')?.value || '',
                          brand = activeToolBrand) {
    initToolsBranding();
    activeToolCat = category;
    activeToolBrand = brand && (brand === 'all' || toolBrandById[brand]) ? brand : 'all';
    const needle = query.trim().toLowerCase();
    if ($('#toolsSearchInput') && $('#toolsSearchInput').value !== query) $('#toolsSearchInput').value = query;
    if ($('#toolsBrandSelect') && $('#toolsBrandSelect').value !== activeToolBrand) {
      $('#toolsBrandSelect').value = activeToolBrand;
    }
    $('#toolsSearchClear')?.classList.toggle('hidden',
      !needle && category === 'all' && activeToolBrand === 'all');
    $$('#toolsOrganizer [data-tool-filter]').forEach((btn) => {
      const on = btn.dataset.toolFilter === category;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    $$('#toolsOrganizer [data-brand-only]').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.brandOnly === activeToolBrand);
      btn.setAttribute('aria-pressed', btn.dataset.brandOnly === activeToolBrand ? 'true' : 'false');
    });
    const panels = $$('#tools > article.panel[data-tool-cat]');
    const matching = panels.filter((panel) => {
      const catMatch = category === 'all' || panel.dataset.toolCat === category;
      const brandMatch = activeToolBrand === 'all' || toolBrandOf(panel).includes(activeToolBrand);
      const textMatch = !needle || panel.textContent.toLowerCase().includes(needle);
      return catMatch && brandMatch && textMatch;
    });
    if (toolsFocusMode && matching.length && !matching.some((p) => p.id === focusedToolId)) {
      focusedToolId = matching[0].id;
    }
    const allowCollapse = !toolsFocusMode && !needle && category === 'all' && activeToolBrand === 'all';
    panels.forEach((panel) => {
      const isMatch = matching.includes(panel);
      const isCollapsed = allowCollapse && toolBrandOf(panel).some((b) => collapsedToolBrands.has(b));
      const visible = isMatch && !isCollapsed && (!toolsFocusMode || panel.id === focusedToolId);
      panel.classList.toggle('hidden', !visible);
    });
    // A group heading is shown when its brand is on screen and any of its
    // modules survived the category/search filter; the count says how many.
    const allHeadings = $$('#tools > [data-brand-heading]');
    allHeadings.forEach((heading) => {
      const brandId = heading.dataset.brandHeading;
      const inGroup = matching.filter((panel) => toolBrandOf(panel).includes(brandId));
      const brandOnScreen = activeToolBrand === 'all' || activeToolBrand === brandId;
      const anyVisible = !toolsFocusMode || inGroup.some((panel) => panel.id === focusedToolId);
      heading.classList.toggle('hidden', !brandOnScreen || !inGroup.length || !anyVisible);
      const isCollapsed = allowCollapse && collapsedToolBrands.has(brandId);
      heading.classList.toggle('is-collapsed', isCollapsed);
      const toggleBtn = heading.querySelector('[data-brand-collapse]');
      if (toggleBtn) {
        toggleBtn.setAttribute('aria-expanded', isCollapsed ? 'false' : 'true');
        toggleBtn.disabled = !allowCollapse;
      }
      const count = heading.querySelector(`[data-brand-count="${brandId}"]`);
      if (count) {
        const total = panels.filter((panel) => toolBrandOf(panel).includes(brandId)).length;
        count.textContent = inGroup.length === total
          ? `${total} tool${total === 1 ? '' : 's'}`
          : `${inGroup.length} of ${total} tools`;
      }
    });
    const collapseAllBtn = $('#toolsCollapseAllBtn');
    if (collapseAllBtn) {
      const visibleBrands = allHeadings.filter((h) => !h.classList.contains('hidden')).map((h) => h.dataset.brandHeading);
      const allCollapsed = allowCollapse && visibleBrands.length > 0 && visibleBrands.every((b) => collapsedToolBrands.has(b));
      collapseAllBtn.classList.toggle('hidden', !allowCollapse);
      collapseAllBtn.textContent = allCollapsed ? 'Expand all' : 'Collapse all';
      collapseAllBtn.setAttribute('aria-pressed', allCollapsed ? 'true' : 'false');
    }
    const shown = matching.length;
    if ($('#toolsCountBadge')) $('#toolsCountBadge').textContent = `${shown} of ${panels.length} tools`;
    const badge = $('#toolsBrandBadge');
    if (badge) {
      badge.textContent = activeToolBrand === 'all'
        ? 'All brands'
        : `${toolBrandById[activeToolBrand].label} · ${shown} tool${shown === 1 ? '' : 's'}`;
      badge.classList.toggle('filtered', activeToolBrand !== 'all');
    }
    const focusBanner = $('#toolsFocusBanner');
    if (focusBanner) {
      if (toolsFocusMode && shown > 0) {
        const cur = matching.find((p) => p.id === focusedToolId);
        const curName = cur?.querySelector('h2, summary')?.textContent?.trim() || 'Tool';
        focusBanner.classList.remove('hidden');
        focusBanner.innerHTML = `<span><b>Single-tool focus:</b> ${esc(curName)} (1 of ${shown} matching)</span>`
          + '<span class="muted small">Pick another chip above or switch back to 2-Column Bench.</span>';
      } else {
        focusBanner.classList.add('hidden');
      }
    }
    $('#tools')?.classList.toggle('tools-focus-mode', toolsFocusMode);
    if ($('#toolsFocusModeBtn')) {
      $('#toolsFocusModeBtn').textContent = toolsFocusMode ? 'Single-Tool Focus' : '2-Column Bench';
      $('#toolsFocusModeBtn').classList.toggle('primary', toolsFocusMode);
    }
    updateToolsMyBikeBtn?.();
    $('#toolsEmptyNote')?.classList.toggle('hidden', shown > 0);
    renderToolsQuickJump(matching);
  }

  $('#toolsFocusModeBtn')?.addEventListener('click', () => {
    toolsFocusMode = !toolsFocusMode;
    Prefs.set('toolsFocusMode', toolsFocusMode ? '1' : '0');
    setToolsFilter(activeToolCat, $('#toolsSearchInput')?.value || '');
  });

  $('#toolsCollapseAllBtn')?.addEventListener('click', () => {
    const headings = $$('#tools > [data-brand-heading]:not(.hidden)');
    const ids = headings.map((h) => h.dataset.brandHeading);
    const allCollapsed = ids.length > 0 && ids.every((b) => collapsedToolBrands.has(b));
    if (allCollapsed) collapsedToolBrands.clear();
    else ids.forEach((b) => collapsedToolBrands.add(b));
    saveCollapsedToolBrands();
    setToolsFilter(activeToolCat, $('#toolsSearchInput')?.value || '');
  });

  $('#toolsMyBikeBtn')?.addEventListener('click', () => {
    const id = $('#toolsMyBikeBtn')?.dataset.myBrand;
    if (!id) return;
    setToolBrand(activeToolBrand === id ? 'all' : id);
  });

  $$('#toolsOrganizer [data-tool-filter]').forEach((btn) => {
    btn.addEventListener('click', () => setToolsFilter(btn.dataset.toolFilter));
  });
  $('#toolsBrandSelect')?.addEventListener('change', (ev) => setToolBrand(ev.target.value));
  $('#tools')?.addEventListener('click', (ev) => {
    const collapse = ev.target.closest?.('[data-brand-collapse]');
    if (collapse && !collapse.disabled) {
      const id = collapse.dataset.brandCollapse;
      if (collapsedToolBrands.has(id)) collapsedToolBrands.delete(id);
      else collapsedToolBrands.add(id);
      saveCollapsedToolBrands();
      setToolsFilter(activeToolCat, $('#toolsSearchInput')?.value || '');
      return;
    }
    const only = ev.target.closest?.('[data-brand-only]');
    if (!only) return;
    setToolBrand(only.dataset.brandOnly === activeToolBrand ? 'all' : only.dataset.brandOnly);
    $('#tools .tools-brand-heading:not(.hidden)')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });
  $('#toolsSearchInput')?.addEventListener('input', (ev) => setToolsFilter(activeToolCat, ev.target.value));
  $('#toolsSearchClear')?.addEventListener('click', () => setToolsFilter('all', '', 'all'));
  setToolsFilter('all', '');
  updateIdeChrome();

  function setFirmwareFilter(category = 'all') {
    $$('#firmwareOrganizer [data-fw-filter]').forEach((btn) => {
      const on = btn.dataset.fwFilter === category;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    $$('#firmware > article.panel[data-fw-cat]').forEach((panel) => {
      if (panel.id === 'securityPanel' && isHostedDemo()) return;
      const visible = category === 'all' || panel.dataset.fwCat === category;
      panel.classList.toggle('hidden', !visible);
    });
  }

  $$('#firmwareOrganizer [data-fw-filter]').forEach((btn) => {
    btn.addEventListener('click', () => setFirmwareFilter(btn.dataset.fwFilter));
  });
  $$('#firmwareOrganizer [data-fw-jump]').forEach((btn) => {
    btn.addEventListener('click', () => {
      setFirmwareFilter('all');
      const target = $(btn.dataset.fwJump);
      target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  });

  /* ------------------------------------------- Preset Folder Browser */
  function closePresetBrowser() {
    $('#presetBrowserModal')?.classList.add('hidden');
  }

  async function refreshPresetBrowserList(presetId) {
    const select = $('#presetBrowserSelect');
    const chosenId = presetId || select?.value || wsPrefs.active_load_preset;
    if (select) {
      select.innerHTML = (wsPrefs.load_presets || [])
        .map((p) => `<option value="${esc(p.id)}">${esc(p.name)} (${esc(p.kind || 'any')})</option>`).join('');
      if (chosenId) select.value = chosenId;
    }
    const listEl = $('#presetBrowserFiles');
    const noteEl = $('#presetBrowserPathNote');
    if (listEl) listEl.innerHTML = '<p class="muted small">Reading folder entries…</p>';
    try {
      const res = await api(`/api/preferences/browse?scope=load&preset_id=${encodeURIComponent(chosenId)}`);
      if (noteEl) {
        noteEl.innerHTML = `Directory: <code>${esc(res.path)}</code> ${res.exists ? '' : '· <b>folder not created yet</b>'}`;
      }
      if (!listEl) return;
      if (!res.files || !res.files.length) {
        listEl.innerHTML = '<p class="muted small">No files found in this preset directory yet. You can still insert its folder path into Maps or Memory tools.</p>';
        return;
      }
      listEl.innerHTML = res.files.map((f) => `
        <div class="preset-file-row">
          <div class="preset-meta">
            <strong>${esc(f.name)}</strong>
            <code>${esc(f.path)} · ${(Number(f.size || 0) / 1024).toFixed(1)} KiB</code>
          </div>
          <div class="preset-actions">
            <button type="button" class="btn small primary" data-use-preset-file="maps" data-file-path="${esc(f.path)}">Use in Maps</button>
            <button type="button" class="btn small" data-use-preset-file="validate" data-file-path="${esc(f.path)}">Validate</button>
            <button type="button" class="btn small" data-use-preset-file="canlog" data-file-path="${esc(f.path)}">CAN Log</button>
          </div>
        </div>`).join('');
      listEl.querySelectorAll('[data-use-preset-file]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const path = btn.dataset.filePath;
          const dest = btn.dataset.usePresetFile;
          closePresetBrowser();
          if (dest === 'maps') {
            show('firmware');
            setFirmwareFilter('all');
            if ($('#mapsImagePath')) {
              $('#mapsImagePath').value = path;
              $('#mapsImagePath').dispatchEvent(new Event('input', { bubbles: true }));
            }
            $('#mapsCard')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            toast(`Selected ${path} in Maps & tables.`, 'ok');
          } else if (dest === 'validate') {
            show('firmware');
            setFirmwareFilter('all');
            if ($('#imagePath')) {
              $('#imagePath').value = path;
              $('#imagePath').dispatchEvent(new Event('input', { bubbles: true }));
            }
            $('#validatePanel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            toast(`Selected ${path} for image validation.`, 'ok');
          } else if (dest === 'canlog') {
            show('discovery');
            if ($('#canlogPath')) {
              $('#canlogPath').value = path;
              $('#canlogPath').dispatchEvent(new Event('input', { bubbles: true }));
            }
            toast(`Selected ${path} in CAN identifier discovery.`, 'ok');
          }
        });
      });
    } catch (err) {
      if (listEl) listEl.innerHTML = `<p class="muted small">Could not browse preset folder: ${esc(err.message)}</p>`;
    }
  }

  function openPresetBrowser(presetId) {
    $('#presetBrowserModal')?.classList.remove('hidden');
    void refreshPresetBrowserList(presetId || wsPrefs.active_load_preset);
  }

  $('#presetBrowserSelect')?.addEventListener('change', (ev) => void refreshPresetBrowserList(ev.target.value));
  $('#presetBrowserRefreshBtn')?.addEventListener('click', () => void refreshPresetBrowserList($('#presetBrowserSelect')?.value));
  $('#presetBrowserManageBtn')?.addEventListener('click', () => {
    closePresetBrowser();
    openPreferencesModal('load-presets');
  });
  $('#presetBrowserCloseX')?.addEventListener('click', closePresetBrowser);
  $('#presetBrowserCloseBtn')?.addEventListener('click', closePresetBrowser);
  $('#presetBrowserModal')?.addEventListener('click', (ev) => {
    if (ev.target.id === 'presetBrowserModal') closePresetBrowser();
  });

  /* ------------------------------------------- Preferences Modal */
  function switchPrefsTab(tabName) {
    $$('#prefsModal [data-prefs-tab]').forEach((btn) => {
      const on = btn.dataset.prefsTab === tabName;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    $$('#prefsModal [data-prefs-pane]').forEach((pane) => {
      pane.classList.toggle('hidden', pane.dataset.prefsPane !== tabName);
    });
  }

  $$('#prefsModal [data-prefs-tab]').forEach((btn) => {
    btn.addEventListener('click', () => switchPrefsTab(btn.dataset.prefsTab));
  });

  function renderPresetsLists() {
    const saveContainer = $('#prefSavePresetsList');
    if (saveContainer) {
      saveContainer.innerHTML = (wsPrefs.save_presets || []).map((p) => {
        const isActive = p.id === wsPrefs.active_save_preset;
        return `<div class="preset-row ${isActive ? 'active' : ''}" data-save-preset-row="${esc(p.id)}">
          <div class="preset-meta">
            <strong>${esc(p.name)}</strong>
            ${isActive ? '<span class="pill">Active</span>' : ''}
            ${p.builtin ? '<span class="pill ghost">Built-in</span>' : '<span class="pill ghost">Custom</span>'}
            <code>${esc(p.path)}</code>
            ${p.description ? `<span class="muted small">${esc(p.description)}</span>` : ''}
          </div>
          <div class="preset-actions">
            ${isActive ? '' : `<button type="button" class="btn small primary" data-save-preset-activate="${esc(p.id)}">Set Active</button>`}
            <button type="button" class="btn small" data-save-preset-edit="${esc(p.id)}">Edit</button>
            ${p.builtin ? '' : `<button type="button" class="btn small danger" data-save-preset-delete="${esc(p.id)}">Delete</button>`}
          </div>
        </div>`;
      }).join('');

      saveContainer.querySelectorAll('[data-save-preset-activate]').forEach((btn) => {
        btn.onclick = () => {
          wsPrefs.active_save_preset = btn.dataset.savePresetActivate;
          syncPresetSelectorsUI();
          $('#prefsStatusMsg').textContent = 'Active save preset updated (click Save Preferences to persist).';
        };
      });
      saveContainer.querySelectorAll('[data-save-preset-edit]').forEach((btn) => {
        btn.onclick = () => {
          const item = wsPrefs.save_presets.find((p) => p.id === btn.dataset.savePresetEdit);
          if (!item) return;
          editingSaveId = item.id;
          $('#prefSaveNameInput').value = item.name;
          $('#prefSavePathInput').value = item.path;
          $('#prefSaveDescInput').value = item.description || '';
          $('#prefSaveFormTitle').textContent = `Edit Save Preset: ${item.name}`;
          $('#prefCancelSaveEditBtn')?.classList.remove('hidden');
          $('#prefSavePathInput').focus();
        };
      });
      saveContainer.querySelectorAll('[data-save-preset-delete]').forEach((btn) => {
        btn.onclick = () => {
          const id = btn.dataset.savePresetDelete;
          wsPrefs.save_presets = wsPrefs.save_presets.filter((p) => p.id !== id);
          if (wsPrefs.active_save_preset === id && wsPrefs.save_presets.length) {
            wsPrefs.active_save_preset = wsPrefs.save_presets[0].id;
          }
          syncPresetSelectorsUI();
        };
      });
    }

    const loadContainer = $('#prefLoadPresetsList');
    if (loadContainer) {
      loadContainer.innerHTML = (wsPrefs.load_presets || []).map((p) => {
        const isActive = p.id === wsPrefs.active_load_preset;
        return `<div class="preset-row ${isActive ? 'active' : ''}" data-load-preset-row="${esc(p.id)}">
          <div class="preset-meta">
            <strong>${esc(p.name)}</strong>
            ${isActive ? '<span class="pill">Active</span>' : ''}
            <span class="pill ghost">${esc(p.kind || 'any')}</span>
            <code>${esc(p.path)}</code>
            ${p.description ? `<span class="muted small">${esc(p.description)}</span>` : ''}
          </div>
          <div class="preset-actions">
            ${isActive ? '' : `<button type="button" class="btn small primary" data-load-preset-activate="${esc(p.id)}">Set Active</button>`}
            <button type="button" class="btn small" data-load-preset-browse="${esc(p.id)}">Browse</button>
            <button type="button" class="btn small" data-load-preset-edit="${esc(p.id)}">Edit</button>
            ${p.builtin ? '' : `<button type="button" class="btn small danger" data-load-preset-delete="${esc(p.id)}">Delete</button>`}
          </div>
        </div>`;
      }).join('');

      loadContainer.querySelectorAll('[data-load-preset-activate]').forEach((btn) => {
        btn.onclick = () => {
          wsPrefs.active_load_preset = btn.dataset.loadPresetActivate;
          syncPresetSelectorsUI();
          $('#prefsStatusMsg').textContent = 'Active load preset updated (click Save Preferences to persist).';
        };
      });
      loadContainer.querySelectorAll('[data-load-preset-browse]').forEach((btn) => {
        btn.onclick = () => {
          closePreferencesModal();
          openPresetBrowser(btn.dataset.loadPresetBrowse);
        };
      });
      loadContainer.querySelectorAll('[data-load-preset-edit]').forEach((btn) => {
        btn.onclick = () => {
          const item = wsPrefs.load_presets.find((p) => p.id === btn.dataset.loadPresetEdit);
          if (!item) return;
          editingLoadId = item.id;
          $('#prefLoadNameInput').value = item.name;
          $('#prefLoadKindSelect').value = item.kind || 'any';
          $('#prefLoadPathInput').value = item.path;
          $('#prefLoadDescInput').value = item.description || '';
          $('#prefLoadFormTitle').textContent = `Edit Load Preset: ${item.name}`;
          $('#prefCancelLoadEditBtn')?.classList.remove('hidden');
          $('#prefLoadPathInput').focus();
        };
      });
      loadContainer.querySelectorAll('[data-load-preset-delete]').forEach((btn) => {
        btn.onclick = () => {
          const id = btn.dataset.loadPresetDelete;
          wsPrefs.load_presets = wsPrefs.load_presets.filter((p) => p.id !== id);
          if (wsPrefs.active_load_preset === id && wsPrefs.load_presets.length) {
            wsPrefs.active_load_preset = wsPrefs.load_presets[0].id;
          }
          syncPresetSelectorsUI();
        };
      });
    }
  }

  function resetSavePresetForm() {
    editingSaveId = null;
    if ($('#prefSaveNameInput')) $('#prefSaveNameInput').value = '';
    if ($('#prefSavePathInput')) $('#prefSavePathInput').value = '';
    if ($('#prefSaveDescInput')) $('#prefSaveDescInput').value = '';
    if ($('#prefSaveFormTitle')) $('#prefSaveFormTitle').textContent = 'Add or Update Save Location Preset';
    $('#prefCancelSaveEditBtn')?.classList.add('hidden');
  }

  function resetLoadPresetForm() {
    editingLoadId = null;
    if ($('#prefLoadNameInput')) $('#prefLoadNameInput').value = '';
    if ($('#prefLoadKindSelect')) $('#prefLoadKindSelect').value = 'images';
    if ($('#prefLoadPathInput')) $('#prefLoadPathInput').value = '';
    if ($('#prefLoadDescInput')) $('#prefLoadDescInput').value = '';
    if ($('#prefLoadFormTitle')) $('#prefLoadFormTitle').textContent = 'Add or Update Load Location Preset';
    $('#prefCancelLoadEditBtn')?.classList.add('hidden');
  }

  function makeSlugId(name, existingList) {
    const base = name.toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 36) || 'preset';
    const prefix = /^[a-z0-9]/.test(base) ? base : `p-${base}`;
    let candidate = prefix;
    let n = 2;
    const used = new Set(existingList.map((p) => p.id));
    while (used.has(candidate)) {
      candidate = `${prefix}-${n}`;
      n += 1;
    }
    return candidate;
  }

  $('#prefAddSavePresetBtn')?.addEventListener('click', () => {
    const name = $('#prefSaveNameInput').value.trim();
    const path = $('#prefSavePathInput').value.trim();
    const description = $('#prefSaveDescInput').value.trim();
    if (!name || !path) return toast('Enter both a preset name and directory path.', 'bad');
    if (editingSaveId) {
      const target = wsPrefs.save_presets.find((p) => p.id === editingSaveId);
      if (target) {
        target.name = name;
        target.path = path;
        target.description = description;
      }
    } else {
      if (wsPrefs.save_presets.length >= 25) return toast('At most 25 save presets are supported.', 'bad');
      const id = makeSlugId(name, wsPrefs.save_presets);
      wsPrefs.save_presets.push({ id, name, path, description, builtin: false });
      wsPrefs.active_save_preset = id;
    }
    resetSavePresetForm();
    syncPresetSelectorsUI();
    $('#prefsStatusMsg').textContent = `Save preset “${name}” staged — click Save Preferences to persist.`;
  });
  $('#prefCancelSaveEditBtn')?.addEventListener('click', resetSavePresetForm);

  $('#prefAddLoadPresetBtn')?.addEventListener('click', () => {
    const name = $('#prefLoadNameInput').value.trim();
    const kind = $('#prefLoadKindSelect').value || 'any';
    const path = $('#prefLoadPathInput').value.trim();
    const description = $('#prefLoadDescInput').value.trim();
    if (!name || !path) return toast('Enter both a preset name and directory path.', 'bad');
    if (editingLoadId) {
      const target = wsPrefs.load_presets.find((p) => p.id === editingLoadId);
      if (target) {
        target.name = name;
        target.kind = kind;
        target.path = path;
        target.description = description;
      }
    } else {
      if (wsPrefs.load_presets.length >= 25) return toast('At most 25 load presets are supported.', 'bad');
      const id = makeSlugId(name, wsPrefs.load_presets);
      wsPrefs.load_presets.push({ id, name, kind, path, description, builtin: false });
      wsPrefs.active_load_preset = id;
    }
    resetLoadPresetForm();
    syncPresetSelectorsUI();
    $('#prefsStatusMsg').textContent = `Load preset “${name}” staged — click Save Preferences to persist.`;
  });
  $('#prefCancelLoadEditBtn')?.addEventListener('click', resetLoadPresetForm);

  // Live preview inside Preferences modal
  $$('input[name="prefThemeRadio"]').forEach((radio) => {
    radio.addEventListener('change', () => {
      if (radio.checked) applyTheme(radio.value);
    });
  });
  $('#prefDensitySelect')?.addEventListener('change', (ev) => applyDensity(ev.target.value));
  $('#prefTempSelect')?.addEventListener('change', (ev) => applyTempUnit(ev.target.value));
  $('#prefPollIntervalSelect')?.addEventListener('change', (ev) => applyPollInterval(ev.target.value));

  function openPreferencesModal(initialTab = 'appearance') {
    const radio = document.querySelector(`input[name="prefThemeRadio"][value="${wsPrefs.theme}"]`);
    if (radio) radio.checked = true;
    if ($('#prefDensitySelect')) $('#prefDensitySelect').value = wsPrefs.layout_density;
    if ($('#prefTempSelect')) $('#prefTempSelect').value = wsPrefs.temp_unit;
    if ($('#prefPollIntervalSelect')) $('#prefPollIntervalSelect').value = String(wsPrefs.poll_interval_ms);
    if ($('#prefDefaultSessionMode')) $('#prefDefaultSessionMode').value = wsPrefs.default_session_mode;
    if ($('#prefConfirmExitChk')) $('#prefConfirmExitChk').checked = Boolean(wsPrefs.confirm_before_exit);
    resetSavePresetForm();
    resetLoadPresetForm();
    renderPresetsLists();
    switchPrefsTab(initialTab);
    if ($('#prefsStatusMsg')) $('#prefsStatusMsg').textContent = 'Changes to theme, density, and units preview live.';
    $('#prefsModal')?.classList.remove('hidden');
  }

  function closePreferencesModal() {
    $('#prefsModal')?.classList.add('hidden');
  }

  $('#prefsCloseX')?.addEventListener('click', closePreferencesModal);
  $('#prefsCancelBtn')?.addEventListener('click', closePreferencesModal);
  $('#prefsModal')?.addEventListener('click', (ev) => {
    if (ev.target.id === 'prefsModal') closePreferencesModal();
  });

  $('#prefsSaveBtn')?.addEventListener('click', async () => {
    const chosenTheme = document.querySelector('input[name="prefThemeRadio"]:checked')?.value || wsPrefs.theme;
    const chosenDensity = $('#prefDensitySelect')?.value || wsPrefs.layout_density;
    const chosenTemp = $('#prefTempSelect')?.value || wsPrefs.temp_unit;
    const chosenPoll = Number($('#prefPollIntervalSelect')?.value || wsPrefs.poll_interval_ms);
    const chosenSessionMode = $('#prefDefaultSessionMode')?.value === 'hardware' ? 'hardware' : 'simulator';
    const chosenConfirmExit = Boolean($('#prefConfirmExitChk')?.checked);

    applyTheme(chosenTheme);
    applyDensity(chosenDensity);
    applyTempUnit(chosenTemp);
    applyPollInterval(chosenPoll);
    wsPrefs.default_session_mode = chosenSessionMode;
    wsPrefs.confirm_before_exit = chosenConfirmExit;
    Prefs.set('defaultSessionMode', chosenSessionMode);
    Prefs.set('confirmBeforeExit', String(chosenConfirmExit));

    if (!state.connected && !isHostedDemo()) {
      const modeRadio = document.querySelector(`input[name="mode"][value="${chosenSessionMode}"]`);
      if (modeRadio && !modeRadio.checked) {
        modeRadio.checked = true;
        modeRadio.dispatchEvent(new Event('change', { bubbles: true }));
      }
    }

    try {
      await persistPreferencesToBackend({
        theme: wsPrefs.theme,
        layout_density: wsPrefs.layout_density,
        temp_unit: wsPrefs.temp_unit,
        poll_interval_ms: wsPrefs.poll_interval_ms,
        confirm_before_exit: wsPrefs.confirm_before_exit,
        default_session_mode: wsPrefs.default_session_mode,
        save_presets: wsPrefs.save_presets,
        active_save_preset: wsPrefs.active_save_preset,
        load_presets: wsPrefs.load_presets,
        active_load_preset: wsPrefs.active_load_preset,
      });
      closePreferencesModal();
      toast('Workstation preferences saved.', 'ok');
    } catch (_) { /* error toast already shown */ }
  });

  $('#prefExportBtn')?.addEventListener('click', () => {
    const payload = {
      schema: 'guzzionboard.preferences/v1',
      theme: wsPrefs.theme,
      layout_density: wsPrefs.layout_density,
      temp_unit: wsPrefs.temp_unit,
      poll_interval_ms: wsPrefs.poll_interval_ms,
      confirm_before_exit: wsPrefs.confirm_before_exit,
      default_session_mode: wsPrefs.default_session_mode,
      save_presets: wsPrefs.save_presets,
      active_save_preset: wsPrefs.active_save_preset,
      load_presets: wsPrefs.load_presets,
      active_load_preset: wsPrefs.active_load_preset,
    };
    download('guzzionboard-preferences.json', JSON.stringify(payload, null, 2) + '\n', 'application/json');
  });

  $('#prefImportBtn')?.addEventListener('click', () => $('#prefImportFile')?.click());
  $('#prefImportFile')?.addEventListener('change', async (ev) => {
    const file = ev.target.files?.[0];
    ev.target.value = '';
    if (!file) return;
    try {
      if (file.size > 512 * 1024) throw new Error('Preferences JSON exceeds 512 KiB.');
      const parsed = JSON.parse(await file.text());
      const updated = await persistPreferencesToBackend(parsed);
      if (updated.theme) applyTheme(updated.theme);
      if (updated.layout_density) applyDensity(updated.layout_density);
      if (updated.temp_unit) applyTempUnit(updated.temp_unit);
      if (updated.poll_interval_ms) applyPollInterval(updated.poll_interval_ms);
      wsPrefs.confirm_before_exit = Boolean(updated.confirm_before_exit);
      wsPrefs.default_session_mode = updated.default_session_mode || 'simulator';
      Prefs.set('confirmBeforeExit', String(wsPrefs.confirm_before_exit));
      Prefs.set('defaultSessionMode', wsPrefs.default_session_mode);
      openPreferencesModal('appearance');
      toast(`Imported preferences from ${file.name}.`, 'ok');
    } catch (err) {
      toast(`Import failed: ${err.message}`, 'bad');
    }
  });

  $('#prefResetBtn')?.addEventListener('click', async () => {
    try {
      const fresh = await persistPreferencesToBackend({ reset: true });
      wsPrefs = { ...FALLBACK_PREFS(), ...fresh };
      applyTheme(fresh.theme || 'dark');
      applyDensity(fresh.layout_density || 'comfortable');
      applyTempUnit(fresh.temp_unit || 'C');
      applyPollInterval(fresh.poll_interval_ms || 250);
      wsPrefs.confirm_before_exit = true;
      wsPrefs.default_session_mode = 'simulator';
      Prefs.set('confirmBeforeExit', 'true');
      Prefs.set('defaultSessionMode', 'simulator');
      syncPresetSelectorsUI();
      openPreferencesModal('appearance');
      toast('Preferences restored to defaults.', 'ok');
    } catch (_) { /* error toast already shown */ }
  });

  // Load persisted save/load presets from backend on startup without clobbering
  // explicit per-tab localStorage presentation preferences.
  (async function initServerPreferences() {
    try {
      const serverPrefs = await api('/api/preferences');
      if (Array.isArray(serverPrefs.save_presets)) wsPrefs.save_presets = serverPrefs.save_presets;
      if (Array.isArray(serverPrefs.load_presets)) wsPrefs.load_presets = serverPrefs.load_presets;
      if (serverPrefs.active_save_preset) wsPrefs.active_save_preset = serverPrefs.active_save_preset;
      if (serverPrefs.active_load_preset) wsPrefs.active_load_preset = serverPrefs.active_load_preset;
      if (Prefs.get('theme') === null && serverPrefs.theme) applyTheme(serverPrefs.theme, { persistLocal: false });
      syncPresetSelectorsUI();
    } catch (_) { /* fallback presets remain active */ }
  })();
}


/* ------------------------------------------------- guided tune workflow --
 *
 * The stepper rules live in web/tune-workflow.js so the tests can read the same
 * answer the page draws; this block only renders and calls. The order of the
 * steps, and the refusals behind them, are the server's (see
 * guzzionboard/tune_workflow.py): every handler below just passes `status`
 * through the module and redraws.
 */
const tuneFlow = (() => {
  const flow = {
    status: null,
    readiness: null,
    suggestions: null,
    chosen: { definition: '', image: '', make: '', profile: '', table: '' },
    accepted: [],
    lastChecksum: null,
    lastChecklist: null,
    lastChecklistFiles: null,
  };

  const out = (id) => document.getElementById(id);

  function fail(err) {
    const detail = (err && err.payload && err.payload.error) || (err && err.message) || 'failed';
    return `<div class="gate-card bad"><h4>Refused</h4><p class="small">${esc(detail)}</p></div>`;
  }

  function drawStepper(status) {
    const view = TuneWorkflow.describe(status);
    const host = out('tuneStepper');
    if (!host) return view;
    host.innerHTML = view.steps.map((step) => (
      `<div class="tune-step" data-state="${step.state}" data-step="${esc(step.step)}">`
      + `<b>${esc(step.label)}</b>`
      + `<span>${esc(step.state === 'done' ? 'done' : (step.blockedBy || step.blurb))}</span>`
      + '</div>'
    )).join('');
    return view;
  }

  function drawNotes(view, skip = []) {
    const host = out('tuneNotes');
    if (!host) return;
    host.innerHTML = (view.notes || []).filter((note) => skip.indexOf(note.kind) < 0).map((note) => (
      `<p class="${esc(note.kind)}">${esc(note.text)}</p>`
    )).join('');
  }

  function drawReadiness() {
    const host = out('tuneReadinessOut');
    if (!host || !flow.readiness) return;
    const rows = TuneWorkflow.readinessRows(flow.readiness)
      .filter((row) => row.startable);
    const summary = flow.readiness.summary || {};
    // The server counts these; deriving them here is how the panel once managed
    // to advertise a make the Start step then refused to open.
    const editableCount = summary.tunable_offline ?? rows.filter((row) => row.editable).length;
    const startableCount = summary.startable ?? rows.length;
    const stoppedAtEdit = rows.filter((row) => !row.editable);
    const authoredOnly = summary.editable_on_authored_only || [];
    host.innerHTML = `<p class="small">${esc(String(editableCount))} of `
      + `${esc(String(summary.makes ?? '?'))} makes have tables for offline editing`
      + (authoredOnly.length
        ? `, ${esc(String(authoredOnly.length))} of them only with unreviewed `
          + `definitions (${esc(authoredOnly.join(', '))}) and nothing certifies the result`
        : '')
      + `. ${esc(String(startableCount))} can start a session, because a definition is all a `
      + 'session needs until the edit stage. '
      + (stoppedAtEdit.length
        ? `${esc(stoppedAtEdit.map((row) => `${row.make} (${(row.blockedFamilies || [])
          .map((family) => family.family || family.stage || 'blocked').join(', ')
          || 'no checksum path'})`).join(', '))} `
          + 'stop at the edit stage: a definition ships but no checksum path does, so the '
          + 'build would produce a file nothing can certify. '
        : '')
      + `${esc(String(summary.flash_open ?? 0))} of ${esc(String(summary.profiles ?? '?'))} `
      + 'profiles have an open default flash gate. '
      + ((summary.source_authorizable_profiles || []).length
        ? `Documented-source session authorization is available for ${esc(summary.source_authorizable_profiles.join(', '))}; a local bench test is not a prerequisite. `
        : '')
      + 'Startable makes: '
      + esc(rows.map((row) => row.make).join(', ') || 'none')
      + '. Everything else is listed in Firmware &rarr; Maps with the stage that blocks it.</p>'
      // A profile count is not an ECU count. Where the server has a recorded
      // family census, say how many families the make actually spans and how
      // many of them can even get a definition - the rest are not "coming
      // later", they have no public layout to author from.
      + coverageSummary(flow.readiness);
  }

  function coverageSummary(report) {
    const makes = Array.isArray(report && report.makes) ? report.makes : [];
    const withCensus = makes.filter((make) => make.ecu_families
      && make.ecu_families.recorded);
    if (!withCensus.length) return '';
    const lines = withCensus.map((make) => {
      const coverage = make.ecu_families;
      const readable = coverage.families
        .filter((family) => family.definitions_can_be_authored)
        .map((family) => `${family.name} (${family.model_count} models)`);
      return `${esc(make.make)} spans ${esc(String(coverage.family_count))} ECU `
        + `families: ${readable.length
          ? `a dump can become a definition for ${esc(readable.join(', '))}`
          : 'none of them has a readable dump layout in this build'}`
        + (coverage.unresolved_models && coverage.unresolved_models.length
          ? `; ${esc(String(coverage.unresolved_models.length))} model(s) have no `
            + 'recorded hardware'
          : '');
    });
    return '<p class="small">' + lines.join(' ') + '. Tap a make in Firmware &rarr; '
      + 'Maps for the per-family limits.</p>';
  }

  function drawStart() {
    const host = out('tuneStepBody');
    if (!host) return;
    const makes = TuneWorkflow.readinessRows(flow.readiness || {})
      .filter((row) => row.startable);
    if (!makes.length) {
      host.innerHTML = '<div class="gate-card warn"><h4>No startable make in this build</h4>'
        + '<p class="small">No catalog make has both a definition and a checksum path here, '
        + 'so there is nothing to walk through. See docs/TUNING_PER_MOTORCYCLE.md.</p></div>';
      return;
    }
    const options = (flow.readiness.makes || [])
      .filter((make) => makes.some((row) => row.make === make.make))
      // An authored definition starts a session too, so it belongs in this list;
      // leaving it out made the panel promise a make its own Start step hid.
      .flatMap((make) => make.profiles
        .filter((profile) => (profile.definitions || []).length
          || (profile.authored_definitions || []).length)
        .map((profile) => `<option value="${esc(make.make + '|' + profile.profile)}">`
          + `${esc(make.make)} &middot; ${esc(profile.family)} (${esc(profile.profile)})`
          + `${(profile.definitions || []).length ? ''
            : profile.authored_definitions.some((row) => row.recovered)
              ? ' &middot; recovered, unreviewed' : ' &middot; authored here, unreviewed'}`
          + '</option>'));
    host.innerHTML = '<div class="toolbar">'
      + '<label class="inline">Make and ECU <select id="tuneMakeProfile">'
      + options.join('') + '</select></label>'
      + '<button type="button" class="btn primary" id="tuneStartBtn">Start a session</button>'
      + '</div>'
      + '<p class="muted small">A session holds the definition, image and edits by hash and '
      + 'expires after four hours.</p>';
    const button = out('tuneStartBtn');
    if (button) button.onclick = start;
  }

  async function start() {
    const pick = (out('tuneMakeProfile') || {}).value || '';
    const [make, profile] = pick.split('|');
    try {
      const result = await api('/api/tune/sessions', {
        method: 'POST', body: { make, profile },
      });
      flow.chosen.make = make;
      flow.chosen.profile = profile;
      await refresh(result.status);
      toast('Session started.', 'ok');
    } catch (err) {
      out('tuneStepBody').innerHTML = fail(err);
    }
  }

  function drawDefinition(status) {
    const host = out('tuneStepBody');
    const make = (flow.readiness.makes || []).find((entry) => entry.make === flow.chosen.make);
    const profile = make && make.profiles.find((entry) => entry.profile === flow.chosen.profile);
    const definitions = (profile && profile.definitions) || [];
    const authored = (profile && profile.authored_definitions) || [];
    host.innerHTML = '<h3>1. Definition</h3>'
      + '<p class="muted small">The definitions this make ships for its ECU family. The server '
      + 'hashes the exact bytes it parses, and the build later proves it used the same file.</p>'
      + (authored.length
        ? '<p class="muted small">An authored definition is listed too. Its tables are the '
          + 'author\'s claims, it is not part of the bundled library, and because it declares '
          + 'no checksum nothing certifies the result.</p>'
        : '')
      + '<div class="toolbar"><label class="inline">Definition <select id="tuneDefinition">'
      + definitions.map((row) => `<option value="${esc(row.xdf_filename)}">`
        + `${esc(row.xdf_filename)}${row.research_only ? ' (research only)' : ''}</option>`).join('')
      + authored.map((row) => `<option value="${esc(row.xdf_filename)}">`
        + `${esc(row.xdf_filename)} ${row.recovered ? '(recovered, not reviewed)' : '(authored, not reviewed)'}</option>`).join('')
      + '</select></label>'
      + '<button type="button" class="btn primary" id="tuneDefinitionBtn">Pin definition</button>'
      + '</div>'
      + (status.definition
        ? `<div class="gate-card ok"><h4>${esc(status.definition.filename)}</h4>`
          + `<p class="small">${esc(String(status.definition.tables))} tables &middot; `
          + `sha256 ${esc(String(status.definition.sha256).slice(0, 16))}</p></div>`
        : '');
    const button = out('tuneDefinitionBtn');
    if (button) {
      button.onclick = async () => {
        try {
          const result = await api('/api/tune/definition', {
            method: 'POST',
            body: { session_id: status.session_id, definition: out('tuneDefinition').value },
          });
          flow.chosen.definition = out('tuneDefinition').value;
          await refresh(result.status);
        } catch (err) { host.querySelector('#tuneStepBodyError')?.remove(); host.insertAdjacentHTML('beforeend', fail(err)); }
      };
    }
  }

  function drawSource(status) {
    const host = out('tuneStepBody');
    host.innerHTML = '<h3>2. Image</h3>'
      + '<p class="muted small">An existing dump of this ECU. The workflow hashes it and refuses '
      + 'edits against anything else; it never reads from a motorcycle itself.</p>'
      + '<div class="toolbar"><label class="inline">Image path '
      + `<input type="text" id="tuneImage" size="52" placeholder="~/.guzzionboard/images/....bin" `
      + `value="${esc(flow.chosen.image)}"></label>`
      + '<button type="button" class="btn small preset-fill-btn" data-preset-target="#tuneImage">'
      + 'Use Load Preset</button>'
      + '<button type="button" class="btn primary" id="tuneSourceBtn">Load image</button></div>'
      + (status.source
        ? `<div class="gate-card ok"><h4>Image loaded</h4><p class="small">`
          + `${esc(status.source.path)} &middot; ${esc(String(status.source.bytes))} bytes &middot; `
          + `sha256 ${esc(String(status.source.sha256).slice(0, 16))}</p></div>`
        : '');
    const button = out('tuneSourceBtn');
    if (button) {
      button.onclick = async () => {
        const path = (out('tuneImage') || {}).value.trim();
        flow.chosen.image = path;
        try {
          const result = await api('/api/tune/source', {
            method: 'POST', body: { session_id: status.session_id, path },
          });
          if (result.definition_matches_size === false) {
            toast('That image is not the size this definition describes.', 'bad');
          }
          await refresh(result.status);
        } catch (err) { host.insertAdjacentHTML('beforeend', fail(err)); }
      };
    }
  }

  function drawEdits(status) {
    const host = out('tuneStepBody');
    const review = status.review;
    host.innerHTML = '<h3>3. Edits</h3>'
      + '<p class="muted small">Start from an offline wideband log to get review-only proposals, '
      + 'then tick the cells you accept. Proposals that differ by less than one raw step are '
      + 'reported but not offered, because no edit can represent them. No edit is staged until you '
      + 'accept it, and the review below is the ordinary plan a hand-typed change would produce.</p>'
      + '<div class="toolbar"><label class="inline">Table '
      + `<input type="text" id="tuneTable" size="18" placeholder="0x6768 or a title" `
      + `value="${esc(flow.chosen.table)}"></label>`
      + '<label class="inline">Log file <input type="file" id="tuneLogFile" '
      + 'accept=".csv,.json,text/csv,application/json"></label>'
      + '<button type="button" class="btn" id="tuneSuggestBtn">Analyse log</button></div>'
      + '<div class="toolbar"><label class="inline">X column <input type="text" id="tuneLogX" '
      + 'size="8" value="rpm"></label>'
      + '<label class="inline">Y column <input type="text" id="tuneLogY" size="8" value="map"></label>'
      + '<label class="inline">Wideband column <input type="text" id="tuneLogAfr" size="10" '
      + 'value="wideband"></label>'
      + '<label class="inline">Target AFR column <input type="text" id="tuneLogTarget" size="10" '
      + 'value="target"></label></div>'
      + '<p class="muted small">Channel names must match the log\'s own columns; the analysis refuses '
      + 'a table whose axes repeat a breakpoint, because a cell could not be named uniquely.</p>'
      + '<div id="tuneSuggestions"></div>'
      + (review ? '<div id="tuneReviewBlock"></div>' : '');
    const button = out('tuneSuggestBtn');
    if (button) {
      button.onclick = async () => {
        const table = (out('tuneTable') || {}).value.trim();
        flow.chosen.table = table;
        if (!table) return toast('Name the table to analyse.', 'bad');
        try {
          const rows = await fetchTextRows();
          const result = await api('/api/tune/log-suggestions', {
            method: 'POST',
            body: {
              session_id: status.session_id, table, rows,
              x_channel: ((out('tuneLogX') || {}).value || '').trim(),
              y_channel: ((out('tuneLogY') || {}).value || '').trim(),
              measured_afr_channel: ((out('tuneLogAfr') || {}).value || '').trim(),
              target_afr_channel: ((out('tuneLogTarget') || {}).value || '').trim(),
              min_samples: 10,
            },
          });
          flow.suggestions = result;
          flow.accepted = [];
          drawSuggestions(status);
        } catch (err) {
          out('tuneSuggestions').innerHTML = fail(err);
        }
      };
    }
  }

  /** Read a log into row objects. JSON array or headed CSV, nothing else. */
  async function fetchTextRows() {
    // The page cannot open a local file by path, and must not pretend to: the
    // operator picks it with the file input the panel adds for CSV/JSON logs.
    const input = out('tuneLogFile');
    if (!input || !input.files || !input.files.length) {
      throw new Error('choose the log file with the file picker first - the browser cannot read a path on its own');
    }
    const text = await input.files[0].text();
    const trimmed = text.trim();
    if (trimmed.startsWith('[')) {
      const rows = JSON.parse(trimmed);
      if (!Array.isArray(rows)) throw new Error('the JSON log must be a list of row objects');
      return rows;
    }
    const lines = trimmed.split(/\r?\n/).filter((line) => line.trim());
    if (lines.length < 2) throw new Error('the CSV log needs a header and at least one row');
    const header = lines[0].split(',').map((name) => name.trim());
    return lines.slice(1).map((line) => {
      const cells = line.split(',');
      const row = {};
      header.forEach((name, index) => {
        const raw = (cells[index] ?? '').trim();
        const numeric = Number(raw);
        row[name] = raw !== '' && Number.isFinite(numeric) ? numeric : raw;
      });
      return row;
    });
  }

  function drawSuggestions(status) {
    const host = out('tuneSuggestions');
    if (!host) return;
    const summary = TuneWorkflow.summariseSuggestions(flow.suggestions);
    host.innerHTML = `<p class="small">${esc(summary.text)}</p>`
      + (summary.offered.length
        ? '<table><thead><tr><th></th><th>Cell</th><th>X</th><th>Y</th>'
          + '<th>Correction</th><th>Samples</th><th>New value</th></tr></thead><tbody>'
          + summary.offered.map((candidate) => (
            `<tr class="tune-suggest-row" data-cell="${esc(candidate._cell)}">`
            + `<td><input type="checkbox" class="tune-accept" value="${esc(candidate._cell)}"></td>`
            + `<td>${esc(candidate._cell)}</td><td>${esc(candidate._x)}</td>`
            + `<td>${esc(candidate._y)}</td>`
            + `<td>${esc(candidate._correction_percent.toFixed(2))}%</td>`
            + `<td>${esc(String(candidate._samples))}</td>`
            + `<td>${esc(String(candidate.value))}</td></tr>`
          )).join('')
          + '</tbody></table>'
          + '<div class="toolbar"><button type="button" class="btn primary" id="tuneAcceptBtn">'
          + 'Stage the ticked cells</button></div>'
        : '');
    const accept = out('tuneAcceptBtn');
    if (accept) {
      accept.onclick = async () => {
        const ticked = Array.from(document.querySelectorAll('.tune-accept:checked'))
          .map((node) => node.value);
        if (!ticked.length) return toast('Tick at least one cell.', 'bad');
        const changes = TuneWorkflow.acceptedChanges(flow.suggestions.candidates, ticked);
        try {
          const result = await api('/api/tune/edits', {
            method: 'POST', body: { session_id: status.session_id, changes },
          });
          flow.accepted = ticked;
          await refresh(result.status);
        } catch (err) { host.insertAdjacentHTML('beforeend', fail(err)); }
      };
    }
  }

  function drawReview(status, target) {
    const host = target || out('tuneReviewBlock');
    if (!host || !status.review) return;
    const review = status.review;
    host.innerHTML = '<div class="gate-card warn">'
      + `<p class="small">Plan ${esc(String(review.plan_sha256).slice(0, 16))} &middot; `
      + `source ${esc(String(review.source.sha256).slice(0, 16))} &middot; `
      + `output ${esc(String(review.output_sha256).slice(0, 16))}</p></div>`
      + '<table><thead><tr><th>Table</th><th>Cell</th><th>Before</th><th>After</th>'
      + '<th>Quantised</th></tr></thead><tbody>'
      + (review.changes || []).map((change) => `<tr><td>${esc(change.title || change.id)}</td>`
        + `<td>${esc(change.row + ':' + change.col)}</td>`
        + `<td>${esc(String(change.before))}</td><td>${esc(String(change.after))}</td>`
        + `<td>${change.quantized ? 'yes' : 'no'}</td></tr>`).join('')
      + '</tbody></table>';
  }

  function drawFinalize(status) {
    const host = out('tuneStepBody');
    const view = TuneWorkflow.describe(status);
    host.innerHTML = '<h3>4. Build</h3>'
      + '<p class="muted small">This writes a <b>new file on this machine</b> and a manifest '
      + 'recording the source, definition, plan and output hashes. It does not write to an ECU, '
      + 'and a verified checksum is a fact about the file, not the motorcycle\'s acceptance.</p>'
      + '<h4>Review this exact plan</h4>'
      + '<div id="tuneReviewBlock"></div>'
      + '<p class="muted small">Every changed cell, the value it had and the value that will be '
      + 'written. "Quantised" means the requested value was rounded to the step this definition '
      + 'can store.</p>'
      + '<p class="small">Repeat the acknowledgement exactly:</p>'
      + `<p class="small"><code>${esc(view.acknowledgement)}</code></p>`
      + '<div class="toolbar"><input type="text" id="tuneAck" placeholder="type it">'
      + '<label class="inline"><input type="checkbox" id="tuneRepair"> also write the '
      + 'checksum-repaired copy</label>'
      + '<label class="inline"><input type="checkbox" id="tuneMeasured"> I measured this '
      + 'change on the machine</label>'
      + '<button type="button" class="btn primary" id="tuneBuildBtn">Build the tune file</button>'
      + '</div>';
    drawReview(status);
    const button = out('tuneBuildBtn');
    if (button) {
      button.onclick = async () => {
        const typed = (out('tuneAck') || {}).value;
        if (!TuneWorkflow.acknowledgementAccepted(typed, view.acknowledgement)) {
          return toast('That is not the exact acknowledgement; copy it from the line above.', 'bad');
        }
        try {
          const result = await api('/api/tune/finalize', {
            method: 'POST',
            body: {
              session_id: status.session_id,
              acknowledgement: typed,
              expected_plan_sha256: (status.review || {}).plan_sha256,
              apply_checksum_repair: Boolean((out('tuneRepair') || {}).checked),
              measured: Boolean((out('tuneMeasured') || {}).checked),
              recommendation: {
                mode: flow.suggestions ? 'afr-log' : 'operator',
                title: flow.suggestions ? 'Offline wideband log' : 'Operator edit',
                rationale: flow.suggestions
                  ? `Accepted ${flow.accepted.length} cell(s) from the reviewed log proposals.`
                  : 'Typed in the guided workflow, reviewed by hash before the build.',
              },
            },
          });
          flow.lastChecksum = result.checksum || null;
          flow.lastChecklist = result.checklist || null;
          flow.lastChecklistFiles = result.checklist_files || null;
          await refresh(result.status);
          toast(`Built ${result.path}`, 'ok');
        } catch (err) { host.insertAdjacentHTML('beforeend', fail(err)); }
      };
    }
  }

  function drawBuilt(status) {
    const host = out('tuneStepBody');
    const built = status.built || {};
    const checksum = flow.lastChecksum || null;
    host.innerHTML = '<h3>5. Built</h3>'
      + '<div class="gate-card ok"><h4>New file written</h4>'
      + `<p class="small">${esc(built.path || '')}</p>`
      + `<p class="small">plan ${esc(String(built.plan_sha256 || '').slice(0, 16))} &middot; `
      + `output ${esc(String(built.output_sha256 || '').slice(0, 16))}`
      + (checksum ? ` &middot; checksum ${esc(checksum.status)}` : '')
      + '</p></div>'
      + '<p class="muted small">Nothing was written to a motorcycle. Verify this file fits your '
      + 'ECU and configuration independently; a checksum that matches is a fact about the file, '
      + 'not the ECU\'s acceptance, a signature, or permission to flash.</p>'
      + checklistBlock(flow.lastChecklist)
      + '<div class="toolbar"><button type="button" class="btn" id="tuneAnotherBtn">'
      + 'Start another session</button></div>';
    const again = out('tuneAnotherBtn');
    if (again) {
      again.onclick = () => {
        flow.status = null;
        flow.suggestions = null;
        flow.accepted = [];
        flow.lastChecksum = null;
        flow.lastChecklist = null;
        flow.lastChecklistFiles = null;
        draw(null);
      };
    }
  }

  /** The checklist that was written beside the package, item by item. */
  function checklistBlock(checklist) {
    if (!checklist || !Array.isArray(checklist.items)) return '';
    const summary = checklist.summary || {};
    const files = flow.lastChecklistFiles || {};
    return '<h4>Review checklist</h4>'
      + `<p class="small">${esc(String(summary.verified ?? 0))} of `
      + `${esc(String(summary.total ?? checklist.items.length))} verified. Written beside the `
      + `tune as <code>${esc(String(files.json || '').split('/').pop())}</code> and `
      + `<code>${esc(String(files.markdown || '').split('/').pop())}</code>.</p>`
      + '<table><thead><tr><th></th><th>Item</th><th>Note</th></tr></thead><tbody>'
      + checklist.items.map((item) => (
        // Words, not check glyphs: the packaged browser fonts carry "·" and
        // "→" but not U+2713/U+2610, and a mark that renders as nothing makes a
        // verified row look identical to an open one.
        `<tr><td class="tune-mark ${item.status === 'verified' ? 'ok' : 'open'}">`
        + `${item.status === 'verified' ? 'OK' : 'open'}</td>`
        + `<td>${esc(item.ask)}</td><td>${esc(item.note || '')}</td></tr>`
      )).join('')
      + '</tbody></table>';
  }

  function draw(status) {
    drawStepper(status);
    const view = TuneWorkflow.describe(status);
    // The built card states the path and hashes itself; repeating it below is
    // two places to keep in step.
    drawNotes(view, status && status.built ? ['built'] : []);
    if (!status) { drawStart(); return; }
    if (status.built) { drawBuilt(status); return; }
    if (view.next === 'definition' || !status.definition) { drawDefinition(status); return; }
    if (!status.source) { drawSource(status); return; }
    if (!status.review) { drawEdits(status); return; }
    if (view.next === 'finalize') { drawFinalize(status); return; }
    drawEdits(status);
  }

  async function refresh(status) {
    if (status) flow.status = status;
    draw(flow.status);
  }

  async function boot() {
    if (!out('tuneWorkflowCard')) return;
    try {
      flow.readiness = await api('/api/tune/readiness');
    } catch (err) {
      out('tuneReadinessOut').innerHTML = `<p class="small">Readiness unavailable: ${esc(err.message)}</p>`;
      flow.readiness = { makes: [], summary: {} };
    }
    drawReadiness();
    // Draw the empty stepper too: the five steps are the panel's explanation of
    // what a session will ask for, and they belong on screen before one exists.
    draw(flow.status);
  }

  return { boot, refresh, _state: state };
})();

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => tuneFlow.boot());
} else {
  tuneFlow.boot();
}
