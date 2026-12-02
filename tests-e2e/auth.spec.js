import { test, expect } from '@playwright/test';

test('frontend login and navigation', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveTitle(/Disaster Relief Engine/);
  await page.fill('input[autocomplete="username"]', 'test_dispatcher');
  await page.fill('input[autocomplete="current-password"]', 'TestPassword123');
  await page.click('button:has-text("Sign in")');
  await expect(page.getByRole('link', { name: 'Incidents' })).toBeVisible({ timeout: 10000 });
});
