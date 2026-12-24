import { expect, test } from '@playwright/test'

test.beforeEach(async ({ context, baseURL }) => {
  await context.addCookies([{ name: 'dentalpin_locale', value: 'ru', url: baseURL! }])
})

test('each public URL serves localized content and search metadata without client scripts', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, javaScriptEnabled: false })
  const page = await context.newPage()
  try {
    const sitemap = await context.request.get('/sitemap.xml')
    const robots = await context.request.get('/robots.txt')
    const credit = await context.request.get('/models/attribution.html')
    expect(credit.status()).toBe(200)
    const source = await credit.text()
    expect(source).toContain('University of Dundee')
    expect(source).toContain('https://creativecommons.org/licenses/by/4.0/')
    expect(sitemap.headers()['content-type']).toContain('application/xml')
    const xml = await sitemap.text()
    expect(xml.match(/<loc>/g)).toHaveLength(2)
    for (const [lang, heading, other] of [
      ['ru', 'Программа для стоматологии', 'en'],
      ['en', 'Software for dental clinics', 'ru']
    ] as const) {
      await context.addCookies([{ name: 'dentalpin_locale', value: other, url: baseURL! }])
      const response = await page.goto('/' + lang + '?utm_source=test')
      expect(response?.status()).toBe(200)
      await expect(page.locator('html')).toHaveAttribute('lang', lang)
      await expect(page.locator('h1')).toHaveText(heading)
      await expect(page.locator('body')).not.toContainText('University of Dundee')
      await expect(page.locator('a[rel~="license"]')).toHaveAttribute('href', '/models/attribution.html')
      await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', /^index,/)
      const canonical = await page.locator('link[rel="canonical"]').getAttribute('href')
      const origin = new URL(canonical!).origin
      expect(canonical).toBe(origin + '/' + lang)
      expect(xml).toContain('<loc>' + canonical + '</loc>')
      expect(await robots.text()).toContain('Sitemap: ' + origin + '/sitemap.xml')
      await expect(page.locator('meta[property="og:url"]')).toHaveAttribute('content', canonical!)
      for (const code of ['ru', 'en', 'x-default']) {
        await expect(page.locator(`link[hreflang="${code}"]`)).toHaveAttribute('href', origin + '/' + (code === 'x-default' ? '' : code))
      }
      const data = JSON.parse(await page.locator('script[type="application/ld+json"]').innerText())
      const graph = data['@graph'] as { '@type': string, 'mainEntity': { name: string, acceptedAnswer: { text: string } }[] }[]
      expect(graph.find(entry => entry['@type'] === 'WebApplication')).toMatchObject({ url: canonical, inLanguage: lang })
      const faq = graph.find(entry => entry['@type'] === 'FAQPage')!.mainEntity
      expect(faq.length).toBeGreaterThanOrEqual(5)
      await expect(page.locator('#questions summary')).toHaveText(faq.map(item => item.name))
      await expect(page.locator('#questions details p')).toHaveText(faq.map(item => item.acceptedAnswer.text))
    }
  } finally {
    await context.close()
  }
})

test('public visit example advances through each role without writing to a clinic', async ({ page }) => {
  const mutations: string[] = []
  await page.route('**/api/v1/**', async (route) => {
    if (['GET', 'HEAD', 'OPTIONS'].includes(route.request().method())) return route.continue()
    mutations.push(route.request().method())
    return route.abort()
  })
  await page.goto('/', { waitUntil: 'networkidle' })
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Программа для стоматологии')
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
  await page.getByRole('link', { name: 'Switch to English' }).click()
  await expect(page).toHaveURL(/\/en$/)
  await page.getByRole('link', { name: 'Sign in', exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Sign in')
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', /noindex/)
  await expect(page.locator('link[rel="canonical"]')).toHaveCount(0)
  await expect(page.locator('script[type="application/ld+json"]')).toHaveCount(0)
  await page.getByRole('button', { name: 'Переключить на русский' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Вход')
  await page.reload({ waitUntil: 'networkidle' })
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Вход')
  await page.getByRole('link', { name: 'На главную' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Программа для стоматологии')
  await expect(page.locator('body')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('mobile visitors can read the treatment example and FAQ in either language', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 680 })
  await page.goto('/en', { waitUntil: 'networkidle' })
  for (const lang of ['en', 'ru']) {
    if (lang === 'ru') {
      await page.getByRole('link', { name: 'Переключить на русский' }).click()
      await expect(page).toHaveURL(/\/ru$/)
    }
    await expect(page.locator('html')).toHaveAttribute('lang', lang)
    await expect(page.locator('head link[rel="canonical"]')).toHaveAttribute('href', new RegExp('/' + lang + '$'))
    expect(await page.locator('header nav').evaluate(nav => nav.scrollWidth <= nav.clientWidth)).toBe(true)
    await page.locator('header a[href="#treatment"]').click()
    await expect(page.locator('#treatment figure')).toContainText(lang === 'ru' ? 'Зуб 26' : 'Tooth 26')
    await page.locator('header a[href="#questions"]').click()
    const question = page.locator('#questions details').nth(2)
    await question.locator('summary').click()
    await expect(question.locator('p')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
  }
})

test('sign-in validates locally and classifies server failures without clearing inputs', async ({ page }) => {
  let requests = 0
  await page.route('**/api/v1/auth/login', async (route) => {
    requests++
    return route.fulfill({ status: requests === 1 ? 401 : 503, json: {} })
  })
  await page.goto('/login', { waitUntil: 'networkidle' })
  await expect(page.locator('body')).not.toContainText('University of Dundee')
  await expect(page.locator('a[rel~="license"]')).toHaveAttribute('href', '/models/attribution.html')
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
