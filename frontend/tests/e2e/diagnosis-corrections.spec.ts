import { expect, test } from './_fixtures'

const api = process.env.E2E_API_BASE || 'http://localhost:8000'

test.use({ role: 'dentist' })

test('dentist reviews, corrects and explicitly removes an existing diagnosis', async ({ loggedIn: page }) => {
  test.setTimeout(150_000)
  const csrf = (await page.context().cookies()).find(cookie => cookie.name === 'dp_csrf')
  const headers = { 'X-CSRF-Token': csrf?.value ?? '' }
  const created = await page.request.post(api + '/api/v1/patients', {
    headers,
    data: { first_name: 'Test', last_name: 'Review' + Date.now(), do_not_contact: true }
  })
  expect(created.ok()).toBe(true)
  const patient = (await created.json()).data.id
  const path = '/api/v1/odontogram/patients/' + patient + '/treatments'
  const diagnosis = await page.request.post(api + path, {
    headers,
    data: {
      status: 'performed', scope: 'tooth', tooth_numbers: [22],
      clinical_type: 'caries', surfaces: ['V'], notes: 'Follow up'
    }
  })
  expect(diagnosis.ok()).toBe(true)
  const id = (await diagnosis.json()).data.id
  const endpoint = '/api/v1/odontogram/treatments/' + id
  const mutations: string[] = []
  page.on('request', (request) => {
    if ([path, endpoint].includes(new URL(request.url()).pathname) && request.method() !== 'GET') {
      mutations.push(request.method())
    }
  })
  await page.goto('/patients/' + patient + '?tab=clinical&clinicalMode=diagnosis')
  const tooth = page.locator('.odontogram-chart .tooth-dual-view-wrapper[aria-label$="(22)"]')
  await tooth.click({ timeout: 25000 })
  const dialog = page.getByRole('dialog').filter({ has: page.locator('.surface-selector') })
  await expect(dialog.getByTestId('recorded-diagnosis')).toContainText('Follow up')
  await dialog.getByTestId('edit-diagnosis').click()
  await expect(dialog.getByTestId('diagnosis-description')).toHaveValue('Follow up')
  await expect(dialog.locator('.surface-btn.selected .surface-letter')).toHaveText('V')
  await dialog.getByTestId('diagnosis-description').fill('Corrected')
  await dialog.getByRole('button', { name: 'Change diagnosis' }).click()
  await dialog.locator('.treatment-btn.is-surface').first().click()
  await dialog.getByTestId('diagnosis-next').click()
  await dialog.locator('.surface-btn.selected').click()
  await dialog.locator('.surface-btn').first().click()
  const [update] = await Promise.all([
    page.waitForResponse(r => r.request().method() === 'PUT' && new URL(r.url()).pathname === endpoint),
    dialog.getByRole('button', { name: 'Save', exact: true }).click()
  ])
  expect(update.ok()).toBe(true)
  const updated = (await update.json()).data
  expect(updated).toMatchObject({ id, notes: 'Corrected', teeth: [{ tooth_number: 22, surfaces: ['M'] }] })
  expect(updated.catalog_item_id).toBeTruthy()
  await expect(dialog).toBeHidden()
  await page.reload()
  await page.setViewportSize({ width: 375, height: 812 })
  await page.getByTestId('open-condition').click()
  await expect(dialog.getByTestId('recorded-diagnosis')).toContainText('Corrected')
  await dialog.getByTestId('remove-diagnosis').click()
  await dialog.getByTestId('cancel-diagnosis-removal').click()
  expect(mutations).toEqual(['PUT'])
  await dialog.getByTestId('remove-diagnosis').click()
  const [removed] = await Promise.all([
    page.waitForResponse(r => r.request().method() === 'DELETE' && new URL(r.url()).pathname === endpoint),
    dialog.getByTestId('confirm-diagnosis-removal').click()
  ])
  expect(removed.status()).toBe(204)
  await expect(dialog).toBeHidden()
  await expect(page.getByTestId('open-condition')).toHaveCount(0)
  expect(mutations).toEqual(['PUT', 'DELETE'])
  expect((await (await page.request.get(api + path)).json()).total).toBe(0)
})
