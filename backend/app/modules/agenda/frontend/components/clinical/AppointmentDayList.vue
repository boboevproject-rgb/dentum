<script setup lang="ts">
import type { Appointment, AppointmentStatus } from '~~/app/types'
import { PERMISSIONS } from '~~/app/config/permissions'
import { patientChartLink } from '../../utils/scheduling'

const props = defineProps<{
  appointments: Appointment[]
  highlightedAppointmentId: string | null
  filtered: boolean
}>()

const emit = defineEmits<{
  'appointment-click': [appointment: Appointment]
  'clear': []
  'highlight-cleared': []
}>()

const { t, locale } = useI18n()
const { can } = usePermissions()
const { statusLabel, statusIcon } = useAppointmentStatus()
const notes = useAppointmentNotesIndicator()

const tones = {
  scheduled: 'neutral',
  confirmed: 'info',
  checked_in: 'warning',
  in_treatment: 'primary',
  completed: 'success',
  no_show: 'error',
  cancelled: 'neutral'
} as const satisfies Record<AppointmentStatus, string>

function procedures(apt: Appointment) {
  return apt.treatments?.map(item =>
    item.names?.[locale.value] || item.names?.en || item.internal_code
  ).filter(Boolean).join(' · ') || apt.treatment_type || ''
}

const list = ref<HTMLElement>()
watch(() => [props.highlightedAppointmentId, props.appointments.length], async (_, __, onCleanup) => {
  if (!props.highlightedAppointmentId || !props.appointments.length) return
  const timeout = setTimeout(() => emit('highlight-cleared'), 5000)
  onCleanup(() => clearTimeout(timeout))
  await nextTick()
  list.value?.querySelector('[data-highlighted]')?.scrollIntoView({ block: 'nearest' })
}, { immediate: true })
</script>

<template>
  <div
    v-if="!appointments.length"
    class="grid justify-items-center gap-3 px-5 py-14 text-center"
  >
    <UIcon
      name="i-lucide-calendar-search"
      class="size-9 text-muted"
    />
    <p class="font-medium text-default">
      {{ filtered ? t('appointments.schedule.notFound') : t('appointments.emptyDay') }}
    </p>
    <UButton
      v-if="filtered"
      variant="soft"
      @click="emit('clear')"
    >
      {{ t('appointments.schedule.clear') }}
    </UButton>
  </div>
  <ul
    v-else
    ref="list"
    class="divide-y divide-default"
  >
    <li
      v-for="apt of appointments"
      :key="apt.id"
      :data-testid="`agenda-visit-${apt.id}`"
      :data-highlighted="apt.id === highlightedAppointmentId || undefined"
      class="flex flex-col gap-2 px-3 py-3 transition-colors hover:bg-elevated/50 data-[highlighted]:bg-primary/10 data-[highlighted]:ring-2 data-[highlighted]:ring-inset data-[highlighted]:ring-primary sm:px-5 xl:flex-row xl:items-center"
    >
      <div class="flex min-w-0 flex-1 items-start gap-3 sm:items-center sm:gap-5">
        <button
          type="button"
          class="flex min-w-0 flex-1 items-start gap-3 rounded-lg text-start sm:items-center sm:gap-5"
          :aria-label="[t('appointments.schedule.view'), apt.start_time.slice(11, 16), apt.patient?.first_name, apt.patient?.last_name].join(' ')"
          @click="emit('appointment-click', apt)"
        >
          <span class="flex w-14 shrink-0 flex-col border-e border-default tabular-nums sm:w-20">
            <span class="font-semibold text-default">{{ apt.start_time.slice(11, 16) }}</span>
            <span class="text-xs text-muted">{{ apt.end_time.slice(11, 16) }}</span>
          </span>
          <span class="grid min-w-0 flex-1 gap-1 sm:grid-cols-2 sm:items-center sm:gap-4">
            <span class="min-w-0">
              <span class="flex items-center gap-1.5">
                <span
                  class="truncate font-semibold text-default"
                  :class="{ 'line-through': apt.status === 'cancelled' }"
                >
                  {{ apt.patient ? `${apt.patient.last_name} ${apt.patient.first_name}` : t('appointments.noPatient') }}
                </span>
                <UIcon
                  v-if="notes.has(apt.id)"
                  name="i-lucide-sticky-note"
                  :aria-label="t('appointments.hasNotes')"
                  class="size-4 shrink-0 text-primary"
                />
              </span>
              <span
                v-if="procedures(apt)"
                class="block truncate text-xs text-muted"
                :title="procedures(apt)"
              >{{ procedures(apt) }}</span>
            </span>
            <span class="min-w-0 text-sm">
              <span
                v-if="apt.professional"
                class="block truncate text-muted sm:text-default"
              >{{ apt.professional.first_name }} {{ apt.professional.last_name }}</span>
              <span class="block truncate text-xs text-muted">
                {{ apt.cabinet || t('appointments.cabinetAssignment.unassigned') }}
                <template v-if="apt.assistant"> · {{ t('appointments.assistant') }} {{ apt.assistant.first_name }} {{ apt.assistant.last_name }}</template>
              </span>
            </span>
          </span>
        </button>
        <UBadge
          :icon="statusIcon(apt.status)"
          :color="tones[apt.status]"
          variant="subtle"
          class="hidden shrink-0 sm:inline-flex"
        >
          {{ statusLabel(apt.status) }}
        </UBadge>
      </div>
      <div class="flex flex-wrap items-center justify-end gap-1.5 sm:gap-2 xl:w-[20rem]">
        <UBadge
          :icon="statusIcon(apt.status)"
          :color="tones[apt.status]"
          variant="subtle"
          class="me-auto sm:hidden"
        >
          {{ statusLabel(apt.status) }}
        </UBadge>
        <UButton
          v-if="apt.patient_id && can(PERMISSIONS.patients.read)"
          color="neutral"
          variant="outline"
          icon="i-lucide-folder-open"
          :to="patientChartLink(apt)"
          :aria-label="t('appointments.openPatientFile')"
          class="min-h-10"
        >
          {{ t('appointments.schedule.card') }}
        </UButton>
        <AppointmentQuickActions
          :appointment="apt"
          primary
        />
      </div>
    </li>
  </ul>
</template>
