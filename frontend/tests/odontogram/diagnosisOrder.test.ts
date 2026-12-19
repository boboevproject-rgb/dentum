import { describe, expect, it } from 'vitest'
import type { Treatment } from '~~/app/types'
import { diagnosisRows } from '#module-layers/odontogram/frontend/components/clinical/diagnosisOrder'

function diagnosis(id: string, date: string, ...teeth: number[]): Treatment {
  return {
    id,
    recorded_at: date,
    created_at: date,
    updated_at: date,
    status: 'existing',
    scope: teeth.length === 1 ? 'tooth' : teeth.length ? 'multi_tooth' : 'global_mouth',
    clinical_type: 'caries',
    source_module: 'odontogram',
    teeth: teeth.map(n => ({ id: String(n), tooth_number: n, tooth_record_id: String(n), role: null, surfaces: null }))
  }
}

describe('patient diagnosis list', () => {
  it('puts the latest diagnosis first across teeth and general conditions without changing the chart', () => {
    const conditions = [
      diagnosis('a', '2026-11-13T10:00:00Z', 12),
      diagnosis('b', '2026-11-16T14:00:00+05:00', 11),
      diagnosis('c', '2026-11-16T10:00:00Z', 12),
      diagnosis('d', '2026-11-14T10:00:00Z')
    ]
    const rows = diagnosisRows(conditions)
    expect(rows.map(r => r.condition.id)).toEqual(['c', 'b', 'd', 'a'])
    expect(rows.map(r => r.toothNumber)).toEqual([12, 11, null, 12])
    expect(conditions.map(c => c.id)).toEqual(['a', 'b', 'c', 'd'])
  })

  it('keeps multiple teeth together and uses creation time to break recorded ties', () => {
    const first = diagnosis('first', '2026-11-13T12:00:00Z', 12)
    const second = diagnosis('second', first.recorded_at, 12, 13)
    second.created_at = '2026-11-13T12:00:01Z'
    second.teeth[1]!.surfaces = ['V']
    const rows = diagnosisRows([diagnosis('missing', '', 14), first, second])
    expect(rows.map(r => r.key)).toEqual(['second:12', 'second:13', 'first:12', 'missing:14'])
    expect(rows[1]!.surfaces).toEqual(['V'])
    expect(rows[3]!.date).toBeNull()
  })
})
