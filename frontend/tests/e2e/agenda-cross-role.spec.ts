import type { Page } from '@playwright/test'
import { login, expect, test } from './_fixtures'

const api = process.env.E2E_API_BASE || 'http://localhost:8000'

async function profile(page: Page) {
  const res = await page.request.get(`${api}/api/v1/auth/me`)
  expect(res.ok()).toBeTruthy()
  const { data } = await res.json()
  return {
    name: `${data.user.first_name} ${data.user.last_name}`,
    id: data.user.id as string
  }
}

// Use contact-free synthetic patients so the tests cannot send a real
// confirmation or modify a visit belonging to another scenario.
async function syntheticPatient(page: Page) {
  const token = (await page.context().cookies()).find(c => c.name === 'dp_csrf')
  const headers = { 'X-CSRF-Token': token?.value ?? '' }
  const lastName = `Workflow${Date.now()}`
  const created = await page.request.post(`${api}/api/v1/patients`, {
    headers,
    data: { first_name: 'E2E', last_name: lastName, do_not_contact: true }
  })
  expect(created.ok(), created.ok() ? undefined : await created.text()).toBeTruthy()
  return { patientId: (await created.json()).data.id as string, lastName, headers }
}

async function selectOption(page: Page, field: string, name: string) {
  await page.getByTestId(`agenda-${field}`).click()
  await page.getByRole('option', { name, exact: true }).first().click()
}

test('reception books and confirms, assistant checks in, dentist starts and completes', async ({ page, browser, baseURL }) => {
  test.setTimeout(180_000)
  const reception = page
  const assistant = await browser.newPage({ baseURL, viewport: { width: 390, height: 844 } })
  const dentist = await browser.newPage({ baseURL })
  const errors: string[] = []
  for (const actor of [reception, assistant, dentist]) {
    actor.on('pageerror', err => errors.push(err.message))
    actor.on('response', (res) => {
      if (res.status() >= 400 && res.url().includes('/api/v1/agenda/')) {
        errors.push(`${res.request().method()} ${new URL(res.url()).pathname}: ${res.status()}`)
      }
    })
  }
  try {
    await login(reception, 'receptionist')
    await login(assistant, 'assistant')
    await login(dentist, 'dentist')
    const staff = await profile(assistant)
    const doctor = await profile(dentist)
    const clinics = await reception.request.get(`${api}/api/v1/auth/clinics`)
    expect(clinics.ok()).toBeTruthy()
    const clinic = (await clinics.json()).data[0] as {
      timezone: string
      cabinets: { name: string, is_active: boolean }[]
      settings: { slot_duration_min?: number }
    }
    const room = clinic.cabinets.find(c => c.is_active !== false)
    expect(room, 'The seeded clinic needs one active cabinet').toBeDefined()
    const date = new Intl.DateTimeFormat('sv-SE', { timeZone: clinic.timezone }).format(new Date())

    const { patientId, lastName } = await syntheticPatient(reception)
    const day = await reception.request.get(`${api}/api/v1/agenda/appointments`, {
      params: { start_date: `${date}T00:00:00`, end_date: `${date}T23:59:59`, page_size: 500 }
    })
    expect(day.ok()).toBeTruthy()
    const visits: { status: string, start_time: string, end_time: string, professional_id: string, cabinet: string | null }[] = (await day.json()).data
    const step = clinic.settings.slot_duration_min || 15
    const clock = (min: number) => `${String(Math.floor(min / 60)).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`
    const start = Array.from({ length: Math.floor(21 * 60 / step) }, (_, i) => i * step)
      .filter(m => m >= 8 * 60)
      .find(m => !visits.some(v => v.status !== 'cancelled' && (v.professional_id === doctor.id || v.cabinet === room!.name)
        && v.start_time.slice(0, 16) < `${date}T${clock(m + step)}`
        && v.end_time.slice(0, 16) > `${date}T${clock(m)}`))
    expect(start, 'No unoccupied full slot in the demo schedule').toBeDefined()
    const startTime = clock(start!)
    // The demo clinic can be closed on weekends. Accept the booking override.
    reception.on('dialog', dialog => dialog.accept())
    await reception.goto(`/appointments?new=1&patient_id=${patientId}&date=${date}`)
    const modal = reception.getByRole('dialog')
    await expect(modal.getByText(lastName, { exact: false })).toBeVisible({ timeout: 20_000 })
    await selectOption(reception, 'professional', doctor.name)
    await selectOption(reception, 'assistant', staff.name)
    await selectOption(reception, 'room', room!.name)
    await selectOption(reception, 'start', startTime)
    const booking = reception.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/agenda/appointments'))
    await reception.getByTestId('agenda-save').click()
    const response = await booking
    expect(response.status(), response.ok() ? undefined : await response.text()).toBe(201)
    const visit = (await response.json()).data
    expect(visit).toMatchObject({ patient_id: patientId, professional_id: doctor.id, assistant_id: staff.id, status: 'scheduled' })
    expect(visit.start_time.slice(0, 16)).toBe(`${date}T${startTime}`)
    const row = `agenda-visit-${visit.id}`
    await reception.getByTestId(row).getByTestId('agenda-actions').click()
    await reception.getByRole('menuitem', { name: /Mark as confirmed|Отметить подтверждённым/ }).click()
    await expect(reception.getByTestId(row)).toContainText(/Confirmed|Подтверждён/)

    await assistant.goto('/appointments')
    const mobileVisit = assistant.getByTestId(row)
    await expect(mobileVisit).toContainText(lastName, { timeout: 15_000 })
    await mobileVisit.getByTestId('agenda-checked_in').click()
    await expect(mobileVisit).toContainText(/In waiting room|В зале ожидания/)
    expect(await assistant.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)

    await dentist.goto(`/appointments?date=${date}&highlight=${visit.id}&open=1`)
    const details = dentist.getByRole('dialog').filter({ hasText: lastName })
    await expect(details).toBeVisible({ timeout: 15_000 })
    await details.getByTestId('agenda-in_treatment').click()
    await expect(dentist.getByTestId(row)).toContainText(/In chair|В кресле/)
    await dentist.getByTestId(row).getByTestId('agenda-completed').click()
    await expect(dentist.getByTestId(row)).toContainText(/Completed|Завершён/)

    await reception.goto('/')
    const worklist = reception.getByTestId('visit-worklist')
    await expect(worklist.locator('li').first()).toBeVisible({ timeout: 15_000 })
    const more = worklist.getByRole('button', { name: /^\+/ })
    while (await more.isVisible()) await more.click()
    await expect(worklist.locator('li').filter({ hasText: lastName })).toContainText(/Completed|Завершён/)
    expect(errors).toEqual([])
  } finally {
    await assistant.close()
    await dentist.close()
  }
})

