// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { assignedTo, inGroup } from '#module-layers/agenda/frontend/utils/worklist'

describe('clinic worklist', () => {
  const visit = { professional_id: 'dentist', assistant_id: 'assistant' }

  it('uses the team member id, not the professional registration number', () => {
    expect(assignedTo(visit, 'dentist', 'dentist')).toBe(true)
    expect(assignedTo(visit, 'assistant', 'assistant')).toBe(true)
    expect(assignedTo(visit, 'assistant', 'dentist')).toBe(false)
    expect(assignedTo({ ...visit, assistant_id: null }, 'assistant', undefined)).toBe(false)
  })

  it('keeps missed and cancelled visits out of the active queue', () => {
    expect(inGroup('scheduled', 'remaining')).toBe(true)
    expect(inGroup('confirmed', 'remaining')).toBe(true)
    expect(inGroup('no_show', 'remaining')).toBe(false)
    expect(inGroup('cancelled', 'complete')).toBe(false)
    expect(inGroup('cancelled', 'all')).toBe(true)
    expect(inGroup('checked_in', 'waiting')).toBe(true)
    expect(inGroup('in_treatment', 'waiting')).toBe(false)
    expect(inGroup('completed', 'complete')).toBe(true)
  })
})
