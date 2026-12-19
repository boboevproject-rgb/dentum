import { test, expect } from '@playwright/test'

/**
 * First-run wizard. Needs an UNINITIALIZED database (no users) — run via
 * ``./scripts/e2e-fresh.sh`` which resets the DB, runs this spec with
 * ``E2E_FRESH=1`` and re-seeds the demo afterwards.
 */
test.skip(!process.env.E2E_FRESH, 'requires a fresh DB (scripts/e2e-fresh.sh)')
test.use({ locale: 'es-ES', timezoneId: 'Europe/Madrid' })

const API_BASE = process.env.E2E_API_BASE || 'http://localhost:8000'
const clinics = '/api/v1/auth/clinics'
const users = '/api/v1/auth/users'
const onboarding = '/api/v1/auth/clinic/settings/onboarding'
const coldStart = { timeout: 45_000 }

test('fresh install: /setup creates an operative Spanish clinic and shows the getting-started card', async ({ page }) => {
  test.setTimeout(180_000)
  // Presets load on mount, after Nuxt hydrates the account form.
  const presets = page.waitForResponse('**/api/v1/auth/setup/presets', coldStart)
  await page.goto('/setup', coldStart)
  expect((await presets).ok()).toBe(true)

  // Step 1 — admin account
  await page.locator('input[name="firstName"]').fill('Ana')
  await page.locator('input[name="lastName"]').fill('Pérez')
  await page.locator('input[name="email"]').fill('ana@e2e.clinic')
  await page.locator('input[name="password"]').fill('Secure123xyz')
  await page.locator('input[name="passwordConfirm"]').fill('Secure123xyz')
  await page.getByRole('button', { name: /siguiente|next/i }).click()

  // Step 2 — use the default country inferred from the browser.
  await page.locator('input[name="clinicName"]').fill('Clínica E2E')
  await expect(page.locator('form button').filter({ hasText: /España|Spain/ })).toBeVisible()
  const taxId = page.locator('input[name="taxId"]')
  await taxId.fill('B12345674')
  await expect(taxId).toHaveValue('B12345674')

  // Keep both probes offline until the card actually offers a retry.
  // This also catches automatic GET retries during a cold dashboard start.
  let offline = true
  await page.route(/\/api\/v1\/auth\/(clinics|users)$/, (route) => {
    const request = route.request()
    return request.method() === 'GET' && offline
      ? route.fulfill({ status: 503, json: {} })
      : route.continue()
  })
  const patches: unknown[] = []
  page.on('request', (request) => {
    if (request.method() === 'PATCH' && new URL(request.url()).pathname === onboarding) {
      patches.push(request.postDataJSON())
    }
  })
  const clinicFailure = page.waitForResponse(r => r.url().endsWith(clinics) && r.status() === 503, coldStart)
  const teamFailure = page.waitForResponse(r => r.url().endsWith(users) && r.status() === 503, coldStart)
  await page.getByRole('button', { name: /crear mi clínica|create my clinic/i }).click()
  await page.waitForURL(url => url.pathname === '/', coldStart)
  await Promise.all([clinicFailure, teamFailure])

  const card = page.getByRole('region', { name: /puesta en marcha|getting started/i })
  const retry = card.getByRole('button', { name: /^(reintentar|retry)$/i })
  const configure = card.getByRole('button', { name: /^(configurar|set up)$/i })
  await expect(retry).toBeVisible(coldStart)
  await expect(configure).toHaveCount(0)
  expect(patches).toEqual([])

  offline = false
  const clinicLoaded = page.waitForResponse(r => r.url().endsWith(clinics) && r.ok(), coldStart)
  const teamLoaded = page.waitForResponse(r => r.url().endsWith(users) && r.ok(), coldStart)
  await retry.click()
  await Promise.all([clinicLoaded, teamLoaded])
  await expect(configure.first()).toBeVisible(coldStart)
  await expect(retry).toHaveCount(0)
  expect(patches).toEqual([])

  // Seeded defaults are visible through the API
  const token = (await page.context().cookies()).find(c => c.name === 'dp_access')?.value
  expect(token).toBeTruthy()
  const headers = { Authorization: `Bearer ${token}` }
  const series = await page.request.get(`${API_BASE}/api/v1/billing/series`, { headers })
  expect((await series.json()).data.map((s: { prefix: string }) => s.prefix).sort()).toEqual(['FAC', 'RECT'])
  const cabinets = await page.request.get(`${API_BASE}/api/v1/agenda/cabinets`, { headers })
  expect((await cabinets.json()).data).toHaveLength(1)
  const items = await page.request.get(`${API_BASE}/api/v1/catalog/items?page_size=1`, { headers })
  expect((await items.json()).total).toBeGreaterThan(100)

  // Verify the specific skipped step on the server and again after a reload.
  const skip = card.getByRole('button', { name: /^(omitir|skip)$/i })
  const before = await skip.count()
  const saved = page.waitForResponse(r => r.url().endsWith(onboarding) && r.request().method() === 'PATCH', coldStart)
  await skip.first().click()
  const result = await saved
  expect(result.ok()).toBe(true)
  expect((await result.json()).data.skipped['clinic-info-incomplete']).toBeTruthy()
  await expect(skip).toHaveCount(before - 1, coldStart)
  const reloaded = page.waitForResponse(r => r.url().endsWith(clinics) && r.ok(), coldStart)
  await page.reload(coldStart)
  const clinic = (await (await reloaded).json()).data[0]
  expect(clinic.settings.onboarding.skipped['clinic-info-incomplete']).toBeTruthy()
  await expect(skip).toHaveCount(before - 1, coldStart)
})
