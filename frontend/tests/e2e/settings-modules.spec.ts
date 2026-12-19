import { test, expect } from './_fixtures'

/**
 * Smoke for the admin module manager at /settings/modules.
 * - Admin can reach the page and see the module list.
 * - Non-admin cannot (page shows a forbidden message).
 */

test.describe('admin sees module manager', () => {
  test.use({ role: 'admin' })

  test('admin loads /settings/modules and sees module cards', async ({ loggedIn }) => {
    const initial = await loggedIn.goto('/settings/modules')
    expect(initial?.ok()).toBe(true)
    // A search box in the server HTML would be replaced by the loading
    // skeleton on mount, dropping searches typed on a cold page.
    const html = await initial!.text()
    expect(/<input\b[^>]*placeholder="(?:search modules|buscar módulos)/i.test(html)).toBe(false)

    // Page title (ES or EN, depending on user locale).
    await expect(
      loggedIn.getByRole('heading', { level: 1, name: /módulos|modules/i })
    ).toBeVisible()

    // Search for "patients" — modules are alphabetical and there are
    // ~50 of them, so patients lands on page 2 at PAGE_SIZE = 20.
    const search = loggedIn.getByPlaceholder(/buscar módulos|search modules/i)
    await search.fill('patients')

    // At least one of the core modules must be listed — they are always
    // discovered, so this is a deterministic smoke check.
    await expect(
      loggedIn.getByRole('heading', { level: 3, name: /^patients$/ })
    ).toBeVisible()
    await expect(search).toHaveValue('patients')
  })
})

test.describe('hygienist cannot reach module manager', () => {
  test.use({ role: 'hygienist' })

  test('hygienist sees forbidden message, no module cards', async ({ loggedIn }) => {
    await loggedIn.goto('/settings/modules')

    // No module cards rendered.
    await expect(
      loggedIn.getByRole('heading', { level: 3, name: /^patients$/ })
    ).toHaveCount(0)

    // The page renders a forbidden fallback.
    await expect(
      loggedIn.getByText(/acceso denegado|access denied/i)
    ).toBeVisible()
  })
})
