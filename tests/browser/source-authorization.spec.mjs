import { test, expect } from '@playwright/test';

test('reviewed-source authorization uses its own acknowledgement and basis without claiming bench tests', async ({page}) => {
  await page.goto('/web/index.html');
  await expect(page.locator('#connectBtn')).toBeEnabled();
  await page.locator('#connectBtn').click();
  await expect(page.locator('#connTitle')).toHaveText('Connected');
  await page.locator('[data-view="firmware"]').click();
  // UI fixture only: no physical connection. Backend policy is covered in Python.
  await page.evaluate(async () => {
    const realFetch = window.fetch.bind(window);
    window.sourceRequests = []; window.sourceEnabled = false;
    window.fetch = async (url, options) => {
      const path = String(url).split('?')[0];
      if (path === '/api/programming/unlock-writer') {
        window.sourceRequests.push(JSON.parse(options.body)); window.sourceEnabled = true;
        return new Response('{}', {status:200});
      }
      if (path === '/api/programming/lock-writer') {
        window.sourceEnabled = false; return new Response('{}', {status:200});
      }
      const response = await realFetch(url, options);
      if (path !== '/api/memory') return response;
      const body = await response.json();
      Object.assign(body.capabilities, {
        simulated:false, fresh_pre_write_rpm_required:true, fresh_pre_write_voltage_required:true, fresh_pre_write_identity_required:true, implemented_writer_available:true, implemented_writer_regions:['flash'],
        write_supported:window.sourceEnabled, unverified_hardware_writes_enabled:false,
        unverified_hardware_writer_unlocked:window.sourceEnabled,
        source_writer_acknowledgement:'I accept the documented source path, stopped-engine operation and recovery risk',
        source_write_authorization:{eligible:true, enabled:window.sourceEnabled, gob_hardware_tested:false,
          source:'https://github.com/denandz/5am_util/blob/73ba179513bf750004e9e06e6262d94d6c300260/main.c'},
      });
      return new Response(JSON.stringify(body), {status:200});
    };
    await loadMemory();
  });
  await expect(page.locator('#unlockWriterBtn')).toHaveText('Authorize documented source path');
  await expect(page.locator('#writerUnlockOut')).toContainText('bench testing is not a prerequisite');
  await expect(page.locator('#memCaps')).toContainText('A fresh 5AM RPM reply must be exactly zero');
  await expect(page.locator('#memCaps')).toContainText('A fresh 5AM battery-voltage reply must meet the configured minimum');
  await expect(page.locator('#memCaps')).toContainText('Fresh 5AM hardware/software identifiers must match');
  await page.locator('#writerUnlockDetails').evaluate(el => {el.open = true;});
  // Fixture uses the simulator's preaccepted key risk; don't carry that into this request.
  await page.locator('#unverifiedKeysChk').evaluate(el => { el.checked = false; });
  await page.locator('#writerAckCheck').check();
  await page.locator('#unlockWriterBtn').click();
  await expect(page.locator('#writerUnlockOut')).toContainText('Authorized · documented-source');
  expect(await page.evaluate(() => window.sourceRequests)).toEqual([{
    basis:'documented-source', region:'flash',
    acknowledgement:'I accept the documented source path, stopped-engine operation and recovery risk',
    allow_unverified_keys:false,
  }]);
  await page.locator('#lockWriterBtn').click();
  await expect(page.locator('#unlockWriterBtn')).toBeEnabled();
  await expect(page.locator('#writerAckCheck')).not.toBeChecked();
  await page.evaluate(() => renderMemoryProgress({state:'done', name:'write:flash', result:{
    verified:true, verification:{readback_path:'local-readback.bin'},
  }}));
  await expect(page.locator('#memResult')).toContainText('Write readback: matched target');
  await expect(page.locator('#memResult')).toContainText('Flash persistence after power cycling was not verified');
  await expect(page.locator('#memResult')).not.toContainText('Two reads compared');

});
