import type { Appointment, PaginatedResponse } from '~~/app/types'
import { clinicToday, parseDateOnly } from '~~/app/utils/wallClock'
import { addDays, agendaWindow } from '../utils/scheduling'

/** One request owner per dashboard section, local to its mounted lifetime.
 * Refresh after a return to the dashboard and whenever the clinic date changes.
 * A late page from a previous day must never overwrite the current queue.
 */
export function useHomeAgenda(tomorrow = false) {
  const api = useApi()
  const { currentClinic, isLoading: clinicLoading, fetchClinic } = useClinic()
  const rows = ref<Appointment[]>([])
  const loading = ref(true)
  const failed = ref(false)
  let request: AbortController | undefined
  let displayedDay = ''
  let interval: ReturnType<typeof setInterval>

  async function refresh() {
    const clinic = currentClinic.value
    if (!clinic) {
      // Loading the clinic again will wake both panels via the watcher.
      // Never query a guessed date in the browser's local time zone.
      await fetchClinic()
      return
    }
    const date = addDays(parseDateOnly(clinicToday(clinic.timezone)), tomorrow ? 1 : 0)
    const range = agendaWindow(date, date)
    if (displayedDay !== range.start_date) rows.value = []
    displayedDay = range.start_date
    request?.abort()
    const controller = new AbortController()
    request = controller
    loading.value = true
    failed.value = false
    try {
      const visits = new Map<string, Appointment>()
      for (let page = 1; ; page++) {
        const res = await api.get<PaginatedResponse<Appointment>>('/api/v1/agenda/appointments', {
          query: { ...range, page_size: 500, page, status: tomorrow ? 'scheduled' : undefined },
          signal: controller.signal
        })
        if (controller.signal.aborted) return
        for (const row of res.data) visits.set(row.id, row)
        if (res.data.length < 500 || page * 500 >= res.total) break
      }
      rows.value = [...visits.values()].sort((a, b) => a.start_time.localeCompare(b.start_time))
    } catch {
      if (!controller.signal.aborted) failed.value = true
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  }

  function refreshVisible() {
    if (!document.hidden && !loading.value) refresh()
  }
  watch([() => currentClinic.value?.id, () => currentClinic.value?.timezone, clinicLoading], ([id, , pending]) => {
    if (!id) {
      request?.abort()
      rows.value = []
      loading.value = pending
      failed.value = !pending
    } else if (!pending) {
      void refresh()
    }
  }, { immediate: true })
  onMounted(() => {
    interval = setInterval(refreshVisible, 60_000)
    document.addEventListener('visibilitychange', refreshVisible)
  })
  onBeforeUnmount(() => {
    request?.abort()
    clearInterval(interval)
    document.removeEventListener('visibilitychange', refreshVisible)
  })
  return { rows, loading, failed, refresh }
}
