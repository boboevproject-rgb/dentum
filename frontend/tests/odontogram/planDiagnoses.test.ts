import { mockNuxtImport, mountSuspended } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import OdontogramChart from '#module-layers/odontogram/frontend/components/odontogram/OdontogramChart.vue'
import type { Treatment } from '~~/app/types'

const { records, post, get, catalog } = vi.hoisted(() => ({
  records: [] as Treatment[], post: vi.fn(), get: vi.fn(), catalog: vi.fn()
}))
mockNuxtImport('useApi', () => () => ({ get, post }))
mockNuxtImport('usePermissions', () => () => ({ can: () => true }))
mockNuxtImport('useClinic', () => () => ({ currentClinic: ref({ timezone: 'UTC' }) }))
mockNuxtImport('useI18n', () => () => ({ locale: ref('ru'), t: (key: string) => key }))

const diagnosisId = '11111111-1111-4111-8111-111111111111'
const procedureId = '22222222-2222-4222-8222-222222222222'
const itemsUrl = '/api/v1/treatment_plan/treatment-plans/draft/items'

function diagnosis(id: string, tooth: number, date: string): Treatment {
  return {
    id, clinical_type: 'caries', status: 'existing', scope: 'tooth', source_module: 'odontogram',
    recorded_at: date, created_at: date, updated_at: date, performed_at: date,
    teeth: [{ id, tooth_number: tooth, tooth_record_id: id, surfaces: ['O'], role: null }]
  }
}

async function mountPlan() {
  const chart = await mountSuspended(OdontogramChart, {
    props: { mode: 'planning', patientId: 'patient', planId: 'draft' },
    global: {
      stubs: {
        UModal: {
          props: ['open', 'description'],
          template: '<div v-if="open" role="dialog">{{ description }}<slot name="body" /><slot name="footer" /></div>'
        },
        UPopover: true, ToothQuadrant: true, TreatmentEditModal: true, MultiToothConfirmPopup: true,
        GlobalTreatmentsStrip: true, OdontogramLegend: true, SegmentedControl: true
      }
    }
  })
  await flushPromises()
  return chart
}

