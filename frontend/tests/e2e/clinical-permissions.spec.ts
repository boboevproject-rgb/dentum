import { expect, login, test } from './_fixtures'

const api = process.env.E2E_API_BASE || 'http://localhost:8000'

test('staff can read a dentist’s note and plan but cannot edit them through direct links', async ({ page, browser, baseURL }) => {
  test.setTimeout(210_000)
  await login(page, 'dentist')
  const csrf = (await page.context().cookies()).find(cookie => cookie.name === 'dp_csrf')
  const headers = { 'X-CSRF-Token': csrf?.value ?? '' }
  const lastName = `ReadOnly${Date.now()}`
  const created = await page.request.post(`${api}/api/v1/patients`, {
    headers, data: { first_name: 'QA', last_name: lastName, do_not_contact: true }
  })
  expect(created.status()).toBe(201)
  const patientId = (await created.json()).data.id
  const text = `Clinical history ${lastName}`
  const note = await page.request.post(`${api}/api/v1/clinical_notes/notes`, {
    headers, data: { owner_type: 'patient', owner_id: patientId, note_type: 'diagnosis', body: text }
  })
  expect(note.status()).toBe(201)
  const title = `Plan ${lastName}`
  const plan = await page.request.post(`${api}/api/v1/treatment_plan/treatment-plans`, {
    headers, data: { patient_id: patientId, title }
  })
  expect(plan.status()).toBe(201)
  const planPath = `/treatment-plans/${(await plan.json()).data.id}`
  await page.goto(planPath)
  await expect(page.locator('.plan-header-title h2')).toHaveText(title)
  await expect(page.getByRole('button', { name: 'Edit', exact: true }).first()).toBeVisible()

  for (const role of ['receptionist', 'assistant'] as const) {
    const viewer = await browser.newPage({ baseURL })
    const errors: string[] = []
    viewer.on('pageerror', error => errors.push(error.message))
    viewer.on('response', (r) => {
      if (r.status() >= 400 && r.url().includes('/api/v1/')) errors.push(new URL(r.url()).pathname)
    })
    try {
      await login(viewer, role)
      await viewer.goto(`/patients/${patientId}?tab=summary&action=newNote`)
      await expect(viewer.getByText(text, { exact: false }).first()).toBeVisible()
      await expect(viewer.locator('.note-composer')).toHaveCount(0)
      await expect(viewer.getByRole('button', { name: 'Administrative note', exact: true })).toHaveCount(0)

      await viewer.goto(`/patients/${patientId}?tab=clinical&clinicalMode=plans&action=createPlan`)
      await expect(viewer.getByText(title, { exact: true }).first()).toBeVisible()
      await expect(viewer.getByRole('dialog')).toHaveCount(0)
      await expect(viewer.getByRole('button', { name: 'Create treatment plan' })).toHaveCount(0)

      await viewer.goto(planPath)
      await expect(viewer.locator('.plan-header-title h2')).toHaveText(title)
      for (const width of [1440, 375]) {
        await viewer.setViewportSize({ width, height: 850 })
        await expect(viewer.locator('.note-composer')).toHaveCount(0)
        await expect(viewer.getByRole('button', { name: /^(Edit|Delete|Confirm plan|Generate budget)$/i })).toHaveCount(0)
      }
      await viewer.goto('/treatment-plans/new')
      await expect(viewer.getByText('Access denied', { exact: true })).toBeVisible()
      await expect(viewer.locator('main form')).toHaveCount(0)
      expect(errors).toEqual([])
    } finally {
      await viewer.close()
    }
  }
})
