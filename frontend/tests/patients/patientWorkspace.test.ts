// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { patientReturnPath, patientWorkspace } from '../../../backend/app/modules/patients/frontend/utils/patientWorkspace'

describe('patient workspace', () => {
  const plans = ['treatment_plan.plans.read', 'treatment_plan.plans.write', 'agenda.appointments.read']
  const chart = ['odontogram.read', 'odontogram.treatments.read']
  const dentist = [...plans, ...chart, 'odontogram.write', 'odontogram.treatments.write']

  it('separates chart viewing, chart editing, and plan editing', () => {
    const access = (permissions: string[]) => patientWorkspace(key => permissions.includes(key))
    expect(access(plans)).toMatchObject({
      defaultTab: 'summary', modes: ['plans', 'appointments'], editChart: false, editPlans: true
    })
    expect(access([...plans, ...chart])).toMatchObject({
      defaultTab: 'summary', modes: ['diagnosis', 'plans', 'appointments', 'history'], editChart: false, editPlans: true
    })
    expect(access(dentist)).toMatchObject({
      defaultTab: 'clinical', editChart: true, editPlans: true
    })
    expect(access(['odontogram.read', 'odontogram.write'])).toMatchObject({
      modes: [], editChart: false, book: false, note: false, collect: false
    })
  })

  it.each(['/', '/patients?status=&page=3', '/appointments?date=2026-12-01&highlight=abc', '/invoices/new', '/invoices/from-budget/abc', '/invoices/abc/edit'])('keeps return context %s', (path) => {
    expect(patientReturnPath(path)).toBe(path)
  })

  it.each([undefined, null, ['x'], 'https://example.org', '//external', '/\\external', '/invoices/../logout', '/logout', '/patients/12'])('rejects invalid destinations %s', (path) => {
    expect(patientReturnPath(path)).toBeUndefined()
  })
})
