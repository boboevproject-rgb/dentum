import type { ClinicalMode } from '~~/app/types'
import { PERMISSIONS } from '~~/app/config/permissions'

/** Only show destinations that can load their underlying data. In particular,
 * a receptionist can work with plans but cannot load an odontogram. */
export function patientWorkspace(can: (permission: string) => boolean) {
  const chart = can(PERMISSIONS.odontogram.read) && can(PERMISSIONS.odontogram.treatmentsRead)
  const editChart = chart && can(PERMISSIONS.odontogram.write) && can(PERMISSIONS.odontogram.treatmentsWrite)
  const plans = can(PERMISSIONS.treatmentPlans.read)
  const modes: ClinicalMode[] = []
  if (chart) modes.push('diagnosis')
  if (plans) modes.push('plans')
  if (can(PERMISSIONS.appointments.read)) modes.push('appointments')
  if (chart) modes.push('history')

  return {
    modes,
    editChart,
    editPlans: plans && can(PERMISSIONS.treatmentPlans.write),
    defaultTab: editChart ? 'clinical' : 'summary',
    book: can(PERMISSIONS.appointments.write) && can(PERMISSIONS.appointments.read),
    collect: can(PERMISSIONS.payments.recordRead) && can(PERMISSIONS.payments.recordWrite),
    note: can(PERMISSIONS.clinicalNotes.read) && can(PERMISSIONS.clinicalNotes.write)
  }
}

/** The back button is an internal link. Never forward an arbitrary query URL. */
export function patientReturnPath(value: unknown): string | undefined {
  if (typeof value !== 'string' || value.includes('\\') || [...value].some(c => c.charCodeAt(0) < 32)) return
  const path = value.split(/[?#]/, 1)[0]
  if (path === '/' || path === '/patients' || path === '/appointments'
    || /^\/invoices\/(?:[\w-]+)(?:\/[\w-]+)?$/.test(path ?? '')) return value
}
