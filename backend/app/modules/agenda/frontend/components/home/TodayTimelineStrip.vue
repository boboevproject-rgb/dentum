<script setup lang="ts">
import type { Appointment } from '~~/app/types'
import { PERMISSIONS } from '~~/app/config/permissions'
import { assignedTo, dayFilters, inGroup, type DayFilter } from '../../utils/worklist'

defineProps<{ ctx?: unknown }>()
const { t, locale } = useI18n()
const { user, role } = useAuth()
const { can } = usePermissions()
const { rows, loading, failed, refresh } = useHomeAgenda()
const { statusIcon, statusLabel } = useAppointmentStatus()
const { transition } = useAppointments()
const toast = useToast()
const filter = ref<DayFilter>('all')
const mine = ref<boolean>()
const busy = ref(new Set<string>())
const limit = ref(8)
const personal = computed(() => role.value === 'assistant' || role.value === 'dentist' || role.value === 'hygienist')
const assigned = computed(() => rows.value.filter(a => assignedTo(a, role.value, user.value?.id)))
// Stay on the chosen scope during refreshes. If no patients have been assigned
// yet, make that day's clinic queue visible instead of a misleading blank page.
watch(rows, () => {
  if (mine.value === undefined && !failed.value && !loading.value) {
    mine.value = personal.value && assigned.value.length > 0
  }
}, { flush: 'post' })
const visits = computed(() => mine.value ? assigned.value : rows.value)
const labels = computed(() => ({
  all: t('common.all'),
  remaining: t('workspace.remaining'),
  waiting: t('workspace.waiting'),
  in_treatment: t('appointments.status.in_treatment'),
  complete: t('workspace.complete')
}))
const counts = computed(() => dayFilters.map(key => ({
  key, label: labels.value[key], count: visits.value.filter(a => inGroup(a.status, key)).length
})))
const matching = computed(() => visits.value.filter(a => inGroup(a.status, filter.value)))
watch([mine, filter], () => {
  limit.value = 8
})
const tones = {
  scheduled: 'neutral', confirmed: 'info', checked_in: 'warning',
  in_treatment: 'primary', completed: 'success', cancelled: 'neutral', no_show: 'error'
} as const

function visitLink(a: Appointment) {
  return { path: '/appointments', query: { date: a.start_time.slice(0, 10), highlight: a.id, open: '1' } }
}

function treatment(a: Appointment) {
  return a.treatments?.map(item => item.names?.[locale.value] || item.names?.en || item.internal_code)
    .filter(Boolean).join(', ') || a.treatment_type
}

async function checkIn(a: Appointment) {
  if (busy.value.has(a.id) || !can(PERMISSIONS.appointments.write)) return
  busy.value.add(a.id)
  try {
    const updated = await transition(a.id, 'checked_in')
    rows.value = rows.value.map(row => row.id === a.id ? updated : row)
    toast.add({ title: t('appointments.status.checked_in'), color: 'success' })
  } catch {
    toast.add({ title: t('common.error'), color: 'error' })
  } finally {
    await refresh()
    busy.value.delete(a.id)
  }
}
</script>

