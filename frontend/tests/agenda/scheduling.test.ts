import { describe, expect, it } from 'vitest'
import type { Appointment, AppointmentCreate } from '~~/app/types'
import {
  addDays,
  agendaDay,
  agendaWindow,
  appointmentChanges,
  endTimestamp,
  includeVisits,
  patientChartLink,
  timeAfter,
  weekStart
} from '#module-layers/agenda/frontend/utils/scheduling'

describe('clinic agenda navigation', () => {
  it('does not turn calendar days into device timezone instants', () => {
    const sunday = new Date(2026, 0, 4, 22, 30)
    const monday = weekStart(sunday)
    expect(agendaWindow(monday, addDays(monday, 6))).toEqual({
      start_date: '2025-12-29T00:00:00',
      end_date: '2026-01-04T23:59:59.999999'
    })
    expect(sunday.getDate()).toBe(4)
  })

  it('rejects impossible or malformed links and preserves leap days', () => {
    expect(agendaDay('2028-02-29')?.getDate()).toBe(29)
    expect(agendaDay('2026-02-29')).toBeNull()
    expect(agendaDay('invalid')).toBeNull()
    expect(agendaDay(['2026-04-07'])).toBeNull()
  })

  it('keeps outside-hours bookings and midnight end times in the grid', () => {
    expect(includeVisits({ startHour: 9, endHour: 17 }, [
      { start_time: '2026-01-03T07:30:00+05:00', end_time: '2026-01-03T08:15:00+05:00' },
      { start_time: '2026-01-03T23:30:00+05:00', end_time: '2026-01-04T00:00:00+05:00' }
    ])).toEqual({ startHour: 7, endHour: 24 })
  })
})

describe('appointment changes', () => {
  const visit = {
    id: 'visit',
    patient_id: 'patient',
    professional_id: 'dentist',
    cabinet: null,
    assistant_id: 'staff',
    start_time: '2026-01-01T10:10:00+05:00',
    end_time: '2026-01-01T10:35:00+05:00',
    treatments: [{ planned_item_id: 'one' }]
  } as Appointment
  const form: AppointmentCreate = {
    patient_id: 'patient',
    professional_id: 'dentist',
    cabinet: null,
    assistant_id: 'staff',
    start_time: '2026-01-01T10:10:00',
    end_time: '2026-01-01T10:35:00',
    planned_item_ids: ['one']
  }

  it('preserves non-standard durations and rejects events spilling past midnight', () => {
    expect(timeAfter('10:10', 25)).toBe('10:35')
    expect(timeAfter('23:40', 25)).toBe('')
    expect(timeAfter('18:00', 0)).toBe('')
    expect(timeAfter('28:00', 30)).toBe('')
    expect(endTimestamp('2026-12-31', timeAfter('23:40', 20))).toBe('2027-01-01T00:00:00')
  })

  it('omits unchanged treatments, instants and patient identity on room reassignment', () => {
    expect(appointmentChanges(visit, form)).toEqual({})
    expect(appointmentChanges(visit, { ...form, assistant_id: null, cabinet: 'A' }))
      .toEqual({ assistant_id: null, cabinet: 'A' })
  })

  it('respects explicit removal of the final linked procedure', () => {
    expect(appointmentChanges(visit, { ...form, planned_item_ids: [] })).toEqual({ planned_item_ids: [] })
  })

  it('returns to the same patient visit and clinic day after opening a chart', () => {
    const link = new URL(patientChartLink(visit), 'http://localhost')
    expect(link.pathname).toBe('/patients/patient')
    expect(link.searchParams.get('returnTo')).toBe('/appointments?date=2026-01-01&highlight=visit')
  })
})
