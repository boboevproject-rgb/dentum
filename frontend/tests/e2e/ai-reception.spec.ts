import { test, expect } from './_fixtures'

const path = '/settings/ai-reception'
const api = '/api/v1/agenda/reception/'
const wait = { timeout: 20_000 }

test.describe('AI reception settings', () => {
  test.use({ role: 'admin' })

  test('admin can configure channels, validate credentials and preview a handoff', async ({ loggedIn: page }) => {
    test.setTimeout(100_000)
    const errors: string[] = []
    page.on('pageerror', e => errors.push(e.name))
    await page.goto('/settings/integrations')
    await page.locator('a[href="' + path + '"]').first().click()
    await expect(page.getByRole('heading', { name: 'AI receptionist', level: 1 })).toBeVisible(wait)
    const channels = page.getByTestId('reception-channels')
    await channels.click()
    for (const channel of ['whatsapp', 'instagram', 'voice']) {
      const section = page.getByTestId('channel-' + channel)
      await section.getByRole('button').first().click()
      await expect(section.getByLabel('Webhook URL', { exact: true })).toHaveValue(/\/reception\/hooks\//)
      await expect(section.locator('input[type="password"]').first()).toBeVisible()
      for (const input of await section.locator('input[type="password"]').all()) {
        await expect(input).toHaveValue('')
      }
    }

    await page.getByTestId('reception-assistant').click()
    const ai = page.getByTestId('enable-openai')
    await expect(ai).toHaveAttribute('aria-checked', 'false')
    await ai.click()
    // A blank key must stop the request before it could enable any provider.
    const writes: string[] = []
    page.on('request', (r) => {
      if (r.method() === 'PUT' && r.url().includes(api)) writes.push(r.url())
    })
    await page.getByTestId('reception-save').click()
    await expect(page.getByText('Enter an OpenAI model and API key.')).toBeVisible()
    expect(writes).toEqual([])
    await page.getByRole('button', { name: 'Cancel', exact: true }).click()
    await expect(ai).toHaveAttribute('aria-checked', 'false')

    await page.setViewportSize({ width: 375, height: 844 })
    const transcription = page.getByTestId('enable-transcription')
    await expect(transcription).toHaveAttribute('aria-checked', 'false')
    await transcription.click()
    await expect(ai).toHaveAttribute('aria-checked', 'false')
    await expect(page.getByLabel('OpenAI model', { exact: true })).toHaveCount(0)
    await page.getByTestId('reception-save').click()
    await expect(page.getByText('Enter an OpenAI API key to transcribe voice messages.')).toBeVisible()
    expect(writes).toEqual([])
    const key = page.getByLabel('OpenAI API key', { exact: true })
    await key.fill('example-only')
    await ai.click()
    await expect(key).toHaveCount(1)
    await expect(key).toHaveValue('example-only')
    await expect(page.getByLabel('OpenAI model', { exact: true })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    await page.getByRole('button', { name: 'Cancel', exact: true }).click()
    await expect(transcription).toHaveAttribute('aria-checked', 'false')
    await expect(key).toHaveCount(0)
    await page.getByTestId('reception-preview').first().click()
    const preview = page.locator('section[data-testid="reception-preview"]')
    await preview.getByRole('button', { name: 'Connect me with staff' }).click()
    await expect(preview.getByText(/No live request was created/)).toBeVisible(wait)
    await preview.getByRole('button', { name: 'Start again', exact: true }).last().click()
    await expect(preview.getByRole('button', { name: 'Connect me with staff' })).toBeVisible()
    await page.getByTestId('reception-staff').click()
    await expect(page.getByRole('heading', { name: 'Requests for staff' })).toBeVisible()
    await page.getByTestId('reception-channels').click()
    await page.getByTestId('channel-instagram').getByRole('button').first().click()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    expect(errors).toEqual([])
  })
})

for (const role of ['dentist', 'assistant', 'receptionist'] as const) {
  test.describe(`AI reception — ${role}`, () => {
    test.use({ role })
    test('cannot reach configuration or private requests via the direct URL', async ({ loggedIn: page }) => {
      const requests: string[] = []
      page.on('request', (r) => {
        if (r.url().includes(api)) requests.push(r.url())
      })
      await page.goto(path)
      await expect(page.getByText('You don\'t have access to this section')).toBeVisible(wait)
      await expect(page.getByTestId('auto-enable')).toHaveCount(0)
      await expect(page.getByTestId('enable-transcription')).toHaveCount(0)
      expect(requests).toEqual([])
    })
  })
}
