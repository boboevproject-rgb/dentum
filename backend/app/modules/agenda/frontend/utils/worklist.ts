import type { Appointment, AppointmentStatus } from '~~/app/types'

export const dayFilters = ['all', 'remaining', 'waiting', 'in_treatment', 'complete'] as const
export type DayFilter = typeof dayFilters[number]
const group: Record<AppointmentStatus, DayFilter> = {
  scheduled: 'remaining',
  confirmed: 'remaining',
  checked_in: 'waiting',
  in_treatment: 'in_treatment',
  completed: 'complete',
  cancelled: 'all',
  no_show: 'all'
}

export function inGroup(status: AppointmentStatus, filter: DayFilter) {
  return filter === 'all' || group[status] === filter
}

export function assignedTo(visit: Pick<Appointment, 'professional_id' | 'assistant_id'>, role: string | null, id: string | undefined) {
  if (!id) return false
  return role === 'assistant' ? visit.assistant_id === id : visit.professional_id === id
}
