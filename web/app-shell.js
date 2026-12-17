/* GuzziOnBoard IDE shell chrome, menus, ribbon telemetry, XDF tree,
 * section organizers, preset browser, and preferences modal.
 *
 * Loaded immediately after web/app.js so it shares the global workstation
 * helpers and state in classic script scope.
 */
'use strict';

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
