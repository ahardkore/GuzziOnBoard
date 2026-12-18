/* Unified Offline Tune Editors workbench (#offlineTuneEditorsPanel in #firmware).
 *
 * Surfaces all 43 offline backend workflows:
 *   - 29 OEM ECU container/flash editors (verify, inspect, preview, build,
 *     export-xdf, plus harley-delphi extract-raw)
 *   - 9 aftermarket / e-moto offline editors (verify, inspect, diff, preview,
 *     build, plus emublack-xml export-emubt)
 *   - 8 utilities & converters: yamaha-rl78 (read-only), romraider-xml
 *     (RomRaider / EcuFlash XML <-> XDF), asam-a2l (ASAM MCD-2 MC -> XDF),
 *     hex-image (Intel HEX / Motorola S-Record <-> .bin & diff), and
 *     denso-draft (Denso SuperH/M32R descriptor scan, compare, draft XDF)
 *
 * Never contacts an ECU, never invents map edits or vendor keys, and in the
 * hosted static demo lists the full catalog while explaining clearly that file
 * operations require the local workstation backend.
 */
(() => {
  'use strict';

  const panel = document.getElementById('offlineTuneEditorsPanel');
  if (!panel) return;

  const $ = (id) => document.getElementById(id);
  const escapeText = (v) => (typeof esc === 'function' ? esc(v)
    : String(v ?? '').replace(/[&<>"']/g, (c) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    )));

  const state = {
    catalog: null,
    editors: [],
    selectedId: null,
    allTargets: [],
    group: 'all',
    query: '',
    make: '',
    lastPreview: null,
    lastResult: null,
    busy: false,
  };

  function routePath(editor) {
    return String(editor.api || '').replace(/^POST\s+/i, '').trim();
  }

  function groupLabel(group) {
    if (group === 'oem') return 'OEM ECU';
    if (group === 'aftermarket') return 'Aftermarket / EV';
    if (group === 'utility') return 'Read-only / Converter';
    return 'All';
  }

  function filteredEditors() {
    const q = state.query.trim().toLowerCase();
    const mk = state.make.trim().toLowerCase();
    return state.editors.filter((ed) => {
      if (state.group !== 'all' && ed.group !== state.group) return false;
      if (mk) {
        const makes = (ed.makes || []).map((m) => String(m).toLowerCase());
        if (!makes.includes(mk)) return false;
      }
      if (!q) return true;
      const hay = [
        ed.id, ed.label, ed.format, ed.scope_summary, ed.caveat,
        ed.checksum_family, ed.checksum_status, ...(ed.makes || []),
        ...(ed.extensions || []), ed.api, ed.cli,
      ].filter(Boolean).join(' ').toLowerCase();
      return hay.includes(q);
    });
  }

  function populateMakeFilter() {
    const sel = $('oteMakeFilter');
    if (!sel) return;
    const makes = new Set();
    state.editors.forEach((ed) => (ed.makes || []).forEach((m) => makes.add(m)));
    const sorted = Array.from(makes).sort((a, b) => a.localeCompare(b));
    sel.innerHTML = '<option value="">All makes</option>'
      + sorted.map((m) => `<option value="${escapeText(m)}">${escapeText(m)}</option>`).join('');
  }

  function renderSummary() {
    const el = $('oteSummary');
    if (!el || !state.catalog) return;
    const c = state.catalog.counts || {};
    el.innerHTML = `<span class="badge">${escapeText(String(c.oem ?? 0))} OEM editors</span> `
      + `<span class="badge">${escapeText(String(c.oem_editable_map_ids ?? 0))} mapped OEM IDs</span> `
      + `<span class="badge">${escapeText(String(c.aftermarket ?? 0))} aftermarket / EV</span> `
      + `<span class="badge">${escapeText(String(c.utility ?? 0))} utilities / converters</span>`;
    const pillText = {
      all: `All (${c.total ?? state.editors.length})`,
      oem: `OEM ECU (${c.oem ?? 0})`,
      aftermarket: `Aftermarket / EV (${c.aftermarket ?? 0})`,
      utility: `Converters / Utilities (${c.utility ?? 0})`,
    };
    panel.querySelectorAll('[data-ote-group]').forEach((b) => {
      const g = b.getAttribute('data-ote-group');
      if (g && pillText[g]) b.textContent = pillText[g];
    });
  }

  function renderList() {
    const host = $('oteEditorList');
    const countEl = $('oteMatchCount');
    if (!host) return;
    const items = filteredEditors();
    if (countEl) {
      countEl.textContent = `${items.length} of ${state.editors.length} tools`;
    }
    if (!items.length) {
      host.innerHTML = '<p class="muted small">No offline editor matches the current filter.</p>';
      return;
    }
    host.innerHTML = items.map((ed) => {
      const active = ed.id === state.selectedId ? ' active' : '';
      const sub = ed.group === 'oem'
        ? `${(ed.makes || []).join(', ')} · ${ed.editable_map_ids ?? 0} IDs · ${ed.xdf_export ? 'XDF' : 'no XDF'}`
        : ed.group === 'aftermarket'
          ? (ed.extensions || []).join(' ') || 'Aftermarket'
          : (ed.kind === 'read-only-inspector'
            ? 'Read-only · XDF'
            : (ed.kind === 'format-converter' ? 'HEX / SREC ↔ BIN' : 'Converter → XDF'));
      return `<button type="button" class="ote-item${active}" data-ote-id="${escapeText(ed.id)}">`
        + `<span class="ote-item-title">${escapeText(ed.label || ed.id)}</span>`
        + `<span class="ote-item-meta">${escapeText(groupLabel(ed.group))} · ${escapeText(sub)}</span>`
        + '</button>';
    }).join('');
    host.querySelectorAll('[data-ote-id]').forEach((btn) => {
      btn.addEventListener('click', () => selectEditor(btn.getAttribute('data-ote-id')));
    });
  }

  function currentEditor() {
    return state.editors.find((e) => e.id === state.selectedId) || null;
  }

  function renderDetail() {
    const ed = currentEditor();
    const header = $('oteDetailHeader');
    const actionsEl = $('oteActions');
    const diffRow = $('oteDiffRow');
    const imgRow = $('oteImageRow');
    const aracerRow = $('oteAracerRow');
    const allMapsWrap = $('oteAllMapsWrap');
    const repairWrap = $('oteRepairWrap');
    const itemWrap = $('oteItemWrap');
    const itemLabel = $('oteItemLabel');
    const editSection = $('oteEditSection');
    const editsInput = $('oteEdits');
    const confirmInput = $('oteConfirm');
    const pathInput = $('otePath');
    if (!header || !actionsEl) return;

    if (!ed) {
      header.innerHTML = '<p class="muted small">Choose an offline editor from the list, or paste a local file path and click <b>Auto-detect file</b>.</p>';
      actionsEl.innerHTML = '';
      if (editSection) editSection.classList.add('hidden');
      return;
    }

    const badges = [
      `<span class="badge">${escapeText(groupLabel(ed.group))}</span>`,
      ed.editable ? '<span class="badge ok">Preview &amp; build</span>' : '<span class="badge warn">Read-only</span>',
      ed.xdf_export ? '<span class="badge">XDF export</span>' : '',
      ed.checksum_family ? `<span class="badge">Checksum: ${escapeText(ed.checksum_family)}</span>` : '',
      ed.checksum_status ? `<span class="badge">${escapeText(ed.checksum_status)}</span>` : '',
      '<span class="badge">No flashing</span>',
    ].filter(Boolean).join(' ');

    header.innerHTML = `<h3>${escapeText(ed.label || ed.id)}</h3>`
      + `<div class="ote-badges">${badges}</div>`
      + `<p class="small"><b>Format:</b> ${escapeText(ed.format || '')}</p>`
      + (ed.scope_summary ? `<p class="small"><b>Scope:</b> ${escapeText(ed.scope_summary)}</p>` : '')
      + `<p class="muted small">${escapeText(ed.caveat || '')}</p>`
      + `<p class="muted small"><code>${escapeText(ed.api || '')}</code> &middot; `
      + `<code>${escapeText(ed.cli || '')}</code>`
      + (ed.doc ? ` &middot; <code>${escapeText(ed.doc)}</code>` : '')
      + '</p>';

    if (pathInput) {
      const exts = (ed.extensions || []).join(', ');
      pathInput.placeholder = exts
        ? `/path/to/local/file (${exts})`
        : '/path/to/local/file';
    }

    const acts = ed.actions || [];
    if (diffRow) diffRow.classList.toggle('hidden', !acts.some((a) => ['diff', 'compare', 'sites', 'create', 'preview-apply', 'apply'].includes(a)));
    if (imgRow) imgRow.classList.toggle('hidden', !(ed.supports_image_path || acts.some((a) => ['identify', 'audit', 'relocate', 'export-values'].includes(a))));
    if (aracerRow) aracerRow.classList.toggle('hidden', !ed.has_aracer_keys);
    const hexRow = $('oteHexRow');
    if (hexRow) hexRow.classList.toggle('hidden', !ed.supports_hex_opts);
    const a2lRow = $('oteA2lRow');
    if (a2lRow) a2lRow.classList.toggle('hidden', !ed.supports_a2l_opts);
    const densoRow = $('oteDensoRow');
    if (densoRow) densoRow.classList.toggle('hidden', !ed.supports_denso_opts);
    const wolsRow = $('oteWinolsRow');
    if (wolsRow) wolsRow.classList.toggle('hidden', !ed.supports_winols_opts);
    const xtRow = $('oteXdfToolsRow');
    if (xtRow) xtRow.classList.toggle('hidden', !ed.supports_xdf_tools_opts);
    const bpRow = $('oteBinPatchRow');
    if (bpRow) bpRow.classList.toggle('hidden', !ed.supports_bin_patch_opts);
    if (allMapsWrap) allMapsWrap.classList.toggle('hidden', !ed.supports_all_maps);
    if (repairWrap) repairWrap.classList.toggle('hidden', !ed.supports_checksum_repair);
    const installWrap = $('oteInstallXdfWrap');
    if (installWrap) installWrap.classList.toggle('hidden', !ed.supports_install_xdf);
    if (itemWrap) {
      itemWrap.classList.toggle('hidden', !ed.item_param);
      if (itemLabel && ed.item_param) {
        const names = {
          map: 'Map / scalar',
          table: 'Table',
          symbol: 'Symbol',
          constant: 'Constant',
          object_id: 'Object ID',
          name: 'Setting / table',
          xmlid: 'ROM xmlid',
        };
        itemLabel.textContent = names[ed.item_param] || ed.item_param;
      }
    }
    if (editSection) {
      const canEdit = acts.includes('preview') || acts.includes('build');
      editSection.classList.toggle('hidden', !canEdit);
      if (editsInput && !editsInput.value.trim() && ed.edit_hint) {
        editsInput.placeholder = ed.edit_hint;
      }
      if (confirmInput) {
        confirmInput.placeholder = ed.confirm_build || 'Type exact confirmation phrase to write a file';
      }
      const hintEl = $('oteConfirmHint');
      if (hintEl) {
        hintEl.textContent = ed.confirm_build
          ? `Build confirmation phrase (only after reviewing preview): ${ed.confirm_build}`
          : 'No write confirmation phrase declared.';
      }
    }

    const labels = {
      verify: 'Verify',
      inspect: 'Inspect',
      identify: 'Identify ROM',
      scan: 'Scan descriptors',
      'scan-inline': 'Scan inline (RH850)',
      compare: 'Compare dumps',
      sites: 'Changed sites',
      diff: 'Diff',
      'to-bin': 'Convert → .bin',
      'from-bin': 'Convert → HEX/SREC',
      slice: 'Slice → .bin',
      merge: 'Merge two files',
      'to-xdf': 'CSV → XDF',
      'from-xdf': 'XDF → CSV',
      audit: 'Audit XDF',
      'decrypt-inspect': 'Check encryption',
      decrypt: 'Decrypt XDF',
      relocate: 'Relocate tables',
      'verify-sum10': 'Verify SUM1.0',
      'diff-images': 'Diff two ROMs',
      'verify-checksums': 'Verify XDF checksums',
      'repair-checksums': 'Repair XDF checksums',
      'export-values': 'Export values CSV',
      create: 'Create patch',
      'preview-apply': 'Preview apply',
      apply: 'Apply patch',
      preview: 'Preview edits',
      build: 'Build new file',
      'export-xdf': 'Export XDF',
      'extract-raw': 'Extract raw .bin',
      'export-emubt': 'Export .emubt',
    };
    actionsEl.innerHTML = acts.map((act) => {
      const cls = act === 'build' || act === 'extract-raw' || act === 'apply' || act === 'repair-checksums'
        ? 'btn danger'
        : (act === 'verify' || act === 'inspect' || act === 'scan' || act === 'audit' ? 'btn primary' : 'btn');
      const lbl = act === 'from-xdf'
        ? (ed.id === 'romraider-xml' ? 'XDF → RomRaider XML'
          : ed.id === 'asam-a2l' ? 'XDF → A2L'
          : (labels[act] || act))
        : (act === 'merge' && ed.id === 'xdf-tools' ? 'Merge XDFs' : (labels[act] || act));
      return `<button type="button" class="${cls}" data-ote-action="${escapeText(act)}">`
        + `${escapeText(lbl)}</button>`;
    }).join('');
    actionsEl.querySelectorAll('[data-ote-action]').forEach((btn) => {
      btn.addEventListener('click', () => runAction(btn.getAttribute('data-ote-action')));
    });

    const previewBox = $('otePreviewHashes');
    if (previewBox) previewBox.innerHTML = '';
  }

  function populateTargetChoices(result, editor) {
    const sel = $('oteItemSelect');
    if (!sel || !editor || !editor.item_param || !result || typeof result !== 'object') return;
    const names = [];
    const pushList = (arr, key) => {
      if (!Array.isArray(arr)) return;
      arr.forEach((row) => {
        if (typeof row === 'string') names.push(row);
        else if (row && typeof row === 'object' && row[key]) names.push(String(row[key]));
        else if (row && typeof row === 'object' && row.name) names.push(String(row.name));
        else if (row && typeof row === 'object' && row.id) names.push(String(row.id));
      });
    };
    pushList(result.maps, 'name');
    pushList(result.scalars, 'name');
    pushList(result.tables, 'name');
    pushList(result.symbols, 'name');
    pushList(result.constants, 'name');
    pushList(result.objects, 'object_id');
    pushList(result.settings, 'name');
    pushList(result.roms, 'xmlid');
    const unique = Array.from(new Set(names));
    if (!unique.length) return;
    state.allTargets = unique;
    renderTargetChoices(($('oteItemInput')?.value || '').trim(), sel.value);
  }

  function renderTargetChoices(filterText, keepValue) {
    const sel = $('oteItemSelect');
    if (!sel) return;
    const all = state.allTargets || [];
    const q = String(filterText || '').toLowerCase();
    const list = q ? all.filter((n) => n.toLowerCase().includes(q)) : all;
    const shown = list.slice(0, 600);
    const suffix = list.length > 600 ? ` (showing 600 of ${list.length}; type to filter)` : (q ? ` (${list.length} match)` : '');
    sel.innerHTML = `<option value="">(all / summary)${escapeText(suffix)}</option>`
      + shown.map((n) => `<option value="${escapeText(n)}">${escapeText(n)}</option>`).join('');
    if (keepValue && shown.includes(keepValue)) sel.value = keepValue;
  }

  function readStagedEdits() {
    const raw = ($('oteEdits')?.value || '').trim();
    if (!raw) return [];
    try {
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : null;
    } catch (_) {
      return null;
    }
  }

  function updateStagedBadge() {
    const badge = $('oteStagedCount');
    if (!badge) return;
    const arr = readStagedEdits();
    if (arr === null) {
      badge.textContent = 'invalid JSON';
      return;
    }
    badge.textContent = `${arr.length} staged`;
  }

  function writeStagedEdits(arr) {
    const el = $('oteEdits');
    if (!el) return;
    el.value = arr.length ? JSON.stringify(arr, null, 2) : '';
    state.lastPreview = null;
    const box = $('otePreviewHashes');
    if (box) box.innerHTML = '';
    updateStagedBadge();
  }

  function parseNumericInput(str, integerOnly) {
    const s = String(str ?? '').trim();
    if (!s) return NaN;
    if (/^0x[0-9a-f]+$/i.test(s)) return parseInt(s, 16);
    const n = Number(s);
    if (!Number.isFinite(n)) return NaN;
    return integerOnly ? (Number.isInteger(n) ? n : NaN) : n;
  }

  function upsertCellEdit(editor, tblName, row, col, numVal, xLbl, yLbl) {
    const mode = editor?.edit_schema?.cell;
    if (!mode) return false;
    const arr = readStagedEdits();
    if (arr === null) {
      setStatus('bad', 'Fix or clear invalid JSON in Staged edits before clicking a cell.');
      return false;
    }
    const next = arr.slice();
    if (mode === 'nested_cells_table') {
      const idx = next.findIndex((e) => e && e.kind === 'table' && e.name === tblName && Array.isArray(e.cells));
      const entry = idx >= 0 ? { ...next[idx], cells: next[idx].cells.slice() } : { kind: 'table', name: tblName, cells: [] };
      const ci = entry.cells.findIndex((c) => c && c.row === row && c.col === col);
      const cellObj = { row, col, value: numVal };
      if (ci >= 0) entry.cells[ci] = cellObj;
      else entry.cells.push(cellObj);
      if (idx >= 0) next[idx] = entry;
      else next.push(entry);
    } else if (mode === 'bazzaz_rpm_tps') {
      const rpm = Number(yLbl);
      const tps = Number(xLbl);
      if (!Number.isFinite(rpm) || !Number.isFinite(tps)) return false;
      const idx = next.findIndex((e) => e && e.rpm === rpm && e.tps === tps);
      const obj = { rpm, tps, value: numVal };
      if (idx >= 0) next[idx] = obj;
      else next.push(obj);
    } else {
      let obj;
      let matchFn;
      if (mode === 'tuneecu_table') {
        obj = { kind: 'table', name: tblName, row, col, raw: numVal };
        matchFn = (e) => e && e.kind === 'table' && e.name === tblName && e.row === row && e.col === col;
      } else if (mode === 'kind_cell_table_raw') {
        obj = { kind: 'cell', table: tblName, row, col, raw: numVal };
        matchFn = (e) => e && e.kind === 'cell' && e.table === tblName && e.row === row && e.col === col;
      } else if (mode === 'name_row_col_value') {
        obj = { name: tblName, row, col, value: numVal };
        matchFn = (e) => e && e.name === tblName && e.row === row && e.col === col;
      } else {
        obj = { kind: 'cell', map: tblName, row, col, raw: numVal };
        matchFn = (e) => e && e.kind === 'cell' && e.map === tblName && e.row === row && e.col === col;
      }
      const idx = next.findIndex(matchFn);
      if (idx >= 0) next[idx] = obj;
      else next.push(obj);
    }
    writeStagedEdits(next);
    return true;
  }

  function upsertScalarEdit(editor, key, numVal) {
    const mode = editor?.edit_schema?.scalar;
    if (!mode) return false;
    const arr = readStagedEdits();
    if (arr === null) {
      setStatus('bad', 'Fix or clear invalid JSON in Staged edits before editing a scalar.');
      return false;
    }
    const next = arr.slice();
    let obj;
    let matchFn;
    if (mode === 'kind_scalar_raw') {
      obj = { kind: 'scalar', name: key, raw: numVal };
      matchFn = (e) => e && e.kind === 'scalar' && e.name === key;
    } else if (mode === 'kind_variable_value') {
      obj = { kind: 'variable', name: key, value: numVal };
      matchFn = (e) => e && e.kind === 'variable' && e.name === key;
    } else if (mode === 'kind_setting_value') {
      obj = { kind: 'setting', name: key, value: numVal };
      matchFn = (e) => e && e.kind === 'setting' && e.name === key;
    } else if (mode === 'field_value') {
      obj = { field: key, value: numVal };
      matchFn = (e) => e && e.field === key;
    } else if (mode === 'id_value') {
      obj = { id: key, value: numVal };
      matchFn = (e) => e && e.id === key;
    } else {
      obj = { name: key, value: numVal };
      matchFn = (e) => e && e.name === key && e.row === undefined && e.col === undefined;
    }
    const idx = next.findIndex(matchFn);
    if (idx >= 0) next[idx] = obj;
    else next.push(obj);
    writeStagedEdits(next);
    return true;
  }

  function renderGridPreview(result) {
    const gridHost = $('oteGridOut');
    if (!gridHost) return;
    const ed = currentEditor();
    let html = '';

    const tbl = result && (result.selected_map || result.map || result.table || result.selected);
    const canEditCell = Boolean(ed?.editable && ed?.edit_schema?.cell);
    const isIntRaw = Boolean(ed?.edit_schema?.cell && ed.edit_schema.cell.includes('raw'));
    let gridExportMeta = null;
    if (tbl && typeof tbl === 'object' && Array.isArray(tbl.values) && tbl.values.length) {
      const vals = tbl.values;
      const is2d = Array.isArray(vals[0]);
      const rows = is2d ? vals : [vals];
      const maxR = Math.min(rows.length, 48);
      const maxC = Math.min(Array.isArray(rows[0]) ? rows[0].length : 0, 32);
      const xAxis = tbl.x_axis_i16 || tbl.x_axis || tbl.x || null;
      const yAxis = tbl.y_axis_i16 || tbl.y_axis || tbl.y || null;
      const tblName = String(tbl.name || ($('oteItemInput')?.value || '').trim() || ($('oteItemSelect')?.value || '').trim() || 'table');
      gridExportMeta = { rows, xAxis, yAxis, tblName };
      html += `<h4>${escapeText(tblName)} `
        + `<span class="muted small">(${rows.length}&times;${Array.isArray(rows[0]) ? rows[0].length : 0}`
        + `${tbl.z_type ? ' · ' + escapeText(tbl.z_type) : ''}`
        + `${canEditCell ? ' · click any cell to stage edit' : ''})</span> `
        + `<button type="button" class="btn small" id="oteGridExportCsv">Export CSV</button>`
        + (canEditCell
          ? ' <button type="button" class="btn small" id="oteGridImportCsv">Import CSV…</button>'
            + '<input type="file" id="oteGridImportCsvFile" accept="text/csv,.csv,.tsv,text/tab-separated-values" hidden>'
          : '')
        + `</h4>`
        + '<div class="ote-table-wrap"><table class="data-table compact"><thead><tr><th></th>';
      for (let c = 0; c < maxC; c += 1) {
        const lbl = Array.isArray(xAxis) && xAxis[c] !== undefined ? xAxis[c] : c;
        html += `<th>${escapeText(String(lbl))}</th>`;
      }
      html += '</tr></thead><tbody>';
      for (let r = 0; r < maxR; r += 1) {
        const rlbl = Array.isArray(yAxis) && yAxis[r] !== undefined ? yAxis[r] : r;
        html += `<tr><th>${escapeText(String(rlbl))}</th>`;
        for (let c = 0; c < maxC; c += 1) {
          const cell = rows[r][c];
          const xlbl = Array.isArray(xAxis) && xAxis[c] !== undefined ? xAxis[c] : c;
          const cls = canEditCell ? ' class="ote-cell-editable" tabindex="0"' : '';
          const attrs = canEditCell
            ? ` data-tbl="${escapeText(tblName)}" data-r="${r}" data-c="${c}" data-xl="${escapeText(String(xlbl))}" data-yl="${escapeText(String(rlbl))}" data-val="${escapeText(cell === undefined ? '' : String(cell))}"`
            : '';
          html += `<td${cls}${attrs}>${escapeText(cell === undefined ? '' : String(cell))}</td>`;
        }
        html += '</tr>';
      }
      html += '</tbody></table></div>';
      if (rows.length > maxR || (Array.isArray(rows[0]) && rows[0].length > maxC)) {
        html += '<p class="muted small">Grid truncated in preview; inspect the JSON response below for every cell.</p>';
      }
    }

    const canEditScalar = Boolean(ed?.editable && ed?.edit_schema?.scalar);
    const scalarList = result && (result.scalars || result.fields || result.settings || result.variables);
    if (canEditScalar && Array.isArray(scalarList) && scalarList.length && typeof scalarList[0] === 'object') {
      const shown = scalarList.slice(0, 80);
      html += `<h4>Scalars / fields <span class="muted small">(${shown.length}${scalarList.length > 80 ? ' of ' + scalarList.length : ''} · click value to stage edit)</span></h4>`
        + '<div class="ote-table-wrap"><table class="data-table compact"><thead><tr><th>Name</th><th>Value</th><th>Units / info</th></tr></thead><tbody>';
      shown.forEach((row) => {
        const key = String(row.name || row.field || row.id || row.object_id || '');
        if (!key) return;
        const val = row.raw !== undefined && ed.edit_schema.scalar.includes('raw')
          ? row.raw
          : (row.value !== undefined ? row.value : (row.raw !== undefined ? row.raw : ''));
        const info = [row.units, row.unit, row.description, row.label].filter(Boolean).join(' · ');
        html += `<tr><td><code>${escapeText(key)}</code></td>`
          + `<td class="ote-cell-editable ote-scalar-editable" tabindex="0" data-skey="${escapeText(key)}" data-val="${escapeText(String(val))}">${escapeText(String(val))}</td>`
          + `<td class="muted small">${escapeText(info)}</td></tr>`;
      });
      html += '</tbody></table></div>';
    }

    gridHost.innerHTML = html;

    if (gridExportMeta) {
      const expBtn = $('oteGridExportCsv');
      if (expBtn) {
        expBtn.onclick = () => {
          const escCell = typeof window.csvEscapeCell === 'function'
            ? window.csvEscapeCell
            : (v) => {
              let s = String(v ?? '');
              if (/^[\t\r=]@?/.test(s) || (/^[=+\-@]/.test(s) && !/^[+-]?\d+(?:\.\d+)?$/.test(s))) s = "'" + s;
              return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
            };
          const { rows: fullRows, xAxis: xa, yAxis: ya, tblName: tn } = gridExportMeta;
          const nCols = Array.isArray(fullRows[0]) ? fullRows[0].length : 0;
          const hdr = ['Y \\ X'];
          for (let c = 0; c < nCols; c += 1) hdr.push(Array.isArray(xa) && xa[c] !== undefined ? xa[c] : c);
          const out = [hdr.map(escCell).join(',')];
          for (let r = 0; r < fullRows.length; r += 1) {
            const line = [Array.isArray(ya) && ya[r] !== undefined ? ya[r] : r];
            for (let c = 0; c < nCols; c += 1) line.push(fullRows[r][c] ?? '');
            out.push(line.map(escCell).join(','));
          }
          const slug = String(tn || 'table').replace(/[^A-Za-z0-9._-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 64) || 'table';
          const payload = out.join('\r\n') + '\r\n';
          if (typeof download === 'function') {
            download(`${ed ? ed.id + '-' : ''}${slug}.csv`, payload, 'text/csv');
          } else {
            const a = document.createElement('a');
            a.href = URL.createObjectURL(new Blob([payload], { type: 'text/csv' }));
            a.download = `${ed ? ed.id + '-' : ''}${slug}.csv`;
            a.click();
            setTimeout(() => URL.revokeObjectURL(a.href), 2000);
          }
          setStatus('ok', `Exported ${tn} (${fullRows.length}×${nCols}) as CSV.`);
        };
      }
      const impBtn = $('oteGridImportCsv');
      const impFile = $('oteGridImportCsvFile');
      if (impBtn && impFile && canEditCell) {
        impBtn.onclick = () => { impFile.value = ''; impFile.click(); };
        impFile.onchange = async (ev) => {
          const file = ev.target.files?.[0];
          if (!file || typeof window.parseImportedTableCsv !== 'function') return;
          const { rows: fullRows, xAxis: xa, yAxis: ya, tblName: tn } = gridExportMeta;
          const nRows = fullRows.length;
          const nCols = Array.isArray(fullRows[0]) ? fullRows[0].length : 0;
          let matrix;
          try {
            matrix = window.parseImportedTableCsv(await file.text(), nRows, nCols);
          } catch (err) {
            setStatus('bad', `CSV import failed: ${err.message}`);
            return;
          }
          const diffs = [];
          for (let r = 0; r < nRows; r += 1) {
            for (let c = 0; c < nCols; c += 1) {
              const nv = matrix[r][c];
              if (isIntRaw && !Number.isInteger(nv)) {
                setStatus('bad', `Row ${r + 1}, col ${c + 1}: ${nv} must be an integer for raw cell edits.`);
                return;
              }
              if (nv !== Number(fullRows[r][c])) diffs.push([r, c, nv]);
            }
          }
          if (!diffs.length) {
            setStatus('ok', 'Imported CSV matches the inspected grid; no edits staged.');
            return;
          }
          const ok = typeof confirmDialog === 'function'
            ? await confirmDialog('Stage CSV edits', `<p>Stage ${diffs.length} changed cell(s) into <b>${escapeText(tn)}</b>? Nothing is written until you preview and build.</p>`, 'Stage edits', { tone: 'danger' })
            : window.confirm(`Stage ${diffs.length} changed cell(s) into ${tn}?`);
          if (!ok) return;
          let staged = 0;
          for (const [r, c, nv] of diffs) {
            const xlbl = Array.isArray(xa) && xa[c] !== undefined ? String(xa[c]) : String(c);
            const ylbl = Array.isArray(ya) && ya[r] !== undefined ? String(ya[r]) : String(r);
            if (upsertCellEdit(ed, tn, r, c, nv, xlbl, ylbl)) staged += 1;
          }
          setStatus('ok', `Staged ${staged} changed cell(s) from CSV into ${tn}. Run Preview edits next.`);
        };
      }
    }

    const openInline = (td, isScalar) => {
      if (td.querySelector('input')) return;
      const prev = td.dataset.val ?? td.textContent ?? '';
      const inp = document.createElement('input');
      inp.type = 'text';
      inp.className = 'ote-cell-input';
      inp.value = prev;
      td.textContent = '';
      td.appendChild(inp);
      inp.focus();
      inp.select();
      let done = false;
      const commit = (cancel) => {
        if (done) return;
        done = true;
        if (cancel || inp.value.trim() === prev.trim()) {
          td.textContent = prev;
          return;
        }
        const intOnly = isScalar
          ? Boolean(ed?.edit_schema?.scalar?.includes('raw'))
          : isIntRaw;
        const num = parseNumericInput(inp.value, intOnly);
        if (!Number.isFinite(num)) {
          td.textContent = prev;
          setStatus('warn', intOnly ? 'Enter a whole integer (or 0x... hex).' : 'Enter a valid number.');
          return;
        }
        const ok = isScalar
          ? upsertScalarEdit(ed, td.dataset.skey, num)
          : upsertCellEdit(ed, td.dataset.tbl, Number(td.dataset.r), Number(td.dataset.c), num, td.dataset.xl, td.dataset.yl);
        if (ok) {
          td.dataset.val = String(num);
          td.textContent = String(num);
          td.classList.add('ote-cell-staged');
          setStatus('', '');
        } else {
          td.textContent = prev;
        }
      };
      inp.addEventListener('blur', () => commit(false));
      inp.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter') { ev.preventDefault(); commit(false); }
        else if (ev.key === 'Escape') { ev.preventDefault(); commit(true); }
      });
    };

    gridHost.querySelectorAll('td.ote-cell-editable').forEach((td) => {
      const isScalar = td.classList.contains('ote-scalar-editable');
      td.addEventListener('click', () => openInline(td, isScalar));
      td.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          openInline(td, isScalar);
        }
      });
    });
  }

  function setStatus(kind, message) {
    const el = $('oteStatus');
    if (!el) return;
    if (!message) {
      el.innerHTML = '';
      return;
    }
    const cls = kind === 'ok' ? 'gate-card ok' : (kind === 'warn' ? 'gate-card warn' : 'gate-card bad');
    el.innerHTML = `<div class="${cls}"><p class="small">${escapeText(message)}</p></div>`;
  }

  function setOutput(obj) {
    const pre = $('oteOut');
    if (!pre) return;
    try {
      const text = typeof obj === 'string' ? obj : JSON.stringify(obj, null, 2);
      pre.textContent = text.length > 250000
        ? text.slice(0, 250000) + '\n... (output truncated in browser viewer)'
        : text;
    } catch (_) {
      pre.textContent = String(obj);
    }
  }

  function selectEditor(id) {
    if (!state.editors.some((e) => e.id === id)) return;
    if (state.selectedId && state.selectedId !== id) writeStagedEdits([]);
    state.selectedId = id;
    state.lastPreview = null;
    const sel = $('oteItemSelect');
    state.allTargets = [];
    if (sel) sel.innerHTML = '<option value="">(all / summary)</option>';
    const txt = $('oteItemInput');
    if (txt) txt.value = '';
    const grid = $('oteGridOut');
    if (grid) grid.innerHTML = '';
    setStatus('', '');
    renderList();
    renderDetail();
  }

  async function runDetect() {
    const path = ($('otePath')?.value || '').trim();
    const outBox = $('oteDetectMatches');
    if (!path) {
      setStatus('warn', 'Enter an absolute local file path first.');
      return;
    }
    setStatus('', '');
    if (outBox) outBox.innerHTML = '<p class="muted small">Checking local file headers&hellip;</p>';
    try {
      const res = await api('/api/tools/offline-editors', {
        method: 'POST',
        body: { action: 'detect', path },
      });
      setOutput(res);
      const matches = Array.isArray(res.matches) ? res.matches : [];
      if (!matches.length) {
        if (outBox) {
          outBox.innerHTML = `<p class="muted small">No registered offline editor verified this file (${escapeText(String(res.bytes))} bytes, sha256 ${escapeText(String(res.sha256 || '').slice(0, 12))}).</p>`;
        }
        return;
      }
      if (outBox) {
        outBox.innerHTML = '<div class="ote-match-row"><span class="small"><b>Detected:</b></span> '
          + matches.map((m) => `<button type="button" class="btn small" data-pick-editor="${escapeText(m.id)}">`
            + `${escapeText(m.id)} (${escapeText(m.confidence)})</button>`).join(' ')
          + '</div>';
        outBox.querySelectorAll('[data-pick-editor]').forEach((b) => {
          b.addEventListener('click', () => selectEditor(b.getAttribute('data-pick-editor')));
        });
      }
      const verified = matches.filter((m) => m.confidence === 'verified');
      if (verified.length === 1) selectEditor(verified[0].id);
    } catch (err) {
      if (outBox) outBox.innerHTML = '';
      if (err && err.payload && err.payload.code === 'demo_local_only') {
        setStatus('warn', err.message);
      } else {
        setStatus('bad', err ? err.message : 'Detection failed.');
      }
    }
  }

  function appendAracerKeys(body, editor) {
    if (!editor.has_aracer_keys) return;
    const k1 = ($('oteAracerKey1')?.value || '').trim();
    const k2 = ($('oteAracerKey2')?.value || '').trim();
    const ctrl = ($('oteAracerControl')?.value || '').trim();
    if (k1) body.key1 = k1;
    if (k2) body.key2 = k2;
    if (ctrl) body.control = ctrl;
  }

  async function runAction(action) {
    const ed = currentEditor();
    if (!ed || state.busy) return;
    const path = ($('otePath')?.value || '').trim();
    if (!path) {
      setStatus('warn', 'Enter an absolute local file path first.');
      return;
    }

    const body = { action, path };
    appendAracerKeys(body, ed);

    if (action === 'inspect' && ed.item_param) {
      const picked = ($('oteItemInput')?.value || '').trim() || ($('oteItemSelect')?.value || '').trim();
      if (picked) body[ed.item_param] = picked;
    } else if (action === 'inspect' && ed.id === 'asam-a2l') {
      const grp = ($('oteA2lGroup')?.value || '').trim();
      const q = ($('oteA2lSearch')?.value || '').trim();
      if (grp) body.group = grp;
      if (q) body.search = q;
    } else if (action === 'inspect' && ed.id === 'winols-csv') {
      const folder = ($('oteWolsFolder')?.value || '').trim();
      const q = ($('oteWolsSearch')?.value || '').trim();
      if (folder) body.folder = folder;
      if (q) body.search = q;
    } else if (action === 'to-xdf' && ed.id === 'winols-csv') {
      const bo = ($('oteWolsBase')?.value || '').trim();
      const folder = ($('oteWolsFolder')?.value || '').trim();
      const q = ($('oteWolsSearch')?.value || '').trim();
      const title = ($('oteTitle')?.value || '').trim();
      const mx = parseInt(($('oteWolsMax')?.value || '2000').trim(), 10);
      if (bo) body.base_offset = bo;
      if (folder) body.folder = folder;
      if (q) body.search = q;
      if (title) body.title = title;
      if (Number.isInteger(mx) && mx > 0) body.max_items = mx;
      if ($('oteInstallXdf')?.checked) body.install_to_user_xdfs = true;
    } else if (action === 'audit' && ed.id === 'xdf-tools') {
      const img = ($('oteImagePath')?.value || '').trim();
      const bo = ($('oteXtBase')?.value || '').trim();
      if (img) body.image_path = img;
      if (bo) body.address_base = bo;
    } else if (action === 'merge' && ed.id === 'xdf-tools') {
      const other = ($('oteOtherPath')?.value || '').trim();
      if (!other) {
        setStatus('warn', 'Enter the second (overlay) local .xdf path to merge into the base XDF.');
        return;
      }
      body.other_path = other;
      body.on_conflict = $('oteXtConflict')?.value || 'skip';
      const ttl = ($('oteTitle')?.value || '').trim();
      if (ttl) body.title = ttl;
      if ($('oteInstallXdf')?.checked) body.install_to_user_xdfs = true;
    } else if (action === 'diff-images' && ed.id === 'xdf-tools') {
      const srcImg = ($('oteImagePath')?.value || '').trim();
      const dstImg = ($('oteXtTargetImg')?.value || '').trim();
      if (!srcImg || !dstImg) {
        setStatus('warn', 'Enter both ROM binary path (source) and Target ROM (relocate/diff).');
        return;
      }
      body.source_image_path = srcImg;
      body.target_image_path = dstImg;
      const bo = ($('oteXtBase')?.value || '').trim();
      if (bo) body.address_base = bo;
    } else if (action === 'verify-checksums' && ed.id === 'xdf-tools') {
      const img = ($('oteImagePath')?.value || '').trim();
      if (!img) {
        setStatus('warn', 'Enter the paired ROM binary path (.bin) to verify declared XDF checksums.');
        return;
      }
      body.image_path = img;
      body.little_endian = Boolean($('oteXtSumLe')?.checked);
      const bo = ($('oteXtBase')?.value || '').trim();
      if (bo) body.address_base = bo;
    } else if (action === 'repair-checksums' && ed.id === 'xdf-tools') {
      const img = ($('oteImagePath')?.value || '').trim();
      if (!img) {
        setStatus('warn', 'Enter the paired ROM binary path (.bin) to repair declared XDF checksums.');
        return;
      }
      body.image_path = img;
      body.little_endian = Boolean($('oteXtSumLe')?.checked);
      const bo = ($('oteXtBase')?.value || '').trim();
      if (bo) body.address_base = bo;
      const dry = Boolean($('oteXtDryRun')?.checked);
      body.dry_run = dry;
      if (!dry) {
        if (!state.lastPreview || state.lastPreview.editorId !== ed.id || !state.lastPreview.source_sha256) {
          setStatus('warn', 'Run Repair XDF checksums with Dry run checked first (or Verify XDF checksums) to pin image SHA-256.');
          return;
        }
        const confirm = ($('oteXtConfirm')?.value || '').trim();
        if (confirm !== 'REPAIR RESEARCH XDF CHECKSUM') {
          setStatus('warn', 'Type REPAIR RESEARCH XDF CHECKSUM in the Confirm field before writing.');
          return;
        }
        body.expected_image_sha256 = state.lastPreview.source_sha256;
        body.confirm = confirm;
      }
    } else if (action === 'export-values' && ed.id === 'xdf-tools') {
      const img = ($('oteImagePath')?.value || '').trim();
      if (!img) {
        setStatus('warn', 'Enter the paired ROM binary path (.bin) to export rendered table values.');
        return;
      }
      body.image_path = img;
      const bo = ($('oteXtBase')?.value || '').trim();
      if (bo) body.address_base = bo;
      const tbl = ($('oteTitle')?.value || '').trim();
      if (tbl) body.table = tbl;
    } else if (action === 'from-xdf' && ed.id === 'romraider-xml') {
      const picked = ($('oteItemInput')?.value || '').trim();
      const title = ($('oteTitle')?.value || '').trim();
      if (picked) body.xmlid = picked;
      else if (title) body.xmlid = title;
    } else if (action === 'from-xdf' && ed.id === 'asam-a2l') {
      const title = ($('oteTitle')?.value || '').trim();
      const base = ($('oteA2lBase')?.value || '').trim();
      if (title) body.project = title;
      if (base) body.base_offset = base;
    } else if (action === 'decrypt' && ed.id === 'xdf-tools') {
      const pw = $('oteXtPass')?.value || '';
      if (pw) body.password = pw;
      if ($('oteInstallXdf')?.checked) body.install_to_user_xdfs = true;
    } else if (action === 'relocate' && ed.id === 'xdf-tools') {
      const srcImg = ($('oteImagePath')?.value || '').trim();
      const dstImg = ($('oteXtTargetImg')?.value || '').trim();
      if (!srcImg || !dstImg) {
        setStatus('warn', 'Enter both ROM binary path (source) and Target ROM (relocate).');
        return;
      }
      body.source_image_path = srcImg;
      body.target_image_path = dstImg;
      const bo = ($('oteXtBase')?.value || '').trim();
      if (bo) { body.source_base = bo; body.target_base = bo; }
      body.min_bytes = parseInt(($('oteXtMinBytes')?.value || '16').trim(), 10) || 16;
      body.min_distinct_bytes = parseInt(($('oteXtMinDist')?.value || '4').trim(), 10) || 4;
      if ($('oteXtExportXdf')?.checked) body.export_xdf = true;
      if ($('oteInstallXdf')?.checked) body.install_to_user_xdfs = true;
    } else if (action === 'verify-sum10' && ed.id === 'xdf-tools') {
      const start = ($('oteXtSumStart')?.value || '').trim();
      const end = ($('oteXtSumEnd')?.value || '').trim();
      const store = ($('oteXtSumStore')?.value || '').trim();
      if (!start || !end || !store) {
        setStatus('warn', 'Enter SUM1.0 start, end, and store hex offsets (and set Local file path to the .bin image).');
        return;
      }
      body.data_start = start;
      body.data_end = end;
      body.store_address = store;
      const bits = parseInt($('oteXtSumBits')?.value || '16', 10) || 16;
      body.data_size_bits = bits;
      body.store_size_bits = bits;
      body.little_endian = Boolean($('oteXtSumLe')?.checked);
      body.mode = $('oteXtSumMode')?.value || 'sum';
    } else if (action === 'inspect' && ed.id === 'bin-patch') {
      const psel = ($('oteBpPatchSel')?.value || '').trim();
      if (psel) {
        if (/^\d+$/.test(psel)) body.patch_index = Number(psel);
        else body.patch_name = psel;
      }
    } else if (action === 'create' && ed.id === 'bin-patch') {
      const other = ($('oteOtherPath')?.value || '').trim();
      if (!other) {
        setStatus('warn', 'Enter Compare file path (target .bin) to create a patch.');
        return;
      }
      body.other_path = other;
      body.format = $('oteBpFmt')?.value || 'gob-json';
      const note = ($('oteBpNote')?.value || '').trim();
      if (note) body.note = note;
    } else if ((action === 'preview-apply' || action === 'apply') && ed.id === 'bin-patch') {
      const patch = ($('oteOtherPath')?.value || '').trim();
      if (!patch) {
        setStatus('warn', 'Enter Compare file path (patch file) to preview/apply.');
        return;
      }
      body.patch_path = patch;
      body.reverse = Boolean($('oteBpReverse')?.checked);
      const psel = ($('oteBpPatchSel')?.value || '').trim();
      if (psel) {
        if (/^\d+$/.test(psel)) body.patch_index = Number(psel);
        else body.patch_name = psel;
      }
      if (action === 'apply') {
        if (!state.lastPreview || state.lastPreview.editorId !== ed.id) {
          setStatus('warn', 'Run Preview apply first so source and output SHA-256 hashes are pinned.');
          return;
        }
        const confirm = ($('oteBpConfirm')?.value || '').trim();
        if (confirm !== 'APPLY RESEARCH BINARY PATCH') {
          setStatus('warn', 'Type APPLY RESEARCH BINARY PATCH in the Confirm field before applying.');
          return;
        }
        body.expected_source_sha256 = state.lastPreview.source_sha256 || '';
        body.expected_output_sha256 = state.lastPreview.output_sha256 || '';
        body.confirm = confirm;
      }
    } else if (action === 'scan' && ed.id === 'denso-draft') {
      const pos = ($('oteDensoPos')?.value || '').trim();
      if (pos) body.position = pos;
    } else if (action === 'scan-inline' && ed.id === 'denso-draft') {
      const pos = ($('oteDensoPos')?.value || '').trim();
      if (pos) body.start = pos;
      body.byteorder = 'little';
      if ($('oteInstallXdf')?.checked) {
        body.export_xdf = true;
        body.install_to_user_xdfs = true;
      }
    } else if (action === 'to-bin') {
      const base = ($('oteHexBase')?.value || '').trim();
      const sz = ($('oteHexSize')?.value || '').trim();
      const fill = ($('oteHexFill')?.value || '').trim();
      if (base) body.base_address = base;
      if (sz) body.size = sz;
      if (fill) {
        const fv = Number(fill);
        if (!Number.isInteger(fv) || fv < 0 || fv > 255) {
          setStatus('bad', 'Fill byte must be an integer 0..255 (e.g. 0xFF).');
          return;
        }
        body.fill_byte = fv;
      }
    } else if (action === 'slice') {
      const base = ($('oteHexBase')?.value || '').trim();
      const sz = ($('oteHexSize')?.value || '').trim();
      const fill = ($('oteHexFill')?.value || '').trim();
      body.start = base || '0';
      if (sz) body.length = sz;
      if (fill) {
        const fv = Number(fill);
        if (!Number.isInteger(fv) || fv < 0 || fv > 255) {
          setStatus('bad', 'Fill byte must be an integer 0..255.');
          return;
        }
        body.fill_byte = fv;
      }
    } else if (action === 'merge') {
      const other = ($('oteOtherPath')?.value || '').trim();
      if (!other) {
        setStatus('warn', 'Enter a second local file path to merge.');
        return;
      }
      body.other_path = other;
      const base = ($('oteHexBase')?.value || '').trim();
      const fill = ($('oteHexFill')?.value || '').trim();
      const fmt = ($('oteHexFmt')?.value || '').trim();
      if (base) body.base_address = base;
      if (fmt) body.output_format = fmt;
      if (fill) {
        const fv = Number(fill);
        if (!Number.isInteger(fv) || fv < 0 || fv > 255) {
          setStatus('bad', 'Fill byte must be an integer 0..255.');
          return;
        }
        body.fill_byte = fv;
      }
    } else if (action === 'from-bin') {
      body.format = ($('oteHexFmt')?.value || 'ihex').trim();
      const base = ($('oteHexBase')?.value || '').trim();
      const sf = ($('oteHexSkipFill')?.value || '').trim();
      if (base) body.base_address = base;
      if (sf) {
        const sv = Number(sf);
        if (!Number.isInteger(sv) || sv < 0 || sv > 255) {
          setStatus('bad', 'Skip fill byte must be an integer 0..255 (e.g. 0xFF).');
          return;
        }
        body.skip_fill = sv;
      }
    } else if (action === 'identify') {
      const img = ($('oteImagePath')?.value || '').trim();
      if (!img) {
        setStatus('warn', 'Enter a local ROM binary path to identify against this RomRaider XML.');
        return;
      }
      body.image_path = img;
    } else if (action === 'diff' || action === 'compare') {
      const other = ($('oteOtherPath')?.value || '').trim();
      if (!other) {
        setStatus('warn', 'Enter a second local file path to compare.');
        return;
      }
      body.other_path = other;
      if (ed.id === 'hex-image') {
        const base = ($('oteHexBase')?.value || '').trim();
        const fill = ($('oteHexFill')?.value || '').trim();
        if (base) body.base_address = base;
        if (fill) body.fill_byte = parseInt(fill, 0);
      } else if (ed.id === 'denso-draft') {
        const pos = ($('oteDensoPos')?.value || '').trim();
        if (pos) body.position = pos;
      }
    } else if (action === 'sites' && ed.id === 'denso-draft') {
      const other = ($('oteOtherPath')?.value || '').trim();
      if (!other) {
        setStatus('warn', 'Enter Compare file path (edited .bin) before running Changed sites.');
        return;
      }
      body.other_path = other;
      const pos = ($('oteDensoPos')?.value || '').trim();
      if (pos) body.position = pos;
      const gap = parseInt(($('oteDensoGap')?.value || '4').trim(), 10);
      if (Number.isInteger(gap)) body.gap = gap;
    } else if (action === 'export-xdf') {
      const title = ($('oteTitle')?.value || '').trim();
      if (title) body.title = title;
      if (ed.supports_all_maps && $('oteAllMaps')?.checked) body.all_maps = true;
      if (ed.supports_install_xdf && $('oteInstallXdf')?.checked) body.install_to_user_xdfs = true;
      if (ed.id === 'romraider-xml') {
        const picked = ($('oteItemInput')?.value || '').trim() || ($('oteItemSelect')?.value || '').trim();
        if (picked) body.xmlid = picked;
      } else if (ed.id === 'asam-a2l') {
        const bo = ($('oteA2lBase')?.value || '').trim();
        const grp = ($('oteA2lGroup')?.value || '').trim();
        const q = ($('oteA2lSearch')?.value || '').trim();
        const img = ($('oteImagePath')?.value || '').trim();
        if (bo) body.base_offset = bo;
        if (grp) body.group = grp;
        if (q) body.search = q;
        if (img) body.image_path = img;
      } else if (ed.id === 'denso-draft') {
        const pos = ($('oteDensoPos')?.value || '').trim();
        const prof = ($('oteDensoProfile')?.value || '').trim();
        const fam = ($('oteDensoFamily')?.value || '').trim();
        const prov = ($('oteDensoProv')?.value || '').trim();
        if (pos) body.position = pos;
        if (prof) body.profile = prof;
        if (fam) body.family = fam;
        if (prov) body.provenance = prov;
      }
    } else if (action === 'preview' || action === 'build') {
      const rawEdits = ($('oteEdits')?.value || '').trim();
      if (!rawEdits) {
        setStatus('warn', 'Paste a JSON array of edits (see the field placeholder or editor doc) before running preview/build.');
        return;
      }
      let edits;
      try {
        edits = JSON.parse(rawEdits);
      } catch (err) {
        setStatus('bad', `Edits JSON is invalid: ${err.message}`);
        return;
      }
      if (!Array.isArray(edits) || !edits.length) {
        setStatus('warn', 'Edits must be a non-empty JSON array.');
        return;
      }
      body.edits = edits;
      if (ed.supports_checksum_repair && $('oteRepair')?.checked) {
        body.allow_checksum_repair = true;
      }
      if (action === 'build') {
        if (!state.lastPreview || state.lastPreview.editorId !== ed.id) {
          setStatus('warn', 'Run Preview edits first so source and output SHA-256 hashes can be pinned to your exact build.');
          return;
        }
        const confirm = ($('oteConfirm')?.value || '').trim();
        if (!confirm) {
          setStatus('warn', `Type the exact confirmation phrase: ${ed.confirm_build || '(required)'}`);
          return;
        }
        body.expected_source_sha256 = state.lastPreview.source_sha256 || '';
        body.expected_output_sha256 = state.lastPreview.output_sha256 || '';
        body.confirm = confirm;
      }
    } else if (action === 'extract-raw') {
      const confirm = ($('oteConfirm')?.value || '').trim();
      if (!confirm) {
        setStatus('warn', `Type confirmation phrase: ${ed.confirm_extract || ''}`);
        return;
      }
      body.confirm = confirm;
    } else if (action === 'export-emubt') {
      const picked = ($('oteItemInput')?.value || '').trim() || ($('oteItemSelect')?.value || '').trim();
      const confirm = ($('oteConfirm')?.value || '').trim();
      if (!picked || !confirm) {
        setStatus('warn', `Pick a symbol and type confirmation phrase: ${ed.confirm_emubt || ''}`);
        return;
      }
      body.symbol = picked;
      body.confirm = confirm;
    }

    state.busy = true;
    setStatus('', '');
    setOutput(`Running ${action} on ${ed.id}...`);
    try {
      const res = await api(routePath(ed), { method: 'POST', body });
      state.lastResult = res;
      setOutput(res);
      if (action === 'inspect') {
        populateTargetChoices(res, ed);
        renderGridPreview(res);
        setStatus('ok', `Inspected ${ed.id} (read-only; no files written).`);
      } else if (action === 'verify') {
        const ok = res.ok !== false && !(res.verification && res.verification.ok === false);
        setStatus(ok ? 'ok' : 'warn', ok
          ? `Verified ${ed.id} (read-only).`
          : `Verification reported issues for ${ed.id}; inspect JSON output below.`);
      } else if (action === 'preview' || action === 'preview-apply' || (ed.id === 'xdf-tools' && (action === 'verify-checksums' || (action === 'repair-checksums' && res.dry_run)))) {
        state.lastPreview = {
          editorId: ed.id,
          source_sha256: res.source_sha256 || res.image_sha256 || '',
          output_sha256: res.output_sha256 || '',
        };
        const box = $('otePreviewHashes');
        if (box) {
          box.innerHTML = `<div class="gate-card ok"><p class="small"><b>Preview hashes pinned:</b> `
            + `source <code>${escapeText(String(res.source_sha256 || res.image_sha256 || '').slice(0, 16))}</code> &rarr; `
            + `output <code>${escapeText(String(res.output_sha256 || '').slice(0, 16))}</code> `
            + `(writes_file=${escapeText(String(Boolean(res.writes_file)))}). Review the diff below, then enter the confirmation phrase to build a new copy.</p></div>`;
        }
        setStatus('ok', 'Preview computed without writing any file.');
      } else if (['build', 'export-xdf', 'export-values', 'extract-raw', 'export-emubt', 'to-bin', 'from-bin', 'slice', 'merge', 'to-xdf', 'from-xdf', 'decrypt', 'relocate', 'create', 'apply', 'repair-checksums'].includes(action)) {
        const outPath = res.output_path || res.xdf_path || res.a2l_path || res.csv_path || res.patch_path || res.path || '';
        const extra = res.installed_to_user_xdfs ? ' (Installed into user XDF library — refreshed Maps & tables.)' : '';
        setStatus('ok', `${action} completed.${outPath ? ' Output: ' + outPath : ''}${extra}`);
        if (res.installed_to_user_xdfs) $('mapsRefreshBtn')?.click();
      } else if (action === 'identify') {
        const n = Array.isArray(res.matches) ? res.matches.length : 0;
        setStatus(n ? 'ok' : 'warn', n ? `Matched ${n} ROM definition(s).` : 'No ROM definition matched that binary.');
        if (n && res.matches[0].xmlid && $('oteItemInput')) {
          $('oteItemInput').value = res.matches[0].xmlid;
        }
      } else {
        setStatus('ok', `${action} completed.`);
      }
    } catch (err) {
      setOutput(err && err.payload ? err.payload : { error: err ? err.message : 'Request failed' });
      if (err && err.payload && err.payload.code === 'demo_local_only') {
        setStatus('warn', err.message);
      } else {
        setStatus('bad', err ? err.message : 'Request failed.');
      }
    } finally {
      state.busy = false;
    }
  }

  async function loadCatalog() {
    try {
      const res = await api('/api/tools/offline-editors', {
        method: 'POST',
        body: { action: 'list' },
      });
      state.catalog = res;
      state.editors = Array.isArray(res.editors) ? res.editors : [];
      populateMakeFilter();
      renderSummary();
      renderList();
      if (!state.selectedId && state.editors.length) {
        selectEditor(state.editors[0].id);
      }
    } catch (err) {
      const host = $('oteEditorList');
      if (host) {
        host.innerHTML = `<p class="muted small">Could not load offline editor catalog: ${escapeText(err ? err.message : 'unknown error')}</p>`;
      }
    }
  }

  panel.querySelectorAll('[data-ote-group]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.group = btn.getAttribute('data-ote-group') || 'all';
      panel.querySelectorAll('[data-ote-group]').forEach((b) => {
        const on = b === btn;
        b.classList.toggle('active', on);
        b.setAttribute('aria-selected', on ? 'true' : 'false');
      });
      renderList();
    });
  });
  $('oteSearch')?.addEventListener('input', (ev) => {
    state.query = ev.target.value || '';
    renderList();
  });
  $('oteMakeFilter')?.addEventListener('change', (ev) => {
    state.make = ev.target.value || '';
    renderList();
  });
  $('oteDetectBtn')?.addEventListener('click', runDetect);
  $('oteItemInput')?.addEventListener('input', (ev) => {
    if (state.allTargets && state.allTargets.length) {
      const val = String(ev.target?.value || '').trim();
      renderTargetChoices(val, val);
    }
  });
  $('oteItemSelect')?.addEventListener('change', (ev) => {
    const inp = $('oteItemInput');
    if (inp && ev.target.value) inp.value = ev.target.value;
  });
  $('oteEdits')?.addEventListener('input', () => {
    state.lastPreview = null;
    updateStagedBadge();
  });
  $('oteClearEditsBtn')?.addEventListener('click', () => {
    writeStagedEdits([]);
    panel.querySelectorAll('.ote-cell-staged').forEach((td) => td.classList.remove('ote-cell-staged'));
  });

  // Expose helper so the readiness card and other panels can jump straight to an editor.
  window.openOfflineEditor = function openOfflineEditor(editorId) {
    if (editorId && state.editors.some((e) => e.id === editorId)) {
      state.group = 'all';
      state.query = '';
      state.make = '';
      if ($('oteSearch')) $('oteSearch').value = '';
      if ($('oteMakeFilter')) $('oteMakeFilter').value = '';
      panel.querySelectorAll('[data-ote-group]').forEach((b) => {
        const on = b.getAttribute('data-ote-group') === 'all';
        b.classList.toggle('active', on);
        b.setAttribute('aria-selected', on ? 'true' : 'false');
      });
      selectEditor(editorId);
    }
    const allBtn = document.querySelector('#firmwareOrganizer [data-fw-filter="all"]');
    if (allBtn && panel.classList.contains('hidden')) allBtn.click();
    if (typeof navigateToView === 'function') {
      navigateToView('firmware');
    } else {
      const fwNav = document.querySelector('.nav[data-view="firmware"]');
      if (fwNav) fwNav.click();
    }
    panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  document.querySelectorAll('[data-open-offline-editors]').forEach((btn) => {
    btn.addEventListener('click', () => window.openOfflineEditor(btn.getAttribute('data-open-offline-editors') || ''));
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', loadCatalog);
  } else {
    loadCatalog();
  }
})();
