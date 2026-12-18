/* Definition Authoring panel (#definitionAuthoringPanel in #firmware).
 *
 * Wires the three provenance-gated backend routes:
 *   - GET  /api/tune/definitions         (list bundled + user + authored XDFs)
 *   - POST /api/tune/definitions/screen  (entropy/flatness region screening)
 *   - POST /api/tune/definitions/build   (save unreviewed .xdf to authored-xdfs)
 *
 * Never invents map names or citations, never touches the bundled library, and
 * refreshes the Maps & tables selector after a definition is saved.
 */
(() => {
  'use strict';

  const panel = document.getElementById('definitionAuthoringPanel');
  if (!panel) return;

  const $ = (id) => document.getElementById(id);
  const escapeText = (v) => (typeof esc === 'function' ? esc(v)
    : String(v ?? '').replace(/[&<>"']/g, (c) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    )));

  let rowCounter = 0;

  function setStatus(kind, msg) {
    const el = $('daStatus');
    if (!el) return;
    if (!msg) {
      el.innerHTML = '';
      return;
    }
    const cls = kind === 'ok' ? 'gate-card ok' : (kind === 'warn' ? 'gate-card warn' : 'gate-card bad');
    el.innerHTML = `<div class="${cls}"><p class="small">${escapeText(msg)}</p></div>`;
  }

  function setOut(obj) {
    const pre = $('daOut');
    if (!pre) return;
    try {
      const txt = typeof obj === 'string' ? obj : JSON.stringify(obj, null, 2);
      pre.textContent = txt.length > 200000 ? txt.slice(0, 200000) + '\n... (truncated)' : txt;
    } catch (_) {
      pre.textContent = String(obj);
    }
  }

  function parseIntAuto(raw, fallback) {
    const s = String(raw ?? '').trim();
    if (!s) return fallback;
    const n = Number(s);
    return Number.isInteger(n) ? n : NaN;
  }

  function addTableRow(prefill = {}) {
    const host = $('daTablesHost');
    if (!host) return;
    rowCounter += 1;
    const row = document.createElement('div');
    row.className = 'da-table-row';
    row.dataset.rowId = String(rowCounter);
    const addrStr = prefill.address !== undefined && prefill.address !== null
      ? `0x${Number(prefill.address).toString(16).toUpperCase()}`
      : '';
    row.innerHTML = `
      <label class="inline">Title <input type="text" class="da-f-title" size="18" value="${escapeText(prefill.title || '')}" placeholder="Fuel_Main"></label>
      <label class="inline">Address <input type="text" class="da-f-addr" size="10" value="${escapeText(addrStr)}" placeholder="0x12000"></label>
      <label class="inline">Rows <input type="number" class="da-f-rows" min="1" max="256" value="${escapeText(String(prefill.rows || 1))}" style="width:4.5rem"></label>
      <label class="inline">Cols <input type="number" class="da-f-cols" min="1" max="256" value="${escapeText(String(prefill.cols || 1))}" style="width:4.5rem"></label>
      <label class="inline">Bytes
        <select class="da-f-width">
          <option value="1"${prefill.element_bytes === 1 ? ' selected' : ''}>1 (8-bit)</option>
          <option value="2"${!prefill.element_bytes || prefill.element_bytes === 2 ? ' selected' : ''}>2 (16-bit)</option>
          <option value="4"${prefill.element_bytes === 4 ? ' selected' : ''}>4 (32-bit)</option>
        </select>
      </label>
      <label class="inline">Endian
        <select class="da-f-endian">
          <option value="be">BE</option>
          <option value="le"${prefill.little_endian ? ' selected' : ''}>LE</option>
        </select>
      </label>
      <label class="inline"><input type="checkbox" class="da-f-signed"${prefill.signed ? ' checked' : ''}> Signed</label>
      <label class="inline">Equation <input type="text" class="da-f-eq" size="10" value="${escapeText(prefill.equation || 'X')}"></label>
      <label class="inline">Units <input type="text" class="da-f-units" size="8" value="${escapeText(prefill.units || '')}" placeholder="deg / ms"></label>
      <label class="inline">Source <input type="text" class="da-f-source" size="26" value="${escapeText(prefill.source || '')}" placeholder="Required (&ge;8 chars): citation"></label>
      <button type="button" class="btn small da-remove-row" title="Remove table row">&times;</button>
      <details class="da-axes-details" style="flex-basis:100%;margin-top:0.25rem">
        <summary class="muted small">Axes &amp; layout (optional)</summary>
        <div class="toolbar">
          <label class="inline"><input type="checkbox" class="da-f-colmajor"${prefill.column_major ? ' checked' : ''}> Column-major (0x4)</label>
          <label class="inline">X addr <input type="text" class="da-x-addr" size="8" placeholder="0x..."></label>
          <select class="da-x-width"><option value="1">1B</option><option value="2" selected>2B</option><option value="4">4B</option></select>
          <select class="da-x-endian"><option value="be">BE</option><option value="le">LE</option></select>
          <label class="inline"><input type="checkbox" class="da-x-signed"> Sgn</label>
          <input type="text" class="da-x-eq" size="8" value="X" placeholder="eq">
          <input type="text" class="da-x-units" size="6" placeholder="RPM">
        </div>
        <div class="toolbar">
          <label class="inline">Y addr <input type="text" class="da-y-addr" size="8" placeholder="0x..."></label>
          <select class="da-y-width"><option value="1">1B</option><option value="2" selected>2B</option><option value="4">4B</option></select>
          <select class="da-y-endian"><option value="be">BE</option><option value="le">LE</option></select>
          <label class="inline"><input type="checkbox" class="da-y-signed"> Sgn</label>
          <input type="text" class="da-y-eq" size="8" value="X" placeholder="eq">
          <input type="text" class="da-y-units" size="6" placeholder="%">
        </div>
      </details>
    `;
    row.querySelector('.da-remove-row')?.addEventListener('click', () => row.remove());
    host.appendChild(row);
  }

  function renderRegions(res) {
    const host = $('daScreenOut');
    if (!host) return;
    const regions = Array.isArray(res.regions) ? res.regions : [];
    if (!regions.length) {
      host.innerHTML = '<p class="muted small">No non-flat, non-code-entropy candidate regions found in this dump.</p>';
      return;
    }
    const shaShort = String(res.sha256 || '').slice(0, 16);
    let html = `<p class="small"><b>${regions.length} candidate region(s)</b> &middot; `
      + `${escapeText(String(res.bytes ?? res.size ?? '?'))} bytes &middot; `
      + `sha256 <code>${escapeText(shaShort)}</code>. `
      + `<span class="muted">Click a fitting shape to seed an authored table row (you must still supply title &amp; source citation).</span></p>`
      + '<div class="ote-table-wrap"><table class="data-table compact"><thead><tr>'
      + '<th>Start</th><th>End</th><th>Bytes</th><th>Entropy</th><th>Top fitting shapes</th>'
      + '</tr></thead><tbody>';
    regions.slice(0, 64).forEach((reg, idx) => {
      const start = Number(reg.start ?? 0);
      const end = Number(reg.end ?? start);
      const len = end - start;
      const ent = reg.entropy !== undefined ? Number(reg.entropy).toFixed(2) : '—';
      const shapes = Array.isArray(reg.candidate_shapes || reg.shapes)
        ? (reg.candidate_shapes || reg.shapes).slice(0, 6)
        : [];
      const btns = shapes.map((sh) => `<button type="button" class="btn small da-pick-shape" `
        + `data-start="${start}" data-rows="${Number(sh.rows)}" data-cols="${Number(sh.cols)}" `
        + `data-width="${Number(sh.element_bytes || 2)}">`
        + `${Number(sh.rows)}&times;${Number(sh.cols)} (${Number(sh.element_bytes || 2)}B)</button>`).join(' ');
      html += `<tr><td><code>0x${start.toString(16).toUpperCase()}</code></td>`
        + `<td><code>0x${end.toString(16).toUpperCase()}</code></td>`
        + `<td>${len}</td><td>${escapeText(ent)}</td>`
        + `<td>${btns || `<button type="button" class="btn small da-pick-shape" data-start="${start}" data-rows="1" data-cols="16" data-width="2">Use 0x${start.toString(16).toUpperCase()}</button>`}</td></tr>`;
    });
    html += '</tbody></table></div>';
    if (regions.length > 64) {
      html += `<p class="muted small">Showing first 64 of ${regions.length} regions; full JSON below.</p>`;
    }
    host.innerHTML = html;
    host.querySelectorAll('.da-pick-shape').forEach((btn) => {
      btn.addEventListener('click', () => {
        addTableRow({
          address: Number(btn.dataset.start),
          rows: Number(btn.dataset.rows),
          cols: Number(btn.dataset.cols),
          element_bytes: Number(btn.dataset.width),
        });
      });
    });
  }

  async function runScreen() {
    const path = ($('daImagePath')?.value || '').trim();
    if (!path) {
      setStatus('warn', 'Enter an absolute local dump path first.');
      return;
    }
    setStatus('', '');
    setOut('Screening dump...');
    try {
      const res = await api('/api/tune/definitions/screen', { method: 'POST', body: { path } });
      setOut(res);
      if (res.sha256 && $('daImageSha') && !$('daImageSha').value.trim()) {
        $('daImageSha').value = String(res.sha256);
      }
      const sz = res.bytes ?? res.size;
      if (sz && $('daRegionSize') && !$('daRegionSize').value.trim()) {
        $('daRegionSize').value = `0x${Number(sz).toString(16).toUpperCase()}`;
      }
      renderRegions(res);
      setStatus('ok', `Screened ${path} (read-only; no table names are invented).`);
    } catch (err) {
      setOut(err && err.payload ? err.payload : { error: err ? err.message : 'Screen failed' });
      setStatus(err && err.payload && err.payload.code === 'demo_local_only' ? 'warn' : 'bad',
        err ? err.message : 'Screen failed.');
    }
  }

  async function runListDefs() {
    setStatus('', '');
    try {
      const res = await api('/api/tune/definitions', { method: 'GET' });
      setOut(res);
      const count = Array.isArray(res.definitions) ? res.definitions.length : 0;
      setStatus('ok', `Loaded ${count} installed XDF definition(s) (bundled + user + authored).`);
    } catch (err) {
      setOut(err && err.payload ? err.payload : { error: err ? err.message : 'Failed to list definitions' });
      setStatus('bad', err ? err.message : 'Failed to list definitions.');
    }
  }

  async function runBuild() {
    const title = ($('daTitle')?.value || '').trim();
    const family = ($('daFamily')?.value || '').trim();
    const provenance = ($('daProvenance')?.value || '').trim();
    const profile = ($('daProfile')?.value || '').trim();
    const imageSha = ($('daImageSha')?.value || '').trim();
    const regionRaw = ($('daRegionSize')?.value || '').trim();
    const rows = Array.from(document.querySelectorAll('#daTablesHost .da-table-row'));
    if (!rows.length) {
      setStatus('warn', 'Add at least one table row (with address, dimensions, and source citation).');
      return;
    }
    const tables = [];
    for (let i = 0; i < rows.length; i += 1) {
      const r = rows[i];
      const addr = parseIntAuto(r.querySelector('.da-f-addr')?.value, NaN);
      if (!Number.isInteger(addr) || addr < 0) {
        setStatus('bad', `Row ${i + 1}: address must be a non-negative integer (hex or decimal).`);
        return;
      }
      const entry = {
        title: (r.querySelector('.da-f-title')?.value || '').trim(),
        address: addr,
        rows: Number(r.querySelector('.da-f-rows')?.value || 1),
        cols: Number(r.querySelector('.da-f-cols')?.value || 1),
        element_bytes: Number(r.querySelector('.da-f-width')?.value || 2),
        little_endian: r.querySelector('.da-f-endian')?.value === 'le',
        signed: Boolean(r.querySelector('.da-f-signed')?.checked),
        column_major: Boolean(r.querySelector('.da-f-colmajor')?.checked),
        equation: (r.querySelector('.da-f-eq')?.value || 'X').trim() || 'X',
        units: (r.querySelector('.da-f-units')?.value || '').trim(),
        source: (r.querySelector('.da-f-source')?.value || '').trim(),
      };
      for (const ax of ['x', 'y']) {
        const rawAx = (r.querySelector(`.da-${ax}-addr`)?.value || '').trim();
        if (rawAx) {
          const axAddr = parseIntAuto(rawAx, NaN);
          if (!Number.isInteger(axAddr) || axAddr < 0) {
            setStatus('bad', `Row ${i + 1}: ${ax.toUpperCase()} axis address must be a non-negative integer.`);
            return;
          }
          entry[`${ax}_axis`] = {
            address: axAddr,
            element_bytes: Number(r.querySelector(`.da-${ax}-width`)?.value || 2),
            little_endian: r.querySelector(`.da-${ax}-endian`)?.value === 'le',
            signed: Boolean(r.querySelector(`.da-${ax}-signed`)?.checked),
            equation: (r.querySelector(`.da-${ax}-eq`)?.value || 'X').trim() || 'X',
            units: (r.querySelector(`.da-${ax}-units`)?.value || '').trim(),
          };
        }
      }
      tables.push(entry);
    }
    const definition = { title, family, provenance, tables };
    if (profile) definition.profile = profile;
    if (imageSha) definition.image_sha256 = imageSha;
    if (regionRaw) {
      const rs = parseIntAuto(regionRaw, NaN);
      if (!Number.isInteger(rs) || rs <= 0) {
        setStatus('bad', 'Region size must be a positive integer (hex or decimal).');
        return;
      }
      definition.region_size = rs;
    }

    setStatus('', '');
    setOut('Saving authored definition...');
    try {
      const res = await api('/api/tune/definitions/build', {
        method: 'POST',
        body: { definition },
      });
      setOut(res);
      setStatus('ok', `Saved unreviewed authored XDF: ${res.path || '(done)'}. Refreshed Maps & tables.`);
      $('mapsRefreshBtn')?.click();
    } catch (err) {
      setOut(err && err.payload ? err.payload : { error: err ? err.message : 'Build failed' });
      setStatus(err && err.payload && err.payload.code === 'demo_local_only' ? 'warn' : 'bad',
        err ? err.message : 'Build failed.');
    }
  }

  $('daScreenBtn')?.addEventListener('click', runScreen);
  $('daListDefsBtn')?.addEventListener('click', runListDefs);
  $('daAddTableBtn')?.addEventListener('click', () => addTableRow());
  $('daClearTablesBtn')?.addEventListener('click', () => {
    const host = $('daTablesHost');
    if (host) host.innerHTML = '';
  });
  $('daBuildBtn')?.addEventListener('click', runBuild);
})();
