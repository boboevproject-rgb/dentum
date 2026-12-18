import type { Page } from '@playwright/test'
import { expect, test } from './_fixtures'

const api = process.env.E2E_API_BASE || 'http://localhost:8000'

async function seededPatient(page: Page) {
  const response = await page.request.get(`${api}/api/v1/patients?page_size=1`)
  expect(response.ok()).toBe(true)
  const patients = await response.json() as { data: { id: string }[] }
  return patients.data[0]!.id
}

test.describe('Front desk', () => {
  test.use({ role: 'receptionist' })
  test('checks the form, opens the new patient and carries them into booking', async ({ loggedIn: page }) => {
    test.setTimeout(120_000)
    const forbidden: string[] = []
    page.on('response', (response) => {
      if (response.status() === 403 && response.url().includes('/api/v1/')) forbidden.push(response.url())
    })
    await page.goto('/patients?new=1', { timeout: 60000 })
    const dialog = page.getByRole('dialog')
    const save = dialog.getByRole('button', { name: 'Save', exact: true })
    await dialog.getByPlaceholder('First name', { exact: true }).fill('    ')
    const surname = 'Chairside' + Date.now()
    await dialog.getByPlaceholder('Last name', { exact: true }).fill(surname)
    await expect(save).toBeDisabled()
    await dialog.getByPlaceholder('First name', { exact: true }).fill('Test')
    const email = dialog.locator('input[type=email]')
    await email.fill('invalid')
    await save.click()
    await expect(email).toBeFocused()
    await email.clear()
    await save.click()
    await expect(page.locator('.patient-sticky-header h1')).toContainText(surname, { timeout: 20000 })
    await expect(page.getByRole('tab', { name: 'Summary', exact: true })).toHaveAttribute('aria-selected', 'true')
    await page.getByRole('tab', { name: 'Clinical', exact: true }).click()
    await expect(page.locator('[data-clinical-mode="plans"]')).toHaveAttribute('aria-selected', 'true')
    await expect(page.locator('[data-clinical-mode="diagnosis"]')).toHaveCount(0)
    await page.locator('.patient-sticky-header').getByRole('button', { name: 'Schedule appointment' }).click()
    await expect(page.getByRole('dialog')).toContainText(surname, { timeout: 20000 })
    expect(forbidden).toEqual([])
  })
})

