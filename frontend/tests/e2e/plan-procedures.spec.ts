import { expect, test } from './_fixtures'

const api = process.env.E2E_API_BASE || 'http://localhost:8000'

test.use({ role: 'dentist' })

test('plan procedures use a dialog for tooth, surfaces, bridge and global selections', async ({ loggedIn: page }) => {
  test.setTimeout(210_000)
  const csrf = (await page.context().cookies()).find(cookie => cookie.name === 'dp_csrf')
  const headers = { 'X-CSRF-Token': csrf?.value ?? '' }
  const created = await page.request.post(api + '/api/v1/patients', {
    headers,
    data: { first_name: 'Test', last_name: 'Procedure' + Date.now(), do_not_contact: true }
  })
  expect(created.ok()).toBe(true)
  const patient = (await created.json()).data.id
  const plans = '/api/v1/treatment_plan/treatment-plans'
  const createdPlan = await page.request.post(api + plans, {
    headers, data: { patient_id: patient, title: 'Test procedure dialog' }
  })
  expect(createdPlan.ok()).toBe(true)
  const id = (await createdPlan.json()).data.id
  const itemPath = plans + '/' + id + '/items'
  const chart = page.locator('.odontogram-chart')
  const open = chart.getByTestId('open-plan-procedures')
  const tooth = (n: number) => chart.locator('.tooth-dual-view-wrapper[aria-label$="(' + n + ')"]')
  const dialog = page.getByRole('dialog')
  const picker = dialog.filter({ has: page.locator('.treatment-bar') })
  const next = picker.getByTestId('plan-procedure-next')
  const select = (type: string) => picker.locator('.treatment-btn[data-treatment="' + type + '"]').first().click()
  const saves: string[] = []
  page.on('request', (request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === itemPath) saves.push(itemPath)
  })
  async function save(click: () => Promise<void>, expected: object) {
    const [response] = await Promise.all([
      page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === itemPath),
      click()
    ])
    expect(response.ok(), response.ok() ? undefined : await response.text()).toBe(true)
    expect(response.request().postDataJSON().create_treatment).toMatchObject({ status: 'planned', ...expected })
    await expect(dialog).toBeHidden()
    await expect(open).toBeEnabled()
  }

  await page.goto('/treatment-plans/' + id, { timeout: 60_000 })
  await expect(open).toBeEnabled({ timeout: 25_000 })
  await expect(chart.locator('.treatment-bar')).toHaveCount(0)
  await tooth(22).click()
  await expect(picker).toContainText('Tooth 22')
  await expect(next).toBeDisabled()
  await select('crown')
  await picker.getByTestId('plan-procedure-cancel').click()
  await expect(dialog).toBeHidden()
  await tooth(23).click()
  await expect(next).toBeDisabled()
  await select('filling_composite')
  await next.click()
  const surfaceDialog = dialog.filter({ has: page.locator('.surface-selector') })
  await surfaceDialog.locator('.surface-btn').first().click()
  expect(saves).toHaveLength(0)
  await save(() => surfaceDialog.getByRole('button', { name: 'Confirm' }).click(), {
    scope: 'tooth', tooth_numbers: [23], surfaces: ['M']
  })

  await open.click()
  await select('crown')
  await next.click()
  await expect(chart.getByTestId('plan-select-teeth')).toBeVisible()
  await save(() => tooth(25).click(), { scope: 'tooth', tooth_numbers: [25] })

  await tooth(11).click()
  await select('bridge')
  await next.click()
  await tooth(13).click()
  await save(() => dialog.getByRole('button', { name: 'Confirm' }).click(), {
    scope: 'multi_tooth',
    teeth: [{ tooth_number: 11, role: 'pillar' }, { tooth_number: 12, role: 'pontic' }, { tooth_number: 13, role: 'pillar' }]
  })

  await page.setViewportSize({ width: 375, height: 812 })
  await open.click()
  await picker.getByRole('button', { name: 'Whole mouth', exact: true }).click()
  await picker.getByRole('button', { name: 'Occlusal splint', exact: true }).click()
  await expect(next).toBeDisabled()
  await picker.getByRole('button', { name: 'Upper arch', exact: true }).click()
  await save(() => next.click(), { scope: 'global_arch', arch: 'upper' })
  expect(saves).toHaveLength(4)
})
