import type { Appointment, AppointmentCreate, AppointmentStatus, AppointmentUpdate, PaginatedResponse, ApiResponse } from '~~/app/types'

import { agendaWindow } from '../utils/scheduling'

export function useAppointments() {
  const api = useApi()

  // State
  const appointments = useState<Appointment[]>('appointments:list', () => [])
  const isLoading = useState<boolean>('appointments:loading', () => false)
  const error = useState<string | null>('appointments:error', () => null)

  const request = useState<number>('appointments:request', () => 0)

  async function listRange(startDate: Date, endDate: Date): Promise<Appointment[]> {
    const params = new URLSearchParams({ ...agendaWindow(startDate, endDate), page_size: '500' })
    const rows: Appointment[] = []
    for (let page = 1; ; page++) {
      params.set('page', String(page))
      const response = await api.get<PaginatedResponse<Appointment>>(
        `/api/v1/agenda/appointments?${params.toString()}`,
        { errorToast: false }
      )
      rows.push(...response.data)
      if (rows.length >= response.total || response.data.length < 500) break
    }
    return rows
  }

  // Responses for a previous day must never replace a newer selection.
  async function fetchAppointments(startDate: Date, endDate: Date, background = false): Promise<Appointment[]> {
    const ticket = ++request.value
    if (!background) {
      isLoading.value = true
      error.value = null
      appointments.value = []
    }
    try {
      const rows = await listRange(startDate, endDate)
      if (ticket === request.value) {
        error.value = null
        appointments.value = rows
      }
      return rows
    } catch {
      if (ticket === request.value) error.value = 'Failed to fetch appointments'
      return []
    } finally {
      if (ticket === request.value) isLoading.value = false
    }
  }

  async function createAppointment(data: AppointmentCreate): Promise<Appointment> {
    // Callers catch and present (409 conflict copy, form toasts).
    const response = await api.post<ApiResponse<Appointment>>(
      '/api/v1/agenda/appointments',
      data,
      { errorToast: false }
    )

    // Add to local state
    appointments.value = [...appointments.value, response.data]

    return response.data
  }

  async function updateAppointment(id: string, data: AppointmentUpdate): Promise<Appointment> {
    // Callers catch and present (409 conflict copy, form toasts).
    const response = await api.put<ApiResponse<Appointment>>(
      `/api/v1/agenda/appointments/${id}`,
      data,
      { errorToast: false }
    )

    // Update local state
    appointments.value = appointments.value.map(apt =>
      apt.id === id ? response.data : apt
    )

    return response.data
  }

  async function cancelAppointment(id: string): Promise<void> {
    // Caller (AppointmentModal) catches and toasts errorMessage.
    await api.del(`/api/v1/agenda/appointments/${id}`, { errorToast: false })

    // Update local state - mark as cancelled
    appointments.value = appointments.value.map(apt =>
      apt.id === id ? { ...apt, status: 'cancelled' as const } : apt
    )
  }

  async function updateAppointmentStatus(id: string, status: Appointment['status']): Promise<Appointment> {
    return await updateAppointment(id, { status })
  }

  /**
   * Assign, reassign or unassign (``cabinet_id=null``) a cabinet.
   * Optimistic local update + rollback on failure.
   */
  async function assignCabinet(
    id: string,
    cabinetId: string | null,
    note?: string
  ): Promise<Appointment> {
    const previous = appointments.value.find(apt => apt.id === id)
    const optimisticNow = new Date().toISOString()

    if (previous) {
      appointments.value = appointments.value.map(apt =>
        apt.id === id
          ? {
              ...apt,
              cabinet_id: cabinetId,
              cabinet: cabinetId === null ? null : apt.cabinet,
              cabinet_assigned_at: cabinetId === null ? null : optimisticNow
            }
          : apt
      )
    }

    try {
      // Callers catch the rethrow and toast the conflict themselves.
      const response = await api.patch<ApiResponse<Appointment>>(
        `/api/v1/agenda/appointments/${id}/cabinet`,
        { cabinet_id: cabinetId, note: note ?? null },
        { errorToast: false }
      )
      appointments.value = appointments.value.map(apt =>
        apt.id === id ? response.data : apt
      )
      return response.data
    } catch (err) {
      if (previous) {
        appointments.value = appointments.value.map(apt =>
          apt.id === id ? previous : apt
        )
      }
      throw err
    }
  }

  // Keep cards in place during a transition. Moving an optimistic card to
  // another column unmounts its active menu and permits a second mutation.
  async function transition(id: string, to: AppointmentStatus, note?: string): Promise<Appointment> {
    const response = await api.post<ApiResponse<Appointment>>(
      `/api/v1/agenda/appointments/${id}/transitions`,
      { to_status: to, note: note ?? null },
      { errorToast: false }
    )
    appointments.value = appointments.value.map(apt => apt.id === id ? response.data : apt)
    return response.data
  }

  /** Mint a short-lived QR check-in token for an appointment. */
  async function mintCheckinToken(id: string): Promise<{ token: string, expires_at: string, url: string }> {
    const response = await api.post<ApiResponse<{ token: string, expires_at: string, url: string }>>(
      `/api/v1/agenda/appointments/${id}/check-in-token`
    )
    return response.data
  }

  /**
   * Fetch the check-in QR PNG as an object URL. Uses `useApi.raw`
   * (session-cookie auth + refresh/retry + CSRF) because `<img>` needs
   * bytes and the download should authenticate like every other call.
   * The encoded URL is built server-side from ALLOWED_ORIGINS — no
   * origin parameter is sent (it was always ignored).
   */
  async function fetchCheckinQr(id: string): Promise<string> {
    const response = await api.raw(
      `/api/v1/agenda/appointments/${id}/check-in-qr`
    )
    if (!response.ok) throw new Error(`check-in QR: ${response.status}`)
    return URL.createObjectURL(await response.blob())
  }

  return {
    // shallowReadonly: consumers cannot swap the list, while elements keep
    // their `Appointment` type — the deep `readonly()` view forces
    // DeepReadonly<Appointment> through every child prop and emit.
    appointments: shallowReadonly(appointments),
    isLoading: readonly(isLoading),
    error: readonly(error),
    fetchAppointments,
    listRange,
    createAppointment,
    updateAppointment,
    cancelAppointment,
    updateAppointmentStatus,
    transition,
    assignCabinet,
    mintCheckinToken,
    fetchCheckinQr
  }
}
