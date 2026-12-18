<script setup lang="ts">
/**
 * LastVisitCard — smart-card for the patient Resumen grid (issue #182).
 *
 * Registered in ``patient.summary.cards`` by the agenda module, right
 * next to ``NextAppointmentCard``. Shows the patient's most recent
 * completed appointment so reception can tell a first-timer from a
 * regular without leaving the Summary tab. A patient with no completed
 * appointments gets an explicit "never visited" empty state.
 */
import type { Appointment, PaginatedResponse, PatientExtended } from '~~/app/types'
import { PERMISSIONS } from '~~/app/config/permissions'
import { clinicToday, parseWallClock } from '~~/app/utils/wallClock'
import { clinicDayOffset } from '../../utils/date'

interface Ctx {
  patient: PatientExtended
}

const props = defineProps<{ ctx: Ctx }>()

const { t, locale } = useI18n()
const api = useApi()
const { can } = usePermissions()
const { currentClinic } = useClinic()

const patientId = computed(() => props.ctx.patient.id)

const { data, status } = await useAsyncData(
  () => `agenda:summary-card:last-visit:${patientId.value}`,
  async () => {
    try {
      return await api.get<PaginatedResponse<Appointment>>(
        `/api/v1/agenda/appointments?patient_id=${patientId.value}&status=completed&order=desc&page_size=1`
      )
    } catch {
      return { data: [], total: 0, page: 1, page_size: 1 }
    }
  },
  { watch: [patientId], server: false }
)

const lastVisit = computed<Appointment | null>(() => data.value?.data[0] ?? null)

const dayLabel = computed(() => {
  if (!lastVisit.value) return ''
  // The visit's clinic day, not the device's (#738).
  const days = -clinicDayOffset(lastVisit.value.start_time, clinicToday(currentClinic.value?.timezone))
  if (days === 0) return t('appointments.today', 'Hoy')
  if (days === 1) return t('appointments.yesterday', 'Ayer')
  return parseWallClock(lastVisit.value.start_time)
    .toLocaleDateString(locale.value, { day: 'numeric', month: 'short', year: 'numeric' })
})

const timeLabel = computed(() => {
  if (!lastVisit.value) return ''
  return parseWallClock(lastVisit.value.start_time).toLocaleTimeString(locale.value, {
    hour: '2-digit',
    minute: '2-digit'
  })
})

const href = computed(() => {
  if (!lastVisit.value) {
    // Never visited — same target as the next-appointment empty state:
    // the agenda with the patient pre-selected for booking.
    return can(PERMISSIONS.appointments.write) ? `/appointments?patient_id=${patientId.value}` : undefined
  }
  const date = lastVisit.value.start_time.split('T')[0]
  return `/appointments?highlight=${lastVisit.value.id}&date=${date}&open=1`
})

const professionalName = computed(() => {
  const p = lastVisit.value?.professional
  if (!p) return ''
  return [p.first_name, p.last_name].filter(Boolean).join(' ')
})
</script>

<template>
  <SummaryCard
    :title="t('patientDetail.lastVisit', 'Última visita')"
    icon="i-lucide-calendar-check"
    severity="neutral"
    :loading="status === 'pending'"
    :empty="!lastVisit"
    :to="href"
  >
    <template #empty>
      {{ t('patientDetail.neverVisited', 'Sin visitas previas') }}
    </template>

    <div class="space-y-1">
      <div class="flex items-baseline gap-2 flex-wrap">
        <span class="text-h2 text-default">{{ dayLabel }}</span>
        <span class="text-ui text-muted tnum">{{ timeLabel }}</span>
      </div>
      <p
        v-if="professionalName"
        class="text-caption text-muted truncate"
      >
        {{ professionalName }}
      </p>
      <p
        v-if="lastVisit?.treatment_type"
        class="text-caption text-subtle truncate"
      >
        {{ lastVisit.treatment_type }}
      </p>
    </div>

    <template #footer>
      <span v-if="lastVisit || can(PERMISSIONS.appointments.write)">{{ lastVisit ? t('patientDetail.openAppointment', 'Abrir cita') : t('patientDetail.scheduleAppointment', 'Agendar') }}</span>
    </template>
  </SummaryCard>
</template>
