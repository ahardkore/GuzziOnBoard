import { test, expect } from '@playwright/test';

async function openEditor(page) {
  await page.goto('/web/index.html');
  await expect(page.locator('#connectBtn')).toBeEnabled({ timeout: 20_000 });
  await page.locator('#connectBtn').click();
  await expect(page.locator('#connTitle')).toHaveText('Connected', { timeout: 20_000 });

  // A protected base map is intentionally unavailable until a verified
  // two-pass backup exists. Exercise that browser-side job and file the result
  // rather than injecting editor state.
  await page.evaluate(async () => {
    const started = await fetch('/api/memory/backup', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ region: 'flash' }),
    }).then((response) => response.json());
    let job = started;
    const deadline = Date.now() + 30_000;
    while (job.state === 'running' && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 100));
      job = await fetch('/api/memory/progress').then((response) => response.json());
    }
    if (job.state !== 'done' || !job.result?.path) throw new Error('demo backup did not finish');
    const filed = await fetch('/api/memory/basemap', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ region: 'flash', path: job.result.path }),
    });
    if (!filed.ok) throw new Error(`base-map filing failed: ${filed.status}`);
  });
  await page.locator('[data-view="firmware"]').click();
  await expect(page.locator('#mapsBaseBtn')).toBeEnabled({ timeout: 30_000 });
  const smallerDefinition = page.locator('#xdfSelect option[value="5AM_GuzziDiag_One_Lambda_V1.41.xdf"]');
  if (await smallerDefinition.count()) {
    await page.locator('#xdfSelect').selectOption('5AM_GuzziDiag_One_Lambda_V1.41.xdf');
  }

  // The bundled community XDFs use static axis labels. For the axis-editor DOM
  // path, promote numeric labels in this test response to an image-backed test
  // fixture; production still trusts only the XDF's `editable` declaration.
  await page.evaluate(() => {
    const applicationFetch = window.fetch;
    window.fetch = async (...args) => {
      const response = await applicationFetch(...args);
      const target = typeof args[0] === 'string' ? args[0] : args[0]?.url || '';
      const method = String(args[1]?.method || 'GET').toUpperCase();
      if (!target.includes('/api/maps/render') || method !== 'POST' || !response.ok) return response;
      const payload = await response.json();
      (payload.tables || []).forEach((table) => {
        for (const axisName of ['x', 'y']) {
          const axis = table.axes?.[axisName];
          const values = (axis?.values || []).map(Number);
          if (!axis || values.some((value) => !Number.isFinite(value))) continue;
          Object.assign(axis, {
            editable: true, raw_values: [...values], equation: 'X',
            address: 'browser-test-fixture', size_bits: 32, signed: true,
          });
        }
      });
      return new Response(JSON.stringify(payload), {
        status: response.status, statusText: response.statusText,
        headers: { 'Content-Type': 'application/json' },
      });
    };
  });
  await page.locator('#mapsBaseBtn').click();
  await expect(page.locator('#mapsOut .map-grid').first()).toBeVisible({ timeout: 30_000 });
}


