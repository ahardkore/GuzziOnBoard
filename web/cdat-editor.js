/* Offline .cdat research editor. No network, transport or ECU commands. */
'use strict';
const CdatEditor = (() => {
  const MAX_BYTES = 8 * 1024 * 1024, key = new TextEncoder().encode('yA7e@3r{.K1p9');
  const conversions = ['X/10,XXXX.X', 'No Change', 'X*10', 'X*5', 'X/10', 'X/1000'];
  function xor(bytes) { return Uint8Array.from(bytes, (b, i) => b ^ key[i % key.length]); }
  function encode(text) { return xor(new TextEncoder().encode(text)); }
  function validate(doc) {
    const exact = (obj, fields) => obj && !Array.isArray(obj) && typeof obj === 'object' && Object.keys(obj).sort().join('|') === fields.sort().join('|');
    if (!exact(doc, ['deviceConfigVersion', 'maps']) || typeof doc.deviceConfigVersion !== 'string' || !doc.deviceConfigVersion || !Array.isArray(doc.maps) || !doc.maps.length) throw Error('Invalid calibration document.');
    const ids = new Set();
    for (const c of doc.maps) {
      if (!exact(c, ['componentId', 'componentType', 'midPoint', 'formulaeConversion', 'tableStart']) || !['table', 'indexTable', 'mixedData'].includes(c.componentType) || typeof c.componentId !== 'string' || !/^[0-9]{5}$/.test(c.componentId) || ids.has(c.componentId) || typeof c.midPoint !== 'string' || !/^[0-9]+(?:\.[0-9]+)?$/.test(c.midPoint) || !conversions.includes(c.formulaeConversion)) throw Error('Invalid or duplicate component.');
      ids.add(c.componentId);
      if (!Array.isArray(c.tableStart) || !c.tableStart.length || c.tableStart.some(v => typeof v !== 'string' || !/^[0-9]{1,12}$/.test(v)) || new Set(c.tableStart.map(v => v.length)).size !== 1) throw Error('Cells must be uniform-width ASCII decimal strings (1–12 digits).');
    }
    return doc;
  }
  function parse(text) {
    // JSON.parse validates syntax; a token walk additionally rejects duplicate keys.
    const doc = JSON.parse(text);
    const tokens = text.match(/"(?:[^"\\]|\\.)*"|[{}\[\]:,]|[^\s{}\[\]:,]+/g) || [];
    let i = 0;
    function walk() {
      const token = tokens[i++];
      if (token === '{') {
        const seen = new Set();
        if (tokens[i] !== '}') do {
          const name = JSON.parse(tokens[i++]);
          if (seen.has(name)) throw Error('Duplicate JSON field: ' + name);
          seen.add(name); i++; walk();
        } while (tokens[i] === ',' && ++i);
        i++;
      } else if (token === '[') {
        if (tokens[i] !== ']') do { walk(); } while (tokens[i] === ',' && ++i);
        i++;
      }
    }
    walk(); return validate(doc);
  }
  function decode(bytes) {
    if (bytes.length > MAX_BYTES) throw Error('File exceeds 8 MiB.');
    const text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(xor(bytes));
    return { text, document: parse(text) };
  }
  function changes(original, edited) {
    validate(original); validate(edited);
    const result = [];
    original.maps.forEach((c, n) => c.tableStart.forEach((value, i) => {
      if (value !== edited.maps[n].tableStart[i]) result.push({ component: c.componentId, cell: i, before: value, after: edited.maps[n].tableStart[i] });
    }));
    return result;
  }
  function edit(doc, id, index, value) {
    const next = JSON.parse(JSON.stringify(doc)), c = next.maps.find(c => c.componentId === id);
    if (!c || !Number.isInteger(index) || index < 0 || index >= c.tableStart.length || typeof value !== 'string' || value.length !== c.tableStart[index].length || !/^[0-9]{1,12}$/.test(value)) throw Error('Keep the original cell width and use ASCII digits only.');
    c.tableStart[index] = value; return validate(next);
  }
  return { MAX_BYTES, encode, decode, validate, edit, changes };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = CdatEditor;
if (typeof document !== 'undefined') (() => {
  const $ = id => document.getElementById(id), panel = $('cdatEditor');
  if (!panel) return;
  let original = null, edited = null, sourceText = '', filename = '', generation = 0, dirty = false, reviewed = false, currentComponent = '', currentColumns = '8';
  const status = $('cdatStatus'), select = $('cdatComponent'), grid = $('cdatCells'), review = $('cdatReview');
  function invalidate() { reviewed = false; $('cdatConfirm').checked = false; $('cdatExport').disabled = true; }
  function render() {
    grid.replaceChildren();
    if (!edited) return;
    const c = edited.maps.find(c => c.componentId === select.value);
    $('cdatMetadata').textContent = `${edited.deviceConfigVersion} · ${c.componentType} · ${c.tableStart.length} cells · midpoint ${c.midPoint} · conversion ${c.formulaeConversion} (uninterpreted)`;
    currentComponent = select.value; currentColumns = $('cdatColumns').value;
    const columns = Number(currentColumns) || 8;
    for (let start = 0; start < c.tableStart.length; start += columns) {
      const row = document.createElement('tr');
      c.tableStart.slice(start, start + columns).forEach((value, offset) => {
        const td = document.createElement('td'), input = document.createElement('input'), index = start + offset;
        input.value = value; input.size = Math.max(value.length, 5); input.maxLength = value.length;
        input.setAttribute('aria-label', `${c.componentId} cell ${index}`);
        input.title = `Raw cell ${index}; original ${original.maps.find(x => x.componentId === c.componentId).tableStart[index]}`;
        input.addEventListener('input', () => {
          invalidate();
          try { edited = CdatEditor.edit(edited, c.componentId, index, input.value); input.setCustomValidity(''); dirty = CdatEditor.changes(original, edited).length > 0; status.textContent = 'Edits staged. Review and validate before export.'; }
          catch (e) { input.setCustomValidity(e.message); status.textContent = e.message; }
        });
        td.append(input); row.append(td);
      }); grid.append(row);
    }
  }
  $('cdatFile').addEventListener('change', async () => {
    const token = ++generation; invalidate(); original = edited = null; dirty = false; grid.replaceChildren(); select.replaceChildren(); review.textContent = ''; $('cdatMetadata').textContent = '';
    try {
      const file = $('cdatFile').files[0];
      if (!file) { status.textContent = 'No file selected.'; return; }
      if (file.size > CdatEditor.MAX_BYTES) throw Error('File exceeds 8 MiB.');
      const bytes = new Uint8Array(await file.arrayBuffer());
      if (token !== generation) return;
      const decoded = CdatEditor.decode(bytes); original = decoded.document; edited = JSON.parse(JSON.stringify(original)); sourceText = decoded.text; filename = file.name;
      for (const c of edited.maps) { const option = document.createElement('option'); option.value = c.componentId; option.textContent = `${c.componentId} · ${c.componentType} · ${c.tableStart.length} cells`; select.append(option); }
      status.textContent = `Opened ${filename} · ${bytes.length} bytes. Format validated, not fitment or safety.`; render();
    } catch (e) { if (token === generation) status.textContent = e.message; }
  });
  function validInputs() { if (!edited) throw Error('Open a calibration first.'); if (grid.querySelector('input:invalid')) throw Error('Fix invalid cell edits first.'); CdatEditor.validate(edited); }
  select.addEventListener('change', () => { if (grid.querySelector('input:invalid')) { select.value = currentComponent; return; } invalidate(); render(); });
  $('cdatColumns').addEventListener('change', () => { if (grid.querySelector('input:invalid')) { $('cdatColumns').value = currentColumns; return; } invalidate(); render(); });
  // Do not let a re-render discard an invalid, unapplied cell silently.
  for (const control of [select, $('cdatColumns')]) control.addEventListener('pointerdown', event => { if (grid.querySelector('input:invalid')) { event.preventDefault(); status.textContent = 'Fix the invalid cell before changing the view.'; } });
  $('cdatValidate').addEventListener('click', () => {
    invalidate();
    try { validInputs(); const diff = CdatEditor.changes(original, edited); review.textContent = `${diff.length} changed cells\n` + diff.map(c => `${c.component} [${c.cell}]: ${c.before} → ${c.after}`).join('\n'); reviewed = true; status.textContent = 'Schema validated. Review raw changes and confirm research-only export.'; }
    catch (e) { status.textContent = e.message; }
  });
  $('cdatConfirm').addEventListener('change', () => {
    try { validInputs(); if (!reviewed) throw Error('Review and validate changes first.'); $('cdatExport').disabled = !$('cdatConfirm').checked; }
    catch (e) { invalidate(); status.textContent = e.message; }
  });
  $('cdatReset').addEventListener('click', () => { if (!original) return; edited = JSON.parse(JSON.stringify(original)); dirty = false; invalidate(); review.textContent = ''; render(); status.textContent = 'Restored imported values.'; });
  $('cdatExport').addEventListener('click', async () => {
    try {
      validInputs(); if (!reviewed || !$('cdatConfirm').checked) throw Error('Confirm research-only export.');
      const bytes = CdatEditor.encode(CdatEditor.changes(original, edited).length ? JSON.stringify(edited) : sourceText);
      CdatEditor.decode(bytes);
      const name = filename.replace(/\.cdat$/i, '').replace(/[^a-zA-Z0-9_-]/g, '_').slice(0, 100) + '-research-copy.cdat';
      if (window.gobDesktop?.available) {
        if (bytes.length > 1024 * 1024) throw Error('Desktop binary export limit is 1 MiB; use a browser for this file.');
        let binary = ''; for (const b of bytes) binary += String.fromCharCode(b);
        const saved = await window.gobDesktop.saveBinary(name, btoa(binary)); status.textContent = `Saved private research copy: ${saved.path}`;
      } else {
        const url = URL.createObjectURL(new Blob([bytes], { type: 'application/octet-stream' })), a = document.createElement('a');
        a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); status.textContent = 'Research copy download requested. Original file unchanged.';
      }
    } catch (e) { status.textContent = e.message; }
  });
  window.addEventListener('beforeunload', event => { if (dirty) { event.preventDefault(); event.returnValue = ''; } });
})();