test('reschedule preserves exact duration, cancellation requires confirmation and locks the visit', async ({ page }) => {
  test.setTimeout(90_000)
  await login(page, 'receptionist')
  const { patientId, lastName, headers } = await syntheticPatient(page)
  const professionals = await page.request.get(`${api}/api/v1/auth/professionals`)
  expect(professionals.ok()).toBeTruthy()
  const doctor = (await professionals.json()).data[0]
  expect(doctor, 'The seeded clinic needs one active professional').toBeDefined()
  const day = new Date()
  day.setUTCDate(day.getUTCDate() + 180)
  const date = day.toISOString().slice(0, 10)
  const created = await page.request.post(`${api}/api/v1/agenda/appointments`, {
    headers,
    data: {
      patient_id: patientId,
      professional_id: doctor.id,
      start_time: `${date}T10:05:00`,
      end_time: `${date}T10:30:00`
    }
  })
  expect(created.status(), created.ok() ? undefined : await created.text()).toBe(201)
  const id = (await created.json()).data.id
  const path = `/agenda/appointments/${id}`
  const row = page.getByTestId(`agenda-visit-${id}`)
  const edit = /Edit appointment|Изменить запись/
  const cancel = /Cancel appointment|Отменить приём/
  const dialog = page.getByRole('dialog')
  page.on('dialog', message => message.accept()) // clinic closed or outside regular hours
  await page.goto(`/appointments?date=${date}&highlight=${id}&open=1`)
  await expect(dialog).toContainText(lastName, { timeout: 20_000 })
  await dialog.getByRole('button', { name: edit }).click()
  await expect(dialog).toContainText('10:30')
  await selectOption(page, 'start', '11:00')
  await expect(dialog).toContainText('11:25')
  const update = page.waitForResponse(r => r.request().method() === 'PUT' && r.url().endsWith(path))
  await dialog.getByTestId('agenda-save').click()
  const saved = await update
  expect(saved.ok(), saved.ok() ? undefined : await saved.text()).toBeTruthy()
  expect(saved.request().postDataJSON()).toEqual({ start_time: `${date}T11:00:00`, end_time: `${date}T11:25:00` })
  await expect(row).toContainText('11:25')

  async function askToCancel() {
    await row.getByTestId('agenda-actions').click()
    await page.getByRole('menuitem', { name: cancel }).click()
    await expect(dialog).toContainText(lastName)
  }
  await askToCancel()
  await dialog.getByRole('button', { name: /^(Cancel|Отмена)$/ }).click()
  await expect(row).toContainText(/Scheduled|Запланирован/)
  await askToCancel()
  await dialog.getByRole('button', { name: cancel }).click()
  await expect(row).toContainText(/Cancelled|Отменён/)
  await page.reload()
  await expect(row).toContainText(/Cancelled|Отменён/, { timeout: 15_000 })
  await expect(row.getByTestId('agenda-actions')).toHaveCount(0)
  await row.getByText(lastName, { exact: false }).click()
  await expect(dialog).toContainText(lastName)
  await expect(dialog.getByRole('button', { name: edit })).toHaveCount(0)
})
