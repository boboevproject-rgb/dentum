import type { Appointment, AppointmentCreate, AppointmentUpdate } from '~~/app/types'
import { formatLocalDate } from './date'

export function agendaDay(query: unknown): Date | null {
  if (typeof query !== 'string' || !/^\d{4}-\d\d-\d\d$/.test(query)) return null
  const day = new Date(`${query}T00:00:00`)
  return formatLocalDate(day) === query ? day : null
}

export function addDays(day: Date, offset: number): Date {
  const next = new Date(day)
  next.setDate(day.getDate() + offset)
  return next
}

export function weekStart(day: Date): Date {
  return addDays(day, 1 - (day.getDay() || 7))
}

// The API interprets a timestamp without an offset as a clinic-local
// wall-clock time. A UTC conversion here would use the device's zone.
export function agendaWindow(first: Date, last: Date) {
  return {
    start_date: `${formatLocalDate(first)}T00:00:00`,
    end_date: `${formatLocalDate(last)}T23:59:59.999999`
  }
}

export function timeAfter(start: string, minutes: number): string {
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(start) || !Number.isInteger(minutes) || minutes <= 0) return ''
  const total = Number(start.slice(0, 2)) * 60 + Number(start.slice(3)) + minutes
  if (total > 1440) return ''
  return [Math.floor(total / 60), total % 60].map(n => String(n).padStart(2, '0')).join(':')
}

export function endTimestamp(date: string, time: string): string {
  if (time === '24:00') {
    const day = agendaDay(date)
    if (!day) return ''
    return `${formatLocalDate(addDays(day, 1))}T00:00:00`
  }
  return time ? `${date}T${time}:00` : ''
}

export function patientChartLink(appointment: Appointment): string {
  const back = `/appointments?date=${appointment.start_time.slice(0, 10)}&highlight=${appointment.id}`
  return `/patients/${appointment.patient_id}?returnTo=${encodeURIComponent(back)}`
}

// Avoid resending unchanged links. A plan item may already have been
// performed and reattaching it can lose its visit note or be rejected.
export function appointmentChanges(original: Appointment, form: AppointmentCreate): AppointmentUpdate {
  const changed: AppointmentUpdate = {}
  if (form.patient_id !== original.patient_id) changed.patient_id = form.patient_id
  if (form.professional_id !== original.professional_id) changed.professional_id = form.professional_id
  if ((form.assistant_id ?? null) !== (original.assistant_id ?? null)) changed.assistant_id = form.assistant_id
  if (form.cabinet !== original.cabinet) changed.cabinet = form.cabinet
  if (form.start_time.slice(0, 16) !== original.start_time.slice(0, 16)) changed.start_time = form.start_time
  if (form.end_time.slice(0, 16) !== original.end_time.slice(0, 16)) changed.end_time = form.end_time
  const previous = original.treatments?.map(item => item.planned_item_id) ?? []
  const next = form.planned_item_ids
  if (next && (next.length !== previous.length || next.some((id, i) => previous[i] !== id))) {
    changed.planned_item_ids = next
  }
  return changed
}

// Outside-hours visits are allowed after staff confirmation. A calendar
// narrowed to opening hours must still include these booked patients.
export function includeVisits(
  bounds: { startHour: number, endHour: number },
  rows: Pick<Appointment, 'start_time' | 'end_time'>[]
) {
  let { startHour, endHour } = bounds
  for (const apt of rows) {
    startHour = Math.min(startHour, Number(apt.start_time.slice(11, 13)))
    const end = apt.end_time.slice(0, 10) > apt.start_time.slice(0, 10)
      ? 24
      : Number(apt.end_time.slice(11, 13)) + Number(apt.end_time.slice(14, 16) !== '00')
    endHour = Math.max(endHour, end)
  }
  return { startHour, endHour }
}
