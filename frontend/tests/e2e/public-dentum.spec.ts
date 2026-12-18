import { expect, test } from '@playwright/test'

test.beforeEach(async ({ context, baseURL }) => {
  await context.addCookies([{ name: 'dentalpin_locale', value: 'ru', url: baseURL! }])
})

test('public visit example advances through each role without writing to a clinic', async ({ page }) => {
  const mutations: string[] = []
  await page.route('**/api/v1/**', async (route) => {
    if (['GET', 'HEAD', 'OPTIONS'].includes(route.request().method())) return route.continue()
    mutations.push(route.request().method())
    return route.abort()
  })
  await page.goto('/', { waitUntil: 'networkidle' })
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Вся клиника')
  await page.getByRole('link', { name: 'Как это работает' }).click()
  const preview = page.locator('#preview')
  for (const [role, status, action] of [
    ['Регистратор', 'Подтверждён', 'Отметить приход'],
    ['Ассистент', 'В зале ожидания', 'Пригласить в кресло'],
    ['Стоматолог', 'В кресле', 'Завершить приём']
  ] as const) {
    await expect(page.getByRole('button', { name: new RegExp(role), pressed: true })).toBeVisible()
    await expect(preview).toContainText(status)
    await preview.getByRole('button', { name: action }).click()
  }
  await expect(preview).toContainText('Завершён')
  await preview.getByRole('button', { name: 'Повторить пример' }).click()
  await expect(preview).toContainText('Подтверждён')
  await page.getByRole('button', { name: /Стоматолог/ }).click()
  await expect(preview).toContainText('В кресле')
  expect(mutations).toEqual([])
})

test('language survives sign-in navigation, reload and mobile back link', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await page.goto('/', { waitUntil: 'networkidle' })
  await page.getByRole('button', { name: 'Switch to English' }).click()
  await page.getByRole('link', { name: 'Sign in', exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Sign in')
  await page.getByRole('button', { name: 'Переключить на русский' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Вход')
  await page.reload({ waitUntil: 'networkidle' })
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Вход')
  await page.getByRole('link', { name: 'На главную' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Вся клиника')
  await expect(page.locator('body')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('sign-in validates locally and classifies server failures without clearing inputs', async ({ page }) => {
  let requests = 0
  await page.route('**/api/v1/auth/login', async (route) => {
    requests++
    return route.fulfill({ status: requests === 1 ? 401 : 503, json: {} })
  })
  await page.goto('/login', { waitUntil: 'networkidle' })
  const submit = page.getByRole('button', { name: 'Войти' })
  const email = page.getByLabel('Электронная почта')
  const password = page.locator('input[name="password"]')
  await submit.click()
  await expect(email).toBeFocused()
  await expect(password).toHaveAttribute('aria-invalid', 'true')
  await email.fill('invalid')
  await password.fill('example')
  await submit.click()
  await expect(page.locator('#email-error')).toBeVisible()
  expect(requests).toBe(0)
  await email.fill('sample@example.com')
  await page.getByRole('button', { name: 'Показать пароль' }).click()
  await expect(password).toHaveAttribute('type', 'text')
  await submit.click()
  await expect(password).toHaveAttribute('type', 'password')
  await expect(page.getByRole('alert')).toContainText('Неверный')
  await submit.click()
  await expect(page.getByRole('alert')).toContainText('Сервер недоступен')
  await expect(email).toHaveValue('sample@example.com')
  await expect(password).toHaveValue('example')
  expect(requests).toBe(2)
})
