import type { Page } from '@playwright/test'
import { expect, test } from './_fixtures'

const patient = {
  id: '10203040-1000-4000-8000-000000000001',
  first_name: 'Test', last_name: 'Patient',
  billing_name: 'Test Patient', billing_tax_id: '12345678Z', has_complete_billing_info: true
}
const item = {
  id: '10203040-1000-4000-8000-000000000002',
  catalog_item: { names: { en: 'Composite inlay' } },
  quantity: 1, invoiced_quantity: 0, unit_price: 180, vat_rate: 0, net_line_total: 180
}
const budget = {
  id: '10203040-1000-4000-8000-000000000003',
  budget_number: 'PRES-2026-0001', status: 'accepted', patient, items: [item], total: 180
}
const draft = {
  id: '10203040-1000-4000-8000-000000000004',
  budget_id: budget.id, patient_id: patient.id, patient, status: 'draft', invoice_number: null,
  items: [], subtotal: 180, total: 180, total_paid: 0, balance_due: 180
}
const paid = {
  ...draft, status: 'paid', invoice_number: 'INV-2026-0001', total_paid: 180, balance_due: 0
}

async function mockBudget(page: Page, fullyPaid: boolean) {
  await page.route(`**/api/v1/budget/budgets/${budget.id}`, route => route.fulfill({ json: { data: budget } }))
  await page.route(`**/api/v1/patients/${patient.id}`, route => route.fulfill({ json: { data: patient } }))
  await page.route('**/api/v1/catalog/vat-types', route => route.fulfill({ json: { data: [] } }))
  await page.route('**/api/v1/payments/summary/by-budgets', route => route.fulfill({
    json: { data: { summaries: { [budget.id]: { payment_status: fullyPaid ? 'paid' : 'unpaid' } } } }
  }))
}

test.use({ role: 'receptionist' })

for (const scenario of ['paid after disconnect', 'draft after HTTP 500'] as const) {
  test(`invoice from budget — ${scenario}`, async ({ loggedIn: page }) => {
    test.setTimeout(90_000)
    const fullyPaid = scenario === 'paid after disconnect'
    const issued = fullyPaid ? paid : { ...draft, status: 'issued', invoice_number: 'INV-2026-0002' }
    const writes: string[] = []
    const drafts: unknown[] = []
    let issueAttempts = 0
    let reconciled = false
    await mockBudget(page, fullyPaid)
    await page.route('**/api/v1/billing/invoices/**', (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname.split('/billing/invoices/')[1]
      if (request.method() === 'GET' && path === draft.id) {
        if (page.url().includes('/invoices/from-budget/')) reconciled = true
        return route.fulfill({ json: { data: fullyPaid || issueAttempts > 1 ? issued : draft } })
      }
      writes.push(`${request.method()} ${path}`)
      if (path === `from-budget/${budget.id}`) {
        drafts.push(request.postDataJSON())
        return route.fulfill({ status: 201, json: { data: draft } })
      }
      if (path !== `${draft.id}/issue`) return route.abort()
      issueAttempts++
      if (issueAttempts > 1) return route.fulfill({ json: { data: issued } })
      // A lost response can mean the server already issued this invoice.
      if (fullyPaid) return route.abort('connectionreset')
      return route.fulfill({ status: 500, json: { detail: 'Temporary failure' } })
    })

    if (fullyPaid) await page.setViewportSize({ width: 375, height: 812 })
    await page.goto(`/invoices/from-budget/${budget.id}`)
    const action = page.getByTestId('budget-invoice-action')
    const edit = page.getByTestId('budget-invoice-edit')
    const quantity = page.locator('fieldset').getByRole('spinbutton').first()
    await expect(action).toHaveText('Confirm', { timeout: 25_000 })
    await expect(quantity).toBeEnabled()
    // Double-clicking Confirm must not count as a second decision to issue.
    await action.dblclick()
    await expect(quantity).toBeDisabled()
    await expect(action).toHaveText('Issue invoice')
    await edit.click()
    await expect(action).toHaveText('Confirm')
    await expect(quantity).toBeEnabled()
    await page.locator('fieldset textarea').first().fill('Reviewed')
    await action.click()
    await expect(action).toHaveText('Issue invoice')
    expect(writes).toEqual([])
    await action.press('Enter')
    if (!fullyPaid) {
      await expect(page.getByTestId('budget-invoice-draft')).toHaveAttribute('href', `/invoices/${draft.id}`)
      await expect(action).toBeEnabled()
      await expect(quantity).toBeDisabled()
      expect(issueAttempts).toBe(1)
      expect(reconciled).toBe(true)
      await action.click()
    }
    await expect(page).toHaveURL(`/invoices/${draft.id}`, { timeout: 15_000 })
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(issued.invoice_number)
    expect(reconciled).toBe(true)
    expect(drafts).toMatchObject([{
      items: [{ budget_item_id: item.id, quantity: 1 }],
      payment_term_days: fullyPaid ? 0 : 30,
      public_notes: 'Reviewed'
    }])
    const issue = `POST ${draft.id}/issue`
    expect(writes).toEqual([`POST from-budget/${budget.id}`, issue, ...(fullyPaid ? [] : [issue])])
  })
}

test('draft decisions remain visible on mobile and respect linked treatment plan permissions', async ({ loggedIn: page }) => {
  test.setTimeout(90_000)
  let linked = false
  await page.route(`**/api/v1/budget/budgets/${budget.id}`, route => route.fulfill({
    json: {
      data: {
        ...budget, status: 'draft', version: 1, subtotal: 180, patient_id: patient.id,
        valid_from: '2026-11-01', created_at: '2026-11-01',
        treatment_plan: linked ? { id: 'plan', plan_number: 'PLAN-1' } : null
      }
    }
  }))
  await page.route('**/api/v1/billing/invoices?*', route => route.fulfill({ json: { data: [], total: 0 } }))
  await page.route(`**/api/v1/payments/budgets/${budget.id}/allocations`, route => route.fulfill({ json: { data: [] } }))
  await page.goto(`/budgets/${budget.id}`)
  const decisions = page.getByTestId('budget-decision')
  const confirm = decisions.getByRole('button', { name: 'Confirm' })
  const reject = decisions.getByRole('button', { name: 'Reject' })
  for (const width of [1440, 375]) {
    await page.setViewportSize({ width, height: 812 })
    await expect(confirm).toBeInViewport()
    await expect(reject).toBeInViewport()
    await expect(page.getByRole('button', { name: 'Edit', exact: true })).toBeVisible()
    const [left, right] = await Promise.all([confirm.boundingBox(), reject.boundingBox()])
    expect(left!.x + left!.width).toBeLessThanOrEqual(right!.x)
    expect(left!.y).toEqual(right!.y)
  }
  await confirm.click()
  await expect(page.getByRole('dialog').getByRole('heading')).toHaveText('Accept quote')
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  await reject.click()
  await expect(page.getByRole('dialog').getByRole('heading')).toHaveText('Reject')
  linked = true
  await page.reload()
  await expect(page.getByRole('heading', { name: budget.budget_number })).toBeVisible()
  await expect(decisions).toHaveCount(0)
})
