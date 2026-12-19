import { test, expect, ROLES } from './_fixtures'

// This scenario intentionally uses the actual sign-in form and the same
// browser for successive roles. Direct cookie injection would hide stale
// client-side sessions on a shared workstation.
test('a shared workstation follows the active role and resolves the right patient', async ({ page, baseURL }) => {
  test.setTimeout(120000)
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('response', (response) => {
    if (response.url().includes('/api/v1/') && response.status() >= 400) {
      errors.push(`${response.status()} ${new URL(response.url()).pathname}`)
    }
  })
  await page.context().addCookies([{ name: 'dentalpin_locale', value: 'ru', url: baseURL! }])
  await page.goto('/login', { waitUntil: 'networkidle' })
  for (const [role, title] of [
    ['dentist', 'Приёмы врача'],
    ['receptionist', 'Регистратура'],
    ['assistant', 'Рабочий день ассистента']
  ] as const) {
    await page.locator('#email').fill(ROLES[role])
    await page.locator('#password').fill('demo1234')
    await page.locator('form button[type=submit]').click()
    await expect(page.getByRole('heading', { level: 1 })).toContainText(title)
    const visits = page.getByTestId('visit-worklist')
    await expect(visits).toHaveAttribute('aria-busy', 'false')
    await expect(visits.getByRole('button', { name: 'Мои приёмы' })).toHaveCount(role === 'receptionist' ? 0 : 1)
    for (const width of [1440, 768, 375, 844]) {
      await page.setViewportSize({ width, height: width === 844 ? 390 : 820 })
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    }
    await page.setViewportSize({ width: 375, height: 820 })
    if (role === 'dentist') {
      const patients = await page.request.get(`${process.env.E2E_API_BASE || 'http://localhost:8000'}/api/v1/patients?page_size=1`)
      const patient = (await patients.json()).data[0]
      await expect(page.getByTestId('workspace-search')).toBeVisible()
      await page.keyboard.press('Control+k')
      await expect(page.getByRole('dialog')).toHaveCount(1)
      const dialog = page.getByRole('dialog')
      await dialog.getByRole('combobox').fill(patient.last_name)
      const row = dialog.getByRole('option').filter({ hasText: patient.last_name }).first()
      await expect(row).toBeVisible()
      await row.click()
      await expect(page).toHaveURL(new RegExp('/patients/' + patient.id))
      await expect(page.locator('.patient-sticky-header h1')).toContainText(patient.last_name)
    }
    await page.getByRole('button', { name: 'Мой профиль' }).click()
    await page.getByRole('button', { name: 'Выйти', exact: true }).click()
    await page.waitForURL(/\/login$/)
    await page.waitForLoadState('networkidle')
    await expect(page.getByTestId('visit-worklist')).toHaveCount(0)
    expect((await page.context().cookies()).some(c => c.name === 'dp_access')).toBe(false)
  }
  expect(errors).toEqual([])
})

test('a failed clinic lookup can be retried without reloading or assuming a timezone', async ({ page, baseURL }) => {
  const api = process.env.E2E_API_BASE || 'http://localhost:8000'
  await page.context().addCookies([{ name: 'dentalpin_locale', value: 'en', url: baseURL! }])
  const response = await page.request.post(`${api}/api/v1/auth/login`, {
    form: { username: ROLES.dentist, password: 'demo1234' }
  })
  expect(response.ok()).toBe(true)
  let online = false
  await page.route('**/api/v1/auth/clinics', route => online
    ? route.continue()
    : route.fulfill({ status: 503, json: {} }))
  await page.goto('/')
  const list = page.getByTestId('visit-worklist')
  const retry = list.getByRole('button', { name: 'Retry' })
  await expect(retry).toBeVisible()
  online = true
  const loaded = page.waitForResponse(r => r.url().includes('/agenda/appointments?') && r.ok())
  await retry.click()
  await loaded
  await expect(list).toHaveAttribute('aria-busy', 'false')
  await expect(retry).toHaveCount(0)
})

test('direct loads show the clinic day across midnight without requesting the browser day', async ({ page, baseURL }) => {
  const api = process.env.E2E_API_BASE || 'http://localhost:8000'
  const mismatches: string[] = []
  page.on('console', (message) => {
    if (/hydration.*mismatch/i.test(message.text())) mismatches.push(message.text())
  })
  await page.context().addCookies([{ name: 'dentalpin_locale', value: 'en', url: baseURL! }])
  const auth = await page.request.post(`${api}/api/v1/auth/login`, {
    form: { username: ROLES.dentist, password: 'demo1234' }
  })
  expect(auth.ok()).toBe(true)
  await page.clock.setFixedTime(new Date('2026-01-02T22:30:00Z'))
  await page.route('**/api/v1/auth/clinics', async (route) => {
    const response = await route.fetch()
    const clinics = await response.json()
    clinics.data[0].timezone = 'Asia/Dushanbe'
    await route.fulfill({ response, json: clinics })
  })
  await page.goto('/')
  await expect(page.locator('main h1 + p').first()).toContainText('Saturday')
  const dates: string[] = []
  page.on('request', (r) => {
    const url = new URL(r.url())
    const day = url.searchParams.get('start_date')
    if (url.pathname === '/api/v1/agenda/appointments' && day) dates.push(day.slice(0, 10))
  })
  await page.goto('/appointments')
  await expect.poll(() => dates.length).toBeGreaterThan(0)
  expect([...new Set(dates)]).toEqual(['2026-01-03'])
  expect(mismatches).toEqual([])
})
