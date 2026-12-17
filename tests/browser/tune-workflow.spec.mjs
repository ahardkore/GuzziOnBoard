import { test, expect } from '@playwright/test';

/*
 * The guided tuning panel, driven through the hosted demo's request layer.
 *
 * The demo answers `/api/tune/readiness` from its snapshot and refuses the
 * write-shaped workflow routes with a reason. So this spec exercises the part
 * that has to be right in a browser - the readiness table, the stepper states,
 * the exact-acknowledgement refusal - and asserts that the panel never claims a
 * build it cannot make. The full build path is covered without a browser by
 * tests/test_tune_readiness.py and tests/test_tune_workflow_ui.py.
 */

async function openPanel(page) {
  await page.goto('/web/index.html');
  await expect(page.locator('#connectBtn')).toBeEnabled({ timeout: 20_000 });
  await page.locator('[data-view="firmware"]').click();
  const card = page.locator('#tuneWorkflowCard');
  await card.scrollIntoViewIfNeeded();
  return card;
}

test('the panel states the readiness it read, and offers only startable makes', async ({ page }) => {
  const card = await openPanel(page);
  const summary = card.locator('#tuneReadinessOut');
  await expect(summary).toContainText(/makes have tables for offline editing/, { timeout: 20_000 });
  await expect(summary).toContainText('profiles have an open default flash gate');

  // "Has a definition" and "can be edited" are different numbers, and the panel
  // has to say both: a definition starts a session, a checksum path is what
  // lets the build certify what it produced.
  await expect(summary).toContainText(/\d+ can start a session/);
  await expect(summary).toContainText('stop at the edit stage');
  await expect(summary).toContainText('Magneti Marelli MBC1');

  // The demo's snapshot has Moto Guzzi definitions and no Harley definition, so
  // exactly one of those two names may appear in the startable list.
  await expect(summary).toContainText('Moto Guzzi');
  await expect(summary).not.toContainText('Harley-Davidson');

  const options = card.locator('#tuneMakeProfile option');
  await expect(options.first()).toBeAttached();
  const labels = await options.allInnerTexts();
  expect(labels.length).toBeGreaterThan(0);
  for (const label of labels) {
    expect(label).not.toContain('Harley-Davidson');
    expect(label).not.toContain('Kawasaki');
  }
});

test('the stepper shows five ordered steps and only the first is offered', async ({ page }) => {
  const card = await openPanel(page);
  const steps = card.locator('.tune-step');
  await expect(steps).toHaveCount(5);
  await expect(steps.nth(0)).toHaveAttribute('data-step', 'definition');
  await expect(steps.nth(4)).toHaveAttribute('data-step', 'finalize');
  for (let index = 0; index < 5; index += 1) {
    await expect(steps.nth(index)).toHaveAttribute('data-state', 'locked');
  }
  await expect(card.locator('#tuneStartBtn')).toBeEnabled();
  await expect(card.locator('#tuneBuildBtn')).toHaveCount(0);
});

test('the demo refuses to start a session rather than faking one', async ({ page }) => {
  const card = await openPanel(page);
  await expect(card.locator('#tuneStartBtn')).toBeEnabled({ timeout: 20_000 });
  await card.locator('#tuneStartBtn').click();
  // A refusal is rendered as a gate card naming the reason, never as a stepper
  // that advances with no session behind it.
  await expect(card.locator('#tuneStepBody .gate-card.bad')).toContainText(/Refused/i);
  await expect(card.locator('.tune-step').nth(0)).toHaveAttribute('data-state', 'locked');
  await expect(page.locator('#toast')).not.toContainText('Session started');
});

test('the panel says plainly that a build is a file, not a motorcycle', async ({ page }) => {
  const card = await openPanel(page);
  const blurb = card.locator('p').first();
  await expect(blurb).toContainText('Nothing here writes to a motorcycle');
});

test('the checklist marks are words, not glyphs the bundled font lacks', async ({ page }) => {
  // Chromium in this repo ships fonts with "·" and "→" but no U+2713/U+2610, so
  // a check-mark cell rendered as nothing and a verified row looked identical
  // to an open one. The panel says the status instead.
  const card = await openPanel(page);
  // Scope to the tuning card: other panels legitimately use those glyphs.
  const markup = await card.evaluate((node) => node.innerHTML);
  expect(markup).not.toContain('\u2713');
  expect(markup).not.toContain('\u2610');
});