test('stale and overlapping renders cannot install mismatched inputs', async ({ page }) => {
  await openEditor(page);
  await page.evaluate(() => {
    window.originalRenderFetch = window.fetch;
    window.pendingRenders = [];
    window.renderPromises = [];
    window.fetch = async (...args) => {
      const response = await window.originalRenderFetch(...args);
      if (String(args[0]).includes('/api/maps/render')) {
        await new Promise((resolve) => window.pendingRenders.push(resolve));
      }
      return response;
    };
  });
  const startRender = async () => {
    const count = await page.evaluate(() => window.pendingRenders.length);
    await page.evaluate(() => { window.renderPromises.push(document.querySelector('#mapsBaseBtn').onclick()); });
    await expect.poll(() => page.evaluate(() => window.pendingRenders.length)).toBe(count + 1);
  };
  const release = async (index) => {
    await page.evaluate(async (i) => { window.pendingRenders[i](); await window.renderPromises[i]; }, index);
    await expect(page.locator('#mapsOut')).toContainText('Map inputs changed during rendering');
  };
  const originalBase = await page.locator('#mapsAddressBase').inputValue();
  const originalPath = await page.locator('#mapsImagePath').inputValue();
  const originalXdf = await page.locator('#xdfSelect').inputValue();
  const otherXdf = await page.locator('#xdfSelect option').evaluateAll((opts, value) =>
    opts.map((o) => o.value).find((v) => v && v !== value), originalXdf);
  expect(otherXdf).toBeTruthy();
  await startRender();
  await page.locator('#mapsAddressBase').fill('0');
  await release(0);
  expect(await page.evaluate(() => mapLogRenderInputsMatch())).toBe(false);
  await page.locator('#mapsAddressBase').fill(originalBase);
  await startRender();
  await page.locator('#mapsImagePath').fill('/browser-demo/changed.bin');
  await page.locator('#mapsImagePath').fill(originalPath);
  await release(1); // reverting the visible value must not resurrect an old request
  await startRender();
  await page.locator('#xdfSelect').selectOption(otherXdf);
  await page.locator('#xdfSelect').selectOption(originalXdf);
  await release(2);
  await startRender();
  await startRender();
  await page.evaluate(async () => { window.pendingRenders[4](); await window.renderPromises[4]; });
  await expect(page.locator('#mapsOut .map-grid').first()).toBeVisible({ timeout: 30_000 });
  await page.evaluate(async () => { window.latestRender = maps.render; window.pendingRenders[3](); await window.renderPromises[3]; });
  // The earlier response must not replace the newer render or its DOM.
  expect(await page.evaluate(() => maps.render === window.latestRender)).toBe(true);
  await expect(page.locator('#mapsOut .map-grid').first()).toBeVisible();
});

test('hosted preview and build enforce optional source and XDF hash locks', async ({ page }) => {
  await openEditor(page);
  const result = await page.evaluate(async () => {
    const body = {
      path: maps.render.source.path, xdf: document.querySelector('#xdfSelect').value,
      expected_source_sha256: maps.render.source.sha256, expected_xdf_sha256: maps.render.xdf.sha256,
      changes: [], accept_non_base_source: true,
      acknowledgement: maps.build.acknowledgement,
      recommendation: { mode: 'dyno', title: 'Synthetic fixture', rationale: 'Synthetic local fixture only' },
    };
    const errors = [];
    for (const endpoint of ['/api/maps/preview', '/api/maps/build']) {
      for (const field of ['expected_source_sha256', 'expected_xdf_sha256']) {
        try { await api(endpoint, { method: 'POST', body: {...body, [field]: '0'.repeat(64)} }); errors.push('accepted'); }
        catch (err) { errors.push(err.message); }
      }
    }
    return errors;
  });
  expect(result).toEqual([
    expect.stringContaining('source image changed'), expect.stringContaining('XDF changed'),
    expect.stringContaining('source image changed'), expect.stringContaining('XDF changed'),
  ]);
});

