/* Local, inert-text evidence explorer. The generated bundle is fetched only
 * on request and its contents are never interpreted as HTML or executable code. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const load = $('marelliEvidenceLoad'), search = $('marelliEvidenceSearch');
  const files = $('marelliEvidenceFiles'), out = $('marelliEvidenceOut'), status = $('marelliEvidenceStatus');
  if (!load || !search || !files || !out || !status) return;
  let evidence = null, selected = null;
  function show() {
    selected = evidence?.files.find(file => file.name === files.value) || null;
    out.textContent = selected ? selected.text : '';
    status.textContent = selected ? `${selected.name} · SHA-256 ${selected.sha256}` : 'No matching evidence files.';
  }
  function filter() {
    if (!evidence) return;
    const query = search.value.trim().toLowerCase();
    const matches = evidence.files.filter(file => !query || file.name.toLowerCase().includes(query) || file.text.toLowerCase().includes(query));
    files.replaceChildren();
    for (const file of matches) {
      const option = document.createElement('option');
      option.value = file.name; option.textContent = file.name; files.appendChild(option);
    }
    if (matches.some(file => file.name === selected?.name)) files.value = selected.name;
    else if (matches.some(file => file.name === 'COVERAGE.md')) files.value = 'COVERAGE.md';
    show();
  }
  load.addEventListener('click', async () => {
    if (evidence) { filter(); return; }
    load.disabled = true; status.textContent = 'Loading local evidence…';
    try {
      const response = await fetch('marelli-evidence.json');
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      if (!data || data.source !== 'reports/marelli-security' || !Array.isArray(data.files) ||
          !data.files.every(file => typeof file.name === 'string' && typeof file.text === 'string' && /^[a-f0-9]{64}$/.test(file.sha256))) {
        throw new Error('Invalid evidence bundle.');
      }
      evidence = data; search.disabled = false; files.disabled = false;
      load.textContent = `Evidence loaded (${data.files.length} files)`; filter();
    } catch (error) { status.textContent = `Could not load local evidence: ${error.message}`; }
    finally { load.disabled = false; }
  });
  search.addEventListener('input', filter); files.addEventListener('change', show);
})();