describe('adding procedures from established diagnoses', () => {
  beforeEach(() => {
    useState('treatmentCatalog:initialized').value = false
    useState('treatmentCatalog:treatments').value = []
    const older = diagnosis('older', 16, '2026-11-10T10:00:00Z')
    records.splice(0, records.length,
      older,
      { ...older, id: 'planned', status: 'planned' },
      { ...older, id: 'done', source_module: 'treatment_plan' },
      { ...older, id: 'import', source_module: 'migration_import' },
      { ...diagnosis('latest', 55, '2026-11-18T10:00:00Z'), catalog_item_id: diagnosisId }
    )
    get.mockReset().mockImplementation(async (url: string) => {
      if (url === '/api/v1/catalog/odontogram-treatments') return catalog()
      if (url === '/api/v1/odontogram/patients/patient/odontogram') return { data: { teeth: [] } }
      if (url.startsWith('/api/v1/odontogram/patients/patient/treatments?')) {
        return {
          total: records.length,
          data: records.map(row => ({ ...row, status: row.status === 'existing' ? 'performed' : 'planned' }))
        }
      }
      throw new Error(`Unexpected request: ${url}`)
    })
    post.mockReset().mockResolvedValue({ data: { id: 'item', treatment_id: 'procedure' } })
    catalog.mockReset().mockResolvedValue({ data: [
      { id: diagnosisId, recommended_treatment_id: procedureId, clinical_category: 'diagnostico', is_diagnostic: true },
      {
        id: procedureId, clinical_category: 'restauradora', odontogram_treatment_type: 'filling_composite',
        names: { ru: 'Пломба' }, category_names: { ru: 'Терапия' }, internal_code: 'composite',
        treatment_scope: 'tooth', requires_surfaces: true, is_diagnostic: false
      }
    ] })
  })

  it('opens the latest diagnosis, suggests the catalog procedure and saves only confirmed surfaces', async () => {
    const chart = await mountPlan()
    try {
      const buttons = chart.findAll('[data-testid="plan-diagnoses"] button')
      expect(buttons).toHaveLength(2)
      expect(buttons[0]!.attributes('aria-label')).toContain('55')
      await buttons[0]!.trigger('click')
      await flushPromises()
      expect(chart.get('[role="dialog"]').text()).toContain('18.11.2026')
      expect(chart.get('[data-treatment="filling_composite"]').attributes('aria-pressed')).toBe('true')
      await chart.get('[data-testid="plan-procedure-next"]').trigger('click')
      expect(post).not.toHaveBeenCalled()
      expect(chart.get('.surface-btn.selected .surface-letter').text()).toBe('O')
      await chart.findAll('.surface-btn').find(button => button.get('.surface-letter').text() === 'M')!.trigger('click')
      await chart.findAll('[role="dialog"] button').find(button => button.text() === 'common.confirm')!.trigger('click')
      await flushPromises()
      expect(post).toHaveBeenCalledTimes(1)
      expect(post).toHaveBeenCalledWith(itemsUrl, { create_treatment: {
        status: 'planned', scope: 'tooth', tooth_numbers: [55], surfaces: ['O', 'M'],
        clinical_type: 'filling_composite', catalog_item_id: procedureId
      } }, { errorToast: false, transportErrorToast: false })
      expect(chart.emitted('treatmentsChanged')).toHaveLength(1)
      expect(get.mock.calls.filter(([url]) => url.includes('/treatments?'))).toHaveLength(2)
      expect(chart.find('[role="dialog"]').exists()).toBe(false)
      expect(records.at(-1)?.teeth[0]?.surfaces).toEqual(['O'])
    } finally {
      chart.unmount()
    }
  })

  it('opens the recommended category and clears its selection when the doctor switches tabs', async () => {
    catalog.mockResolvedValueOnce({ data: [
      { id: diagnosisId, recommended_treatment_id: procedureId, clinical_category: 'diagnostico', is_diagnostic: true },
      {
        id: procedureId, clinical_category: 'endodoncia', odontogram_treatment_type: 'root_canal_full',
        names: { ru: 'Лечение каналов' }, category_names: { ru: 'Эндодонтия' }, internal_code: 'canal',
        treatment_scope: 'tooth', is_diagnostic: false
      }
    ] })
    const chart = await mountPlan()
    try {
      await chart.get('[data-testid="plan-diagnoses"] button').trigger('click')
      await flushPromises()
      expect(chart.get('.category-tab.active').text()).toBe('Эндодонтия')
      expect(chart.get('[data-treatment="root_canal_full"]').attributes('aria-pressed')).toBe('true')
      await chart.get('.category-tab').trigger('click')
      expect(chart.get('[data-testid="plan-procedure-next"]').attributes('disabled')).toBeDefined()
      expect(post).not.toHaveBeenCalled()
    } finally {
      chart.unmount()
    }
  })

  it('clears the suggested procedure on cancel, allows manual choice and hides actions in read-only mode', async () => {
    const chart = await mountPlan()
    try {
      const buttons = chart.findAll('[data-testid="plan-diagnoses"] button')
      await buttons[0]!.trigger('click')
      await flushPromises()
      await chart.get('[data-testid="plan-procedure-cancel"]').trigger('click')
      await buttons[1]!.trigger('click')
      expect(chart.get('[data-testid="plan-procedure-next"]').attributes('disabled')).toBeDefined()
      await chart.get('[data-treatment="filling_composite"]').trigger('click')
      expect(chart.get('[data-testid="plan-procedure-next"]').attributes('disabled')).toBeUndefined()
      expect(post).not.toHaveBeenCalled()
      await chart.setProps({ mode: 'view-only' })
      expect(chart.find('[data-testid="plan-diagnoses"]').exists()).toBe(false)
    } finally {
      chart.unmount()
    }
  })

  it('keeps a failed choice for retry and submits it only once during a slow save', async () => {
    const chart = await mountPlan()
    const errorLog = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      post.mockRejectedValueOnce(new Error('Plan temporarily unavailable'))
      const pending = Promise.withResolvers<{ data: { id: string, treatment_id: string } }>()
      post.mockReturnValueOnce(pending.promise)
      const buttons = chart.findAll('[data-testid="plan-diagnoses"] button')
      await buttons[1]!.trigger('click')
      await flushPromises()
      await chart.get('[data-treatment="filling_composite"]').trigger('click')
      await chart.get('[data-testid="plan-procedure-next"]').trigger('click')
      const confirm = chart.findAll('[role="dialog"] button').find(button => button.text() === 'common.confirm')!
      await confirm.trigger('click')
      await flushPromises()
      expect(errorLog).toHaveBeenCalledWith('Error adding treatment item:', expect.any(Error))
      expect(chart.get('[role="dialog"] [role="alert"]').text()).toBe('errors.createFailed')
      expect(confirm.attributes('disabled')).toBeUndefined()
      expect(chart.emitted('treatmentsChanged')).toBeUndefined()
      expect(chart.get('.surface-btn.selected .surface-letter').text()).toBe('O')
      await Promise.all([confirm.trigger('click'), confirm.trigger('click')])
      expect(chart.find('[role="dialog"] [role="alert"]').exists()).toBe(false)
      expect(post).toHaveBeenCalledTimes(2)
      expect(post.mock.calls[1]).toEqual(post.mock.calls[0])
      expect(post.mock.calls[1]![1].create_treatment).toMatchObject({ tooth_numbers: [16], surfaces: ['O'] })
      expect(buttons[0]!.attributes('disabled')).toBeDefined()
      pending.resolve({ data: { id: 'new', treatment_id: 'treatment' } })
      await flushPromises()
      expect(chart.emitted('treatmentsChanged')).toHaveLength(1)
      expect(chart.find('[role="dialog"]').exists()).toBe(false)
    } finally {
      errorLog.mockRestore()
      chart.unmount()
    }
  })

  it('keeps surfaces separate across multi-tooth diagnoses, cancellation and plan changes', async () => {
    const row = records.at(-1)!
    row.scope = 'multi_tooth'
    row.teeth.push({ id: 'other', tooth_number: 54, tooth_record_id: '54', role: null, surfaces: ['D'] })
    const chart = await mountPlan()
    try {
      const buttons = chart.findAll('[data-testid="plan-diagnoses"] button')
      await buttons[1]!.trigger('click')
      await flushPromises()
      await chart.get('[data-testid="plan-procedure-next"]').trigger('click')
      expect(chart.get('.surface-btn.selected .surface-letter').text()).toBe('D')
      await chart.findAll('[role="dialog"] button').find(button => button.text() === 'common.cancel')!.trigger('click')
      await buttons[0]!.trigger('click')
      await flushPromises()
      await chart.get('[data-testid="plan-procedure-next"]').trigger('click')
      expect(chart.get('.surface-btn.selected .surface-letter').text()).toBe('O')
      await chart.setProps({ planId: 'other' })
      expect(chart.find('[role="dialog"]').exists()).toBe(false)
      expect(post).not.toHaveBeenCalled()
    } finally {
      chart.unmount()
    }
  })

  it('never offers a diagnostic catalog item as a procedure even if miscategorised', async () => {
    catalog.mockResolvedValueOnce({ data: [
      {
        id: diagnosisId, recommended_treatment_id: procedureId, clinical_category: 'diagnostico',
        is_diagnostic: true, treatment_scope: 'tooth'
      },
      {
        id: procedureId, clinical_category: 'restauradora', odontogram_treatment_type: 'caries',
        names: { ru: 'Кариес' }, category_names: { ru: 'Терапия' }, internal_code: 'caries',
        treatment_scope: 'tooth', is_diagnostic: true
      }
    ] })
    const chart = await mountPlan()
    try {
      await chart.get('[data-testid="plan-diagnoses"] button').trigger('click')
      await flushPromises()
      expect(chart.find('[data-treatment="caries"]').exists()).toBe(false)
      expect(chart.get('[data-testid="plan-procedure-next"]').attributes('disabled')).toBeDefined()
      expect(post).not.toHaveBeenCalled()
    } finally {
      chart.unmount()
    }
  })
})
