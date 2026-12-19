// @vitest-environment node
import { describe, expect, it } from 'vitest'
import type { AppointmentTreatmentBrief } from '~~/app/types'
import { canCompleteVisit, protectedTreatmentIds } from '#module-layers/agenda/frontend/utils/clinicalAccess'

const readOnly = () => false
const notesOnly = (key: string) => key === 'clinical_notes.notes.write'
const plansOnly = (key: string) => key === 'treatment_plan.plans.write'
const treatment: AppointmentTreatmentBrief = {
  id: 'link',
  planned_item_id: 'pending',
  planned_item_status: 'pending',
  internal_code: 'test',
  names: {},
  is_global: false,
  completed_in_appointment: false
}
const noted = { ...treatment, planned_item_id: 'noted', has_visit_note: true }
const performed = { ...treatment, planned_item_id: 'performed', completed_in_appointment: true }

describe('clinical access in the agenda', () => {
  it('keeps ordinary booking changes available but protects saved clinical data on unlink', () => {
    const items = [treatment, noted, performed]
    expect([...protectedTreatmentIds(items, readOnly)]).toEqual(['noted', 'performed'])
    expect([...protectedTreatmentIds(items, plansOnly)]).toEqual(['noted', 'performed'])
    expect([...protectedTreatmentIds(items, notesOnly)]).toEqual(['performed'])
    expect([...protectedTreatmentIds(items, () => true)]).toEqual([])
  })

  it('requires plan write permission to complete a visit only when it also changes the plan', () => {
    expect(canCompleteVisit(undefined, readOnly)).toBe(true)
    expect(canCompleteVisit([treatment, noted], readOnly)).toBe(true)
    expect(canCompleteVisit([{ ...performed, planned_item_status: 'completed' }], readOnly)).toBe(true)
    expect(canCompleteVisit([treatment, performed], readOnly)).toBe(false)
    expect(canCompleteVisit([performed], notesOnly)).toBe(false)
    expect(canCompleteVisit([performed], plansOnly)).toBe(true)
  })
})
