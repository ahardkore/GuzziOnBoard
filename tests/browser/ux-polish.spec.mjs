import { test, expect } from '@playwright/test';

/* The decluttered chrome must stay honest and stay out of the way:
 * disclosures fold but never disappear, inert views say what is missing,
 * and the Tools bench never shows a clipped wall of chips. */

test('hosted-demo banner keeps the boundary visible, folds the detail, and remembers the choice', async ({ page }) => {
  await page.goto('/web/index.html');
  const banner = page.locator('#demoBanner');
  await expect(banner).toBeVisible();
  await expect(banner.locator('.demo-banner-lead')).toContainText('nothing here connects to real hardware');
  await expect(banner.locator('.demo-banner-body')).toBeHidden();

  await banner.locator('.demo-banner-toggle').click();
  await expect(banner.locator('.demo-banner-body')).toBeVisible();
  await expect(banner.locator('.demo-banner-body')).toContainText('Nothing here can connect to real hardware');
  await expect(banner.locator('.demo-banner-toggle')).toHaveAttribute('aria-expanded', 'true');

  await page.reload();
  await expect(page.locator('#demoBanner .demo-banner-body')).toBeVisible();
  await page.locator('#demoBanner .demo-banner-toggle').click();
  await page.reload();
  await expect(page.locator('#demoBanner .demo-banner-body')).toBeHidden();
});

test('per-view simulation notes keep the headline and fold the long tail', async ({ page }) => {
  await page.goto('/web/index.html');
  await page.locator('.nav[data-view="firmware"]').click();
  const note = page.locator('#firmware .demo-local-notice');
  await expect(note).toContainText('Simulated, and time-compressed.');
  await expect(note.locator('.demo-note-tail')).toBeHidden();
  await note.locator('.demo-note-toggle').click();
  await expect(note.locator('.demo-note-tail')).toBeVisible();
  await expect(note.locator('.demo-note-tail')).toContainText('real algorithms');
  await expect(note.locator('.demo-note-toggle')).toHaveAttribute('aria-expanded', 'true');
});

test('session-dependent views offer one Open Garage strip that clears on connect', async ({ page }) => {
  await page.goto('/web/index.html');
  for (const view of ['overview', 'live', 'faults', 'service', 'procedures']) {
    await page.locator(`.nav[data-view="${view}"]`).click();
    await expect(page.locator(`#${view} .connect-gate`)).toBeVisible();
    await expect(page.locator(`#${view} .connect-gate`)).toContainText('No ECU session open');
  }
  await page.locator('.nav[data-view="live"]').click();
  await page.locator('#live .connect-gate button').click();
  await expect(page.locator('#pageTitle')).toHaveText('Garage');

  await page.locator('#connectBtn').click();
  await expect(page.locator('#connTitle')).toHaveText('Connected', { timeout: 15000 });
  for (const view of ['overview', 'live', 'faults', 'service', 'procedures']) {
    await page.locator(`.nav[data-view="${view}"]`).click();
    await expect(page.locator(`#${view} .connect-gate`)).toBeHidden();
  }
});

test('tools quick-jump shows two rows with an explicit expand, and short lists show in full', async ({ page }) => {
  await page.goto('/web/index.html');
  await page.locator('.nav[data-view="tools"]').click();
  await expect(page.locator('#toolsQuickJump')).toBeVisible();
  await expect(page.locator('.tools-jump-chips')).toHaveClass(/collapsed/);
  const toggle = page.locator('#toolsJumpToggle');
  await expect(toggle).toContainText('Show all 48 tools');
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');

  await toggle.click();
  await expect(page.locator('.tools-jump-chips')).not.toHaveClass(/collapsed/);
  await expect(page.locator('#toolsJumpToggle')).toContainText('Show less');

  // A filtered brand list is short enough to show without a toggle.
  await page.locator('#toolsBrandSelect').selectOption('honda');
  await expect(page.locator('#toolsJumpToggle')).toHaveCount(0);
  await expect(page.locator('.tools-jump-chips')).not.toHaveClass(/collapsed/);
});

test('back to top appears only after scrolling and returns to the top', async ({ page }) => {
  await page.goto('/web/index.html');
  await page.locator('.nav[data-view="tools"]').click();
  const btn = page.locator('#backToTopBtn');
  await expect(btn).toBeHidden();
  await page.evaluate(() => { document.getElementById('workbenchMain').scrollTop = 900; });
  await expect(btn).toBeVisible();
  await btn.click();
  await expect.poll(() => page.evaluate(() => document.getElementById('workbenchMain').scrollTop)).toBe(0);
  await expect(btn).toBeHidden();
});

test('the context bar stays visible while a long view scrolls', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/web/index.html');
  await page.locator('.nav[data-view="tools"]').click();
  await page.evaluate(() => { document.getElementById('workbenchMain').scrollTop = 1200; });
  const box = await page.locator('.topbar').boundingBox();
  expect(box.y).toBeLessThan(120);
  await expect(page.locator('#pageTitle')).toBeVisible();
});

test('narrow layouts keep compact chrome, no overflow, and working navigation', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/web/index.html');
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await page.locator('.nav[data-view="tools"]').click();
  await expect(page.locator('#pageTitle')).toHaveText('Tools');
  const overflowTools = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflowTools).toBeLessThanOrEqual(1);
});