test.describe('Dentist', () => {
  test.use({ role: 'dentist' })
  test('saves a new diagnosis and shows the same tooth and surface after reload and in history', async ({ loggedIn: page }) => {
    test.setTimeout(180_000)
    // Only write to this test's contact-free patient in the seeded demo clinic.
    const csrf = (await page.context().cookies()).find(cookie => cookie.name === 'dp_csrf')
    const surname = 'Chart' + Date.now()
    const created = await page.request.post(`${api}/api/v1/patients`, {
      headers: { 'X-CSRF-Token': csrf?.value ?? '' },
      data: { first_name: 'E2E', last_name: surname, do_not_contact: true }
    })
    expect(created.ok(), created.ok() ? undefined : await created.text()).toBeTruthy()
    const { id: patient, clinic_id: clinicId } = (await created.json()).data
    const clinics = await page.request.get(`${api}/api/v1/auth/clinics`)
    expect(clinics.ok()).toBeTruthy()
    const memberships = (await clinics.json()).data as { id: string, timezone: string }[]
    const clinic = memberships.find(row => row.id === clinicId)
    expect(clinic?.timezone).toBeTruthy()
    const patientPath = `/api/v1/odontogram/patients/${patient}`
    await page.goto(`/patients/${patient}`, { timeout: 60_000 })
    await expect(page.locator('.patient-sticky-header h1')).toContainText(surname, { timeout: 20_000 })

    const chart = page.locator('.odontogram-chart')
    await expect(chart.locator('.odontogram-grid')).toBeVisible({ timeout: 20_000 })
    await chart.locator('.tooth-dual-view-wrapper[aria-label$="(11)"]').click()
    const diagnosis = page.getByRole('dialog').filter({
      hasText: /tooth 11/i,
      has: page.locator('.surface-selector')
    })
    await diagnosis.locator('.treatment-btn.is-surface').first().click({ timeout: 20_000 })
    await diagnosis.getByTestId('diagnosis-next').click()
    await diagnosis.getByTestId('lateral-surface-v').click()
    await expect(diagnosis.locator('.surface-btn.selected .surface-letter')).toHaveText('V')

    const [saved] = await Promise.all([
      page.waitForResponse(response =>
        response.request().method() === 'POST' && new URL(response.url()).pathname === `${patientPath}/treatments`
      ),
      diagnosis.getByRole('button', { name: 'Confirm', exact: true }).click()
    ])
    expect(saved.status(), saved.ok() ? undefined : await saved.text()).toBe(201)
    const { data: treatment } = await saved.json()
    const tooth = { tooth_number: 11, surfaces: ['V'] }
    expect(treatment).toMatchObject({ patient_id: patient, scope: 'tooth', status: 'performed', teeth: [tooth] })
    await expect(diagnosis).toBeHidden()

    // Reload instead of trusting the in-memory entry added by the save.
    const [list] = await Promise.all([
      page.waitForResponse((response) => {
        return response.request().method() === 'GET' && new URL(response.url()).pathname === `${patientPath}/treatments`
      }, { timeout: 75_000 }),
      page.reload({ timeout: 60_000 })
    ])
    expect(list.ok()).toBeTruthy()
    const expected = { id: treatment.id, clinical_type: treatment.clinical_type, teeth: [tooth] }
    expect((await list.json()).data).toMatchObject([expected])
    const row = page.locator('.diagnosis-conditions-card li')
    await expect(row).toHaveCount(1, { timeout: 20_000 })
    await expect(row.getByText('11', { exact: true })).toBeVisible()
    await expect(row.getByText('(V)', { exact: true })).toBeVisible()

    const clinicDay = new Intl.DateTimeFormat('sv-SE', { timeZone: clinic!.timezone })
      .format(new Date(treatment.recorded_at))
    const [history] = await Promise.all([
      page.waitForResponse((response) => {
        const url = new URL(response.url())
        return response.request().method() === 'GET' && url.pathname === `${patientPath}/odontogram/at`
      }),
      page.locator('[data-clinical-mode="history"]').click()
    ])
    expect(new URL(history.url()).searchParams.get('date')).toBe(clinicDay)
    expect(history.ok()).toBeTruthy()
    expect((await history.json()).data.treatments).toMatchObject([expected])
    await expect(chart.locator('.odontogram-grid')).toBeVisible({ timeout: 20_000 })
    await expect(page.locator('#clinical-mode-panel li').getByText('Tooth 11 (V)', { exact: true }).first()).toBeVisible()
    await expect(chart.getByRole('button', { name: 'Tooth', exact: true })).toHaveCount(0)
  })

  test('keeps a failed diagnosis editable and returns to the original appointment', async ({ loggedIn: page }) => {
    test.setTimeout(120_000)
    const patient = await seededPatient(page)
    const back = '/appointments?date=2026-01-21'
    await page.goto(`/patients/${patient}?returnTo=${encodeURIComponent(back)}`, { timeout: 60000 })
    const chart = page.locator('.odontogram-chart')
    await expect(chart.locator('.odontogram-grid')).toBeVisible({ timeout: 20000 })
    await page.setViewportSize({ width: 375, height: 812 })
    await chart.getByRole('button', { name: 'Tooth', exact: true }).click()
    await page.getByRole('button', { name: 'Tooth 11', exact: true }).click()
    const diagnosis = page.getByRole('dialog').filter({ hasText: /tooth 11/i })
    await diagnosis.locator('.treatment-btn').first().click()
    await diagnosis.getByTestId('diagnosis-next').click()
    await diagnosis.locator('.surface-btn').first().click()
    let attempts = 0
    await page.route('**/api/v1/odontogram/patients/*/treatments', async (route) => {
      if (route.request().method() !== 'POST') return route.continue()
      attempts++
      await route.fulfill({ status: 422, json: { detail: 'Test validation failure' } })
    })
    await diagnosis.getByRole('button', { name: 'Confirm', exact: true }).click()
    await expect.poll(() => attempts).toBe(1)
    await expect(diagnosis.locator('.surface-btn.selected')).toHaveCount(1)
    await page.keyboard.press('Escape')
    await expect(diagnosis).toBeHidden()
    await page.locator('[data-clinical-mode="plans"]').click()
    await expect(page).toHaveURL(/clinicalMode=plans/)
    await page.reload({ timeout: 60000 })
    await expect(page.locator('[data-clinical-mode="plans"]')).toHaveAttribute('aria-selected', 'true')
    await page.locator('.patient-sticky-header').getByRole('button', { name: 'Back' }).click()
    await expect(page).toHaveURL(/\/appointments\?.*date=2026-01-21/)
  })
})

test.describe('Assistant', () => {
  test.use({ role: 'assistant' })
  test('can inspect the chart but cannot record a diagnosis', async ({ loggedIn: page }) => {
    test.setTimeout(120_000)
    const patient = await seededPatient(page)
    await page.goto(`/patients/${patient}?tab=clinical&clinicalMode=diagnosis`, { timeout: 60000 })
    const chart = page.locator('.odontogram-chart')
    await expect(chart.locator('.odontogram-grid')).toBeVisible({ timeout: 20000 })
    await expect(chart.locator('.tooth-dual-view-wrapper[role=button]')).toHaveCount(0)
    await expect(chart.getByRole('button', { name: 'Tooth', exact: true })).toHaveCount(0)
    await page.locator('[data-clinical-mode="appointments"]').click()
    await expect(page).toHaveURL(/clinicalMode=appointments/)
    await page.getByRole('tab', { name: 'Info', exact: true }).click()
    await expect(page.locator('#medical-snapshot-title')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Edit medical history' })).toHaveCount(0)
  })
})
