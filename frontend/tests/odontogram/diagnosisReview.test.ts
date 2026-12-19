import { describe, expect, it } from 'vitest'
import type { Surface, Treatment } from '~~/app/types'
import { correctableDiagnosis, diagnosesForTooth, diagnosisChanges } from '#module-layers/odontogram/frontend/components/clinical/diagnosisReview'

function diagnosis(id: string, tooth = 22): Treatment {
  const date = '2026-11-16T15:00:00Z'
  return {
    id,
    status: 'existing',
    clinical_type: 'caries',
    scope: 'tooth',
    source_module: 'odontogram',
    recorded_at: date,
    performed_at: date,
    created_at: date,
    updated_at: date,
    catalog_item_id: 'original',
    teeth: [{ id: 'member-' + id, tooth_number: tooth, tooth_record_id: 'record-' + id, surfaces: ['V'], role: null }]
  }
}

describe('diagnosis corrections', () => {
  it('scopes the dialog to the clicked tooth and the exact row even with repeated diagnoses', () => {
    const a = diagnosis('a')
    const b = diagnosis('b')
    b.recorded_at = '2026-11-17T15:00:00Z'
    const rows = [a, b, diagnosis('other', 12),
      { ...diagnosis('planned'), status: 'planned' as const },
      { ...diagnosis('imported'), source_module: 'migration_import' }]
    expect(diagnosesForTooth(rows, 22, null)).toEqual([b, a])
    expect(diagnosesForTooth(rows, 22, a.id)).toEqual([a])
    expect(diagnosesForTooth(rows, 12, a.id)).toEqual([])
  })

  it('does not offer corrections for planned, linked, imported or subsequently completed work', () => {
    const row = diagnosis('a')
    expect(correctableDiagnosis(row)).toBe(true)
    expect(correctableDiagnosis({ ...row, status: 'planned' })).toBe(false)
    expect(correctableDiagnosis({ ...row, budget_item_id: 'b' })).toBe(false)
    expect(correctableDiagnosis({ ...row, source_module: 'migration_import' })).toBe(false)
    expect(correctableDiagnosis({ ...row, performed_at: '2026-11-17T15:00:00Z' })).toBe(false)
    expect(correctableDiagnosis({ ...row, scope: 'multi_tooth' })).toBe(false)
  })

  it('replaces only selected fields and sends explicit empty values to clear a note or surface', () => {
    const original = diagnosis('a')
    const surfaces: Surface[] = ['M']
    const edit = diagnosisChanges(original, ' Example ', surfaces, 'other', 'filling_composite')
    surfaces.push('V')
    expect(edit).toEqual({ surfaces: ['M'], notes: 'Example', catalog_item_id: 'other' })
    expect(diagnosisChanges(original, '', [], 'original', 'caries')).toEqual({ notes: '', surfaces: [] })
    expect(original.teeth[0]?.surfaces).toEqual(['V'])
  })

  it('corrects built-in findings by clinical type without assigning a priced procedure', () => {
    const original = { ...diagnosis('a'), catalog_item_id: null }
    expect(diagnosisChanges(original, 'note', ['M'], null, 'incipient_caries')).toEqual({
      clinical_type: 'incipient_caries', notes: 'note', surfaces: ['M']
    })
    expect(diagnosisChanges(original, 'note', ['M'], null, 'caries')).toEqual({ notes: 'note', surfaces: ['M'] })
  })
})
