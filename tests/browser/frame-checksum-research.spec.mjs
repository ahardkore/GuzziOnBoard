import { test, expect } from '@playwright/test';

test('offline frame checksum comparison, including invalid and mismatching input', async ({ page }) => {
  await page.goto('/web/index.html');
  await page.locator('[data-view="tools"]').click();
  await page.locator('#toolsSearchInput').fill('Frame checksum comparison');
  await expect(page.locator('#frameChecksumResearch')).toBeVisible();
  await page.locator('#frameChecksumBytes').fill('68 6A F1 01 00 C4');
  await page.locator('#frameChecksumCompare').click();
  await expect(page.locator('#frameChecksumOut')).toContainText('Calculated C4 · observed C4 · match');
  await page.locator('#frameChecksumBytes').fill('68 6A F1 01 00 C5');
  await page.locator('#frameChecksumCompare').click();
  await expect(page.locator('#frameChecksumOut')).toContainText('mismatch');
  await page.locator('#frameChecksumPosition').fill('4');
  await page.locator('#frameChecksumCompare').click();
  await expect(page.locator('#frameChecksumOut')).toContainText('outside that range');
  await page.locator('#frameChecksumBytes').fill('01zz');
  await page.locator('#frameChecksumCompare').click();
  await expect(page.locator('#frameChecksumOut')).toContainText('two-digit hex');
});
