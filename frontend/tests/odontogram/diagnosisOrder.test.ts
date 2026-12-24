import { mockNuxtImport, mountSuspended } from '@nuxt/test-utils/runtime'
import { describe, expect, it } from 'vitest'
import type { Treatment } from '~~/app/types'
import ConditionsList from '#module-layers/odontogram/frontend/components/clinical/ConditionsList.vue'
import { diagnosisRows } from '#module-layers/odontogram/frontend/components/clinical/diagnosisOrder'

mockNuxtImport('useClinic', () => () => ({ currentClinic: ref({ timezone: 'Asia/Dushanbe' }) }))
mockNuxtImport('useI18n', () => () => ({ locale: ref('ru'), t: (key: string) => key }))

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
  it('renders the latest record first after an update and opens the correct row for a repeated tooth', async () => {
    const oldest = diagnosis('old', '2026-11-13T07:00:00Z', 12)
    const middle = diagnosis('middle', '2026-11-16T23:55:00+05:00', 11)
    const latest = diagnosis('new', '2026-11-16T19:05:00Z', 12)
    const list = await mountSuspended(ConditionsList, {
      props: { conditions: [oldest, middle] },
      global: { stubs: { ModuleSlot: true } }
    })
    try {
      const displayed = () => list.findAll('li').map(row => [
        row.get('span').text(), row.get('time').text()
      ])
      expect(displayed()).toEqual([['11', '16.11.2026'], ['12', '13.11.2026']])
      await list.setProps({ conditions: [oldest, middle, latest] })
      expect(displayed()).toEqual([['12', '17.11.2026'], ['11', '16.11.2026'], ['12', '13.11.2026']])
      const buttons = list.findAll('[data-testid="open-condition"]')
      await buttons[0]!.trigger('click')
      await buttons[2]!.trigger('click')
      expect(list.emitted('open-condition')).toEqual([[latest, 12], [oldest, 12]])
    } finally {
      list.unmount()
    }
  })

  it('orders by diagnosis time even if an older record was created or edited later', () => {
    const older = diagnosis('older', '2026-11-16T08:00:00Z', 11)
    older.created_at = '2026-11-17T08:00:00Z'
    older.updated_at = '2026-11-18T08:00:00Z'
    const newer = diagnosis('newer', '2026-11-16T08:01:00Z', 48)
    const invalid = diagnosis('invalid', 'invalid-date', 14)
    const rows = diagnosisRows([invalid, older, newer])
    expect(rows.map(row => row.condition.id)).toEqual(['newer', 'older', 'invalid'])
    expect(rows[2]!.date).toBeNull()
  })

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
