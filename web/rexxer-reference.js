/* Reported names only: no DLL loading, checksum calculation or fitment claim. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const load = $('rexxerLoad'), search = $('rexxerSearch'), out = $('rexxerOut');
  if (!load || !search || !out) return;
  let data = null;
  function render() {
    if (!data) return;
    const query = search.value.trim().toLowerCase();
    const results = data.entries.filter(item => `${item.vendor} ${item.name}`.toLowerCase().includes(query));
    out.textContent = `Measured census: ${data.getter_count} getters of ${data.method_count} methods in PWGChecksum.dll. ${results.length} match(es).\nNames are research leads only, not supported ECU checksums or fitment. The native Cktrl.dll that implements them is not in the installer.\n\n` + results.map(item => `${item.vendor}: ${item.name}`).join('\n');
  }
  search.addEventListener('input', render);
  load.addEventListener('click', async () => {
    if (data) { render(); return; }
    load.disabled = true;
    try {
      const response = await fetch('rexxer-reference.json');
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const candidate = await response.json();
      if (!candidate || !Array.isArray(candidate.entries) || candidate.getter_count !== candidate.entries.length ||
          !candidate.entries.every(item => typeof item.vendor === 'string' && typeof item.name === 'string')) throw new Error('Invalid reference index.');
      data = candidate; search.disabled = false; render();
    } catch (error) { out.textContent = `Reference unavailable: ${error.message}`; }
    finally { load.disabled = false; }
  });
})();