<template>
  <section
    class="min-w-0 overflow-hidden rounded-2xl border border-default bg-surface shadow-token-xs"
    data-testid="visit-worklist"
    :aria-busy="loading"
  >
    <header class="flex flex-wrap items-center gap-2 px-4 pb-3 pt-4 sm:px-5">
      <h2 class="me-auto flex items-center gap-2 text-h2">
        <UIcon
          name="i-lucide-calendar-days"
          class="size-5 text-primary-accent"
        />
        {{ t('dashboard.todayKpi.title') }}
      </h2>
      <div
        v-if="personal"
        class="flex rounded-lg bg-surface-muted p-1"
      >
        <button
          v-for="own in [true, false]"
          :key="String(own)"
          type="button"
          :aria-pressed="Boolean(mine) === own"
          class="min-h-9 rounded-md px-3 text-caption text-muted aria-pressed:bg-primary aria-pressed:text-inverted aria-pressed:shadow-sm"
          @click="mine = own; filter = 'all'"
        >
          {{ t(own ? 'workspace.mine' : 'workspace.clinic') }}
        </button>
      </div>
      <UButton
        class="min-h-10 min-w-10 justify-center"
        icon="i-lucide-refresh-cw"
        :loading="loading"
        :aria-label="t('common.refresh')"
        variant="ghost"
        @click="refresh"
      />
    </header>
    <div class="flex flex-wrap gap-1.5 border-b border-default px-4 pb-4 sm:px-5">
      <button
        v-for="item in counts"
        :key="item.key"
        type="button"
        class="inline-flex min-h-9 items-center gap-2 rounded-lg border border-default px-2.5 text-caption text-muted hover:bg-surface-muted aria-pressed:border-transparent aria-pressed:bg-(--color-primary-soft) aria-pressed:text-(--color-primary-soft-text)"
        :aria-pressed="filter === item.key"
        @click="filter = item.key"
      >
        {{ item.label }}
        <span class="font-semibold tnum">{{ (failed || loading) && !rows.length ? '–' : item.count }}</span>
      </button>
    </div>
    <UAlert
      v-if="failed"
      color="warning"
      variant="soft"
      :title="t('appointments.loadError')"
      :actions="[{ label: t('common.retry'), onClick: refresh }]"
    />
    <div
      v-else-if="loading && !rows.length"
      class="space-y-3 p-5"
    >
      <USkeleton
        v-for="i in 3"
        :key="i"
        class="h-14"
      />
    </div>
    <EmptyState
      v-else-if="!matching.length"
      icon="i-lucide-calendar-clock"
      :title="rows.length ? t('workspace.noMatch') : t('dashboard.timeline.empty')"
    >
      <template #actions>
        <UButton
          v-if="rows.length"
          color="primary"
          @click="mine = false; filter = 'all'"
        >
          {{ t('workspace.clinic') }}
        </UButton>
        <UButton
          v-else-if="can(PERMISSIONS.appointments.write)"
          to="/appointments?new=1"
          icon="i-lucide-calendar-plus"
          color="primary"
        >
          {{ t('dashboard.quickActions.newAppointment') }}
        </UButton>
      </template>
    </EmptyState>
    <ul
      v-else
      class="divide-y divide-default"
    >
      <li
        v-for="a in matching.slice(0, limit)"
        :key="a.id"
        class="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 transition-colors hover:bg-surface-muted sm:px-5"
        :class="{ 'bg-(--color-primary-soft)/45': a.status === 'in_treatment' }"
      >
        <NuxtLink
          :to="visitLink(a)"
          class="flex min-w-0 basis-full items-start gap-3 rounded-md sm:flex-1"
        >
          <span class="flex shrink-0 flex-col gap-1 text-base font-semibold tnum">
            {{ a.start_time.slice(11, 16) }}
            <span class="text-caption text-subtle">{{ a.end_time.slice(11, 16) }}</span>
          </span>
          <span class="min-w-0 flex-1 border-s border-default ps-3">
            <span
              class="block break-words text-[15px] font-semibold"
              :class="{ 'line-through': a.status === 'cancelled' }"
            >
              {{ [a.patient?.last_name, a.patient?.first_name].filter(Boolean).join(' ') || t('common.viewDetails') }}
            </span>
            <span
              v-if="treatment(a)"
              class="block truncate text-sm text-muted"
            >{{ treatment(a) }}</span>
            <span class="mt-1 flex flex-wrap gap-x-2 text-caption text-subtle">
              <span v-if="a.cabinet">{{ a.cabinet }}</span>
              <span v-if="a.professional && !(mine && role === 'dentist')">
                {{ a.professional.last_name }} {{ a.professional.first_name }}
              </span>
            </span>
          </span>
        </NuxtLink>
        <UBadge
          :color="tones[a.status]"
          variant="soft"
          :icon="statusIcon(a.status)"
          class="max-w-full whitespace-normal"
        >
          {{ statusLabel(a.status) }}
        </UBadge>
        <div class="ms-auto flex items-center gap-1">
          <UButton
            v-if="role === 'receptionist' && can(PERMISSIONS.appointments.write) && inGroup(a.status, 'remaining')"
            :loading="busy.has(a.id)"
            color="primary"
            variant="solid"
            icon="i-lucide-door-open"
            class="min-h-10"
            @click="checkIn(a)"
          >
            {{ t('appointments.transitions.checked_in') }}
          </UButton>
          <UButton
            v-else-if="a.patient_id && can(PERMISSIONS.patients.read)"
            :to="{ path: '/patients/' + a.patient_id, query: { returnTo: '/' } }"
            icon="i-lucide-folder-open"
            color="primary"
            class="min-h-10"
            :title="t('appointments.openPatientFile')"
          >
            {{ t('workspace.chart') }}
          </UButton>
          <UButton
            :to="visitLink(a)"
            icon="i-lucide-chevron-right"
            variant="ghost"
            class="min-h-10 min-w-10 justify-center"
            :aria-label="t('common.viewDetails')"
          />
        </div>
      </li>
    </ul>
    <footer class="flex flex-wrap items-center justify-end gap-2 border-t border-default px-4 py-3">
      <UButton
        v-if="matching.length > limit"
        class="me-auto"
        variant="ghost"
        @click="limit += 8"
      >
        {{ t('common.andMore', { count: matching.length - limit }) }}
      </UButton>
      <UButton
        to="/appointments"
        color="primary"
        variant="ghost"
        trailing-icon="i-lucide-arrow-right"
        class="min-h-10"
      >
        {{ t('dashboard.timeline.openSchedule') }}
      </UButton>
    </footer>
  </section>
</template>