test('log-staged proposals remain bound to source bytes through preview and build', async ({ page }) => {
  await openEditor(page);
  const fixture = await page.evaluate(() => {
    const file = window.GUZZI_DEMO.lab.fs[maps.render.source.path];
    const path = '/browser-demo/synthetic-log-lock.bin';
    window.GUZZI_DEMO.lab.fs[path] = { ...file, path, bytes: new Uint8Array(file.bytes) };
    return {path};
  });
  await page.locator('#mapsImagePath').fill(fixture.path);
  await page.locator('#mapsRenderBtn').click();
  await expect.poll(() => page.evaluate(() => maps.render?.source?.path)).toBe(fixture.path);
  const table = await page.evaluate(() => {
    const t = maps.render.tables.find((candidate) => candidate.x.length >= 2 && candidate.y.length >= 1
      && candidate.x.every((v) => String(v).trim() !== '' && Number.isFinite(Number(v)))
      && candidate.y.every((v) => String(v).trim() !== '' && Number.isFinite(Number(v)))
      && new Set(candidate.x.map(Number)).size === candidate.x.length
      && new Set(candidate.y.map(Number)).size === candidate.y.length
      && Number(candidate.values?.[0]?.[0]) > 1);
    return t ? {id: t.id, x: Number(t.x[0]), y: Number(t.y[0])} : null;
  });
  expect(table).not.toBeNull();
  await page.locator('.map-log-tools > summary').click();
  const csv = ['RPM,Load,Measured AFR,Target AFR', ...Array(10).fill(`${table.x},${table.y},15,14`)].join('\n');
  await page.locator('#mapLogFile').setInputFiles({name: 'synthetic.csv', mimeType: 'text/csv', buffer: Buffer.from(csv)});
  await page.locator('#mapLogTable').selectOption(table.id);
  await page.locator('#mapLogAnalyzeBtn').click();
  await expect(page.locator('#mapLogStageBtn')).toBeEnabled({timeout: 15_000});
  await page.locator('#mapLogStageBtn').click();
  await page.locator('#modalConfirm').click();
  await expect.poll(() => page.evaluate(() => maps.changes.size)).toBeGreaterThan(0);
  await page.locator('#mapEvidenceMode').selectOption('dyno');
  await page.locator('#mapEvidenceTitle').fill('Synthetic fixture');
  await page.locator('#mapEvidenceRationale').fill('Synthetic values for an offline browser test only.');
  await page.locator('#mapAckCheck').check();
  await page.locator('#mapNonBaseAccept').check();
  await page.evaluate((path) => {
    const original = window.fetch;
    window.mapRequests = [];
    window.fetch = (...args) => {
      if (String(args[0]).includes('/api/maps/preview') || String(args[0]).includes('/api/maps/build'))
        window.mapRequests.push({path: args[0], body: JSON.parse(args[1].body)});
      return original(...args);
    };
    window.imageByteIndex = window.GUZZI_DEMO.lab.fs[path].bytes.length - 1;
    window.GUZZI_DEMO.lab.fs[path].bytes[window.imageByteIndex] ^= 1;
  }, fixture.path);
  await page.locator('#mapBuildBtn').click();
  await expect(page.locator('#mapBuildOut')).toContainText('source image changed', {timeout: 20_000});
  await expect(page.locator('#modal')).toBeHidden();
  await page.evaluate((path) => { window.GUZZI_DEMO.lab.fs[path].bytes[window.imageByteIndex] ^= 1; }, fixture.path);
  await page.locator('#mapBuildBtn').click();
  await expect(page.locator('#modal')).toBeVisible({timeout: 20_000});
  const snapshot = await page.evaluate((path) => {
    window.GUZZI_DEMO.lab.fs[path].bytes[window.imageByteIndex] ^= 1;
    return {keys: Object.keys(window.GUZZI_DEMO.lab.fs).sort(), source: maps.render.source.sha256, xdf: maps.render.xdf.sha256};
  }, fixture.path);
  await page.locator('#modalConfirm').click();
  await expect(page.locator('#mapBuildOut')).toContainText('source image changed', {timeout: 20_000});
  const observed = await page.evaluate(() => ({keys: Object.keys(window.GUZZI_DEMO.lab.fs).sort(), requests: window.mapRequests}));
  expect(observed.keys).toEqual(snapshot.keys);
  expect(observed.requests.map((r) => r.path)).toEqual(['/api/maps/preview', '/api/maps/preview', '/api/maps/build']);
  for (const request of observed.requests) {
    expect(request.body.expected_source_sha256).toBe(snapshot.source);
    expect(request.body.expected_xdf_sha256).toBe(snapshot.xdf);
  }
  expect(observed.requests[2].body.expected_plan_sha256).toBeTruthy();
});
