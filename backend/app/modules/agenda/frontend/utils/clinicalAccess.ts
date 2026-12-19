import type { AppointmentTreatmentBrief } from '~~/app/types'
import { PERMISSIONS } from '~~/app/config/permissions'

type Can = (permission: string) => boolean

// Completing a visit may complete outstanding items on the treatment plan.
export function canCompleteVisit(treatments: AppointmentTreatmentBrief[] | undefined, can: Can) {
  return can(PERMISSIONS.treatmentPlans.write) || !treatments?.some(
    t => t.completed_in_appointment && t.planned_item_status !== 'completed'
  )
}

// Unlinking a treatment also deletes visit notes and completion flags on that link.
export function protectedTreatmentIds(treatments: AppointmentTreatmentBrief[] | undefined, can: Can) {
  const writeNotes = can(PERMISSIONS.clinicalNotes.write)
  const writePlans = can(PERMISSIONS.treatmentPlans.write)
  return new Set((treatments ?? [])
    .filter(t => (!writeNotes && t.has_visit_note) || (t.completed_in_appointment && (!writeNotes || !writePlans)))
    .map(t => t.planned_item_id))
}
