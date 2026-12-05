/* Read-only TunerPro file inspection; the server treats DLL bytes as data. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const kind = $('tunerproKind'), file = $('tunerproFile'), run = $('tunerproRun');
  const clear = $('tunerproClear'), out = $('tunerproOut');
  if (!kind || !file || !run || !clear || !out) return;
  let generation = 0;
  function reset() { generation++; out.textContent = ''; }
  kind.addEventListener('change', reset); file.addEventListener('change', reset);
  clear.addEventListener('click', () => { file.value = ''; reset(); });
  run.addEventListener('click', async () => {
    const token = ++generation;
    out.textContent = '';
    if (isHostedDemo()) { out.textContent = 'The hosted demo cannot inspect local files.'; return; }
    try {
      const selected = file.files?.[0];
      if (!selected || !selected.size || selected.size > 2 * 1024 * 1024) throw new Error('Choose a file between 1 byte and 2 MiB.');
      const bytes = new Uint8Array(await selected.arrayBuffer());
      if (token !== generation) return;
      let binary = '';
      for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
      out.textContent = 'Inspecting selected file as data…';
      const result = await api('/api/tools/tunerpro', { method: 'POST', body: {kind: kind.value, data_base64: btoa(binary)} });
      if (token !== generation) return;
      out.textContent = `${selected.name} · SHA-256 ${result.sha256}\n${result.note}\nValidation scope: ${result.validation}\nThis validation describes the inspected source-app findings, not the identity or correctness of this selected file.\n\n${JSON.stringify(result.result, null, 2)}`;
    } catch (error) { if (token === generation) out.textContent = `Not inspected: ${error.message}`; }
  });
})();
