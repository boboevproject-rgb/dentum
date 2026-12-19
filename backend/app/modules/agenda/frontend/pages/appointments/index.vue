<script setup lang="ts">
import type { Appointment, AppointmentStatus } from '~~/app/types'
import { defineAsyncComponent } from 'vue'
import { PERMISSIONS } from '~~/app/config/permissions'
import { clinicNow } from '~~/app/utils/wallClock'
import { assignedTo } from '../../utils/worklist'
import { formatLocalDate } from '../../utils/date'
import { addDays, agendaDay, endTimestamp, timeAfter, weekStart } from '../../utils/scheduling'
import { countAppointmentOverlaps } from '../../composables/countAppointmentOverlaps'
import { APPOINTMENT_STATUSES } from '../../composables/useAppointmentStatus'

const AppointmentCalendar = defineAsyncComponent(() => import('../../components/clinical/AppointmentCalendar.vue'))
const AppointmentDailyView = defineAsyncComponent(() => import('../../components/clinical/AppointmentDailyView.vue'))
const AppointmentKanbanView = defineAsyncComponent(() => import('../../components/clinical/AppointmentKanbanView.vue'))
const AppointmentMobileDayView = defineAsyncComponent(() => import('../../components/clinical/AppointmentMobileDayView.vue'))

const { t, locale } = useI18n()
const toast = useToast()
const route = useRoute()
const router = useRouter()
const clinic = useClinic()
const auth = useAuth()
const { can } = usePermissions()
const canWrite = computed(() => can(PERMISSIONS.appointments.write))
const { appointments, isLoading, error: loadError, fetchAppointments, updateAppointment } = useAppointments()
const { professionals, fetchProfessionals, getProfessionalColor } = useProfessionals()
const { statusLabel, isTerminal } = useAppointmentStatus()
const { isMobile } = useBreakpoint()
const notes = useAppointmentNotesIndicator()
const timezone = computed(() => clinic.currentClinic.value?.timezone)

type ViewMode = 'list' | 'week' | 'day' | 'kanban'
const viewMode = ref<ViewMode>('list')
const showSlots = computed(() => isMobile.value && viewMode.value === 'day')
const views = computed(() => [
  { value: 'list', label: t('appointments.schedule.list'), icon: 'i-lucide-list' },
  { value: 'day', label: t(isMobile.value ? 'appointments.schedule.slots' : 'appointments.dailyView'), icon: 'i-lucide-calendar' },
  ...isMobile.value
    ? []
    : [
        { value: 'week', label: t('appointments.weeklyView'), icon: 'i-lucide-calendar-days' },
        { value: 'kanban', label: t('appointments.schedule.board'), icon: 'i-lucide-columns-3' }
      ]
])

const currentDate = ref(clinicNow(timezone.value))
const dateKey = computed(() => formatLocalDate(currentDate.value))
const monday = computed(() => weekStart(currentDate.value))
const weekly = computed(() => viewMode.value === 'week')
const highlightedAppointmentId = ref<string | null>(null)
const mounted = ref(false)
const ready = ref(false)
const clinicUnavailable = computed(() => mounted.value && !timezone.value && !clinic.isLoading.value)
const moving = ref(false)

const selectedCabinets = ref<string[]>([])
const selectedProfessionals = ref<string[]>([])
const selectedStatus = ref<AppointmentStatus | 'all'>('all')
const search = ref('')
const mine = ref(false)
const showMine = computed(() => ['dentist', 'hygienist', 'assistant'].includes(auth.role.value || ''))
const filtered = computed(() => Boolean(
  selectedCabinets.value.length || selectedProfessionals.value.length
  || search.value.trim() || selectedStatus.value !== 'all' || mine.value
))

function clearFilters() {
  selectedCabinets.value = []
  selectedProfessionals.value = []
  selectedStatus.value = 'all'
  search.value = ''
  mine.value = false
}

const professionalsWithColors = computed(() => professionals.value.map(prof => ({
  ...prof,
  color: getProfessionalColor(prof.id)
})))

const shownProfessionals = computed(() => professionalsWithColors.value.filter(prof =>
  !selectedProfessionals.value.length || selectedProfessionals.value.includes(prof.id)
))

const cabinetOptions = computed(() => clinic.cabinets.value.map(cab => cab.name))
const professionalOptions = computed(() => professionals.value.map(prof => ({
  label: `${prof.first_name} ${prof.last_name}`,
  value: prof.id
})))
const statusOptions = computed(() => [
  { value: 'all' as const, label: t('appointments.schedule.all') },
  ...APPOINTMENT_STATUSES.map(value => ({ value, label: statusLabel(value) }))
])

const filteredAppointments = computed(() => {
  const query = search.value.trim().toLocaleLowerCase()
  const digits = query.replace(/\D/g, '')
  return appointments.value.filter((apt) => {
    if (showSlots.value) return true // never hide occupied slots in the free-time calculation
    if (selectedCabinets.value.length && apt.cabinet && !selectedCabinets.value.includes(apt.cabinet)) return false
    if (selectedProfessionals.value.length && !selectedProfessionals.value.includes(apt.professional_id)) return false
    if (viewMode.value !== 'list') return true
    if (apt.start_time.slice(0, 10) !== dateKey.value) return false
    if (mine.value && !assignedTo(apt, auth.role.value, auth.user.value?.id)) return false
    if (selectedStatus.value !== 'all' && apt.status !== selectedStatus.value) return false
    if (!query) return true
    const p = apt.patient
    if (!p) return false
    const name = `${p.first_name} ${p.last_name} ${p.first_name}`.toLocaleLowerCase()
    return name.includes(query) || Boolean(digits && p.phone?.replace(/\D/g, '').includes(digits))
  })
})

const isModalOpen = ref(false)
const selectedAppointment = ref<Appointment | null>(null)
const initialDate = ref<Date>()
const initialTime = ref<string>()
const initialEndTime = ref<string>()
const initialProfessionalId = ref<string>()
const initialCabinet = ref<string | null>()
const initialPatientId = ref<string>()
const initialPlanId = ref<string>()

function openCreateModal(
  date = currentDate.value,
  time?: string,
  end?: string,
  professionalId?: string,
  cabinet?: string
) {
  if (!canWrite.value) return
  selectedAppointment.value = null
  initialDate.value = date
  initialTime.value = time
  initialEndTime.value = end
  initialProfessionalId.value = professionalId ?? (selectedProfessionals.value.length === 1 ? selectedProfessionals.value[0] : undefined)
  initialCabinet.value = cabinet ?? (selectedCabinets.value.length === 1 ? selectedCabinets.value[0] : undefined)
  isModalOpen.value = true
}

function openAppointment(apt: Appointment) {
  selectedAppointment.value = apt
  isModalOpen.value = true
}

function handleFreeSlotTap(payload: {
  slot: { start: Date, end: Date, durationMin: number }
  resource: { kind: 'professional' | 'cabinet', id: string }
}) {
  const { slot, resource } = payload
  const start = [slot.start.getHours(), slot.start.getMinutes()].map(n => String(n).padStart(2, '0')).join(':')
  const duration = Math.min(slot.durationMin, clinic.slotDuration.value)
  openCreateModal(slot.start, start, timeAfter(start, duration),
    resource.kind === 'professional' ? resource.id : undefined,
    resource.kind === 'cabinet' ? resource.id : undefined)
}

watch(isModalOpen, (open) => {
  if (!open) {
    initialPatientId.value = undefined
    initialPlanId.value = undefined
  }
})

function retryAgenda() {
  if (!timezone.value) void clinic.fetchClinic()
  else void reloadActiveView()
}

async function reloadActiveView(background = false) {
  if (!ready.value || !timezone.value) return []
  const first = weekly.value ? monday.value : currentDate.value
  return fetchAppointments(first, weekly.value ? addDays(first, 6) : first, background)
}

useDataBus().on('agenda', () => reloadActiveView())

function clearHighlight() {
  highlightedAppointmentId.value = null
  if (route.query.highlight) void router.replace({ query: { ...route.query, highlight: undefined } })
}

// The date, view and optional highlighted visit survive a round trip to
// the patient chart. Booking parameters are consumed once, even on cancel.
function navigateDay(day: Date, view: string = viewMode.value, highlight?: string) {
  void router.replace({ query: { date: formatLocalDate(day), view, highlight } })
}

function shiftDate(direction: number) {
  navigateDay(addDays(currentDate.value, direction * (weekly.value ? 7 : 1)))
}

async function applyLocation() {
  // On hard reload, the clinic arrives after the server-rendered page.
  // Do not request or offer to book a guessed day in the browser's zone.
  if (!mounted.value || !timezone.value) return
  const query = route.query
  const nextView = views.value.find(option => option.value === query.view)?.value || 'list'
  const day = agendaDay(query.date) ?? clinicNow(timezone.value)
  const changed = !ready.value || formatLocalDate(day) !== dateKey.value || nextView !== viewMode.value
  if (nextView !== viewMode.value) clearFilters()
  if (changed) {
    viewMode.value = nextView as ViewMode
    currentDate.value = day
  }
  highlightedAppointmentId.value = typeof query.highlight === 'string' ? query.highlight : null
  if (highlightedAppointmentId.value) clearFilters()
  ready.value = true
  const loaded = changed ? reloadActiveView() : Promise.resolve(appointments.value)
  const booking = query.new === '1' || typeof query.patient_id === 'string'
  if (booking || query.open === '1') {
    const rows = await loaded
    if (query !== route.query) return
    if (booking && canWrite.value) {
      initialPatientId.value = typeof query.patient_id === 'string' ? query.patient_id : undefined
      initialPlanId.value = typeof query.plan_id === 'string' ? query.plan_id : undefined
      openCreateModal()
    } else if (booking) {
      toast.add({ title: t('appointments.schedule.noPermission'), color: 'error' })
    } else {
      const apt = rows.find(row => row.id === highlightedAppointmentId.value)
      if (apt) openAppointment(apt)
      else if (!loadError.value) toast.add({ title: t('appointments.schedule.notFound'), color: 'warning' })
    }
    void router.replace({ query: { date: dateKey.value, view: viewMode.value, highlight: query.highlight } })
  }
}

watch(() => route.fullPath, () => {
  if (route.path === '/appointments') void applyLocation()
})
watch(timezone, () => {
  if (!timezone.value) ready.value = false
  else if (!ready.value || !agendaDay(route.query.date)) void applyLocation()
})
watch(isMobile, (mobile) => {
  if (!ready.value) return
  if (mobile && (weekly.value || viewMode.value === 'kanban')) navigateDay(currentDate.value, 'list')
  if (viewMode.value === 'day') clearFilters()
})

// Scope the notes watcher to the page. A global "wired" flag outlived
// its component and disabled all future refreshes after navigation.
watch(appointments, (rows) => {
  if (ready.value) void notes.fetchFor(rows.map(a => a.id))
})

async function handleSaved(apt: Appointment) {
  const savedDate = agendaDay(apt.start_time.slice(0, 10))
  if (!savedDate) return
  clearFilters()
  if (dateKey.value === formatLocalDate(savedDate) && viewMode.value === 'list') {
    navigateDay(savedDate, 'list', apt.id)
    await reloadActiveView(true)
  } else {
    navigateDay(savedDate, 'list', apt.id)
  }
}

async function reschedule(id: string, date: string, start: string, end: string, professionalId?: string) {
  const apt = appointments.value.find(a => a.id === id)
  if (!apt || !canWrite.value || moving.value || isTerminal(apt.status)) return
  const newEnd = endTimestamp(date, end)
  if (!newEnd || newEnd <= `${date}T${start}:00`) {
    toast.add({ title: t('appointments.schedule.timeError'), color: 'error' })
    return
  }
  const overlaps = countAppointmentOverlaps(appointments.value, {
    appointmentId: id, date, startTime: start, endTime: end,
    professionalId: professionalId ?? apt.professional_id, cabinet: apt.cabinet
  })
  if ((overlaps.sameProfessional || overlaps.sameCabinet)
    && !window.confirm(`${t('appointments.overlapWarning')}. ${t('appointments.schedule.conflictConfirm')}`)) return
  moving.value = true
  try {
    await updateAppointment(id, {
      start_time: `${date}T${start}:00`,
      end_time: newEnd,
      professional_id: professionalId
    })
    toast.add({ title: t('appointments.updated'), color: 'success' })
  } catch (error) {
    const conflict = (error as { statusCode?: number }).statusCode === 409
    toast.add({ title: t(conflict ? 'appointments.conflict' : 'common.serverError'), color: 'error' })
  } finally {
    moving.value = false
    await reloadActiveView(true)
  }
}

function resize(id: string, end: string) {
  const apt = appointments.value.find(a => a.id === id)
  if (apt) void reschedule(id, apt.start_time.slice(0, 10), apt.start_time.slice(11, 16), end)
}

function syncVisibleDay() {
  if (document.visibilityState !== 'visible' || isModalOpen.value || moving.value || isLoading.value || weekly.value) return
  if (!agendaDay(route.query.date) && dateKey.value !== formatLocalDate(clinicNow(timezone.value))) {
    void applyLocation()
    return
  }
  void reloadActiveView(true)
}

let poll: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  mounted.value = true
  void fetchProfessionals()
  void applyLocation()
  document.addEventListener('visibilitychange', syncVisibleDay)
  poll = setInterval(syncVisibleDay, 30_000)
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', syncVisibleDay)
  clearInterval(poll)
})
</script>

<template>
  <section class="flex min-w-0 flex-col gap-4">
    <header class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-display text-default">
        {{ t('appointments.title') }}
      </h1>
      <div class="flex items-center gap-2">
        <UButton
          color="neutral"
          variant="outline"
          icon="i-lucide-refresh-cw"
          :aria-label="t('appointments.schedule.refresh')"
          :title="t('appointments.schedule.refresh')"
          :loading="isLoading"
          class="min-h-10 min-w-10 justify-center"
          @click="retryAgenda"
        />
        <UButton
          v-if="canWrite"
          icon="i-lucide-plus"
          class="min-h-10"
          :disabled="!ready"
          @click="openCreateModal()"
        >
          {{ t('appointments.create') }}
        </UButton>
      </div>
    </header>

    <USkeleton
      v-if="!ready"
      class="h-10 w-full max-w-lg rounded-lg"
    />
    <div
      v-else
      class="flex flex-wrap items-center justify-between gap-3"
    >
      <div
        v-if="!showSlots"
        class="flex max-w-full flex-wrap items-center gap-1.5"
      >
        <UButton
          color="neutral"
          variant="outline"
          class="min-h-10"
          @click="navigateDay(clinicNow(timezone))"
        >
          {{ t('appointments.today') }}
        </UButton>
        <UButton
          variant="ghost"
          color="neutral"
          icon="i-lucide-chevron-left"
          class="min-h-10"
          :aria-label="t(weekly ? 'appointments.prevWeek' : 'common.previous')"
          @click="shiftDate(-1)"
        />
        <div class="min-w-0">
          <DatePickerField
            :model-value="dateKey"
            @update:model-value="(v: string) => navigateDay(agendaDay(v) || currentDate)"
          />
        </div>
        <UButton
          variant="ghost"
          color="neutral"
          icon="i-lucide-chevron-right"
          class="min-h-10"
          :aria-label="t(weekly ? 'appointments.nextWeek' : 'common.next')"
          @click="shiftDate(1)"
        />
        <span
          v-if="!weekly"
          class="hidden text-sm capitalize text-muted lg:inline"
        >{{ currentDate.toLocaleDateString(locale, { weekday: 'long' }) }}</span>
      </div>
      <SegmentedControl
        :model-value="viewMode"
        :options="views"
        :full-width="isMobile"
        class="max-w-full"
        @update:model-value="(v: string) => navigateDay(currentDate, v)"
      />
    </div>

    <div class="overflow-hidden rounded-xl border border-default bg-surface shadow-xs">
      <div
        v-if="!showSlots"
        class="flex flex-wrap items-center gap-2 border-b border-default bg-elevated/30 p-3"
      >
        <UInput
          v-if="viewMode === 'list'"
          v-model="search"
          type="search"
          icon="i-lucide-search"
          class="min-w-0 flex-[1_1_14rem]"
          :placeholder="t('appointments.schedule.search')"
          :aria-label="t('appointments.schedule.search')"
        />
        <USelect
          v-if="viewMode === 'list'"
          v-model="selectedStatus"
          :items="statusOptions"
          :aria-label="t('appointments.status.label')"
          class="min-w-0 flex-[1_1_9rem] lg:max-w-48"
        />
        <USelect
          v-if="professionalOptions.length"
          v-model="selectedProfessionals"
          multiple
          icon="i-lucide-stethoscope"
          :items="professionalOptions"
          :placeholder="t('appointments.schedule.allDoctors')"
          :aria-label="t('appointments.professional')"
          class="min-w-0 flex-[1_1_10rem] lg:max-w-52"
        />
        <USelect
          v-if="cabinetOptions.length"
          v-model="selectedCabinets"
          multiple
          icon="i-lucide-door-open"
          :items="cabinetOptions"
          :placeholder="t('appointments.schedule.allRooms')"
          :aria-label="t('appointments.cabinet')"
          class="min-w-0 flex-[1_1_9rem] lg:max-w-48"
        />
        <UButton
          v-if="viewMode === 'list' && showMine"
          :variant="mine ? 'soft' : 'ghost'"
          :color="mine ? 'primary' : 'neutral'"
          :aria-pressed="mine"
          icon="i-lucide-user-round"
          @click="mine = !mine"
        >
          {{ t('appointments.schedule.mine') }}
        </UButton>
        <UButton
          v-if="filtered"
          variant="ghost"
          color="neutral"
          icon="i-lucide-filter-x"
          :aria-label="t('appointments.schedule.clear')"
          :title="t('appointments.schedule.clear')"
          @click="clearFilters"
        />
      </div>
      <UAlert
        v-if="clinicUnavailable || (loadError && !isLoading)"
        icon="i-lucide-triangle-alert"
        color="error"
        variant="subtle"
        :title="t('appointments.loadError')"
        :actions="[{ label: t('common.retry'), color: 'error', variant: 'soft', onClick: retryAgenda }]"
      />
      <div
        v-else-if="!ready || isLoading"
        class="grid gap-3 p-4"
        aria-busy="true"
      >
        <USkeleton
          v-for="i in 4"
          :key="i"
          class="h-16 w-full rounded-lg"
        />
      </div>
      <AppointmentDayList
        v-else-if="viewMode === 'list'"
        :appointments="filteredAppointments"
        :filtered="filtered"
        :highlighted-appointment-id="highlightedAppointmentId"
        @appointment-click="openAppointment"
        @highlight-cleared="clearHighlight"
        @clear="clearFilters"
      />
      <div
        v-else
        class="h-[max(32rem,calc(100dvh-19rem))] min-w-0 md:p-3"
      >
        <AppointmentMobileDayView
          v-if="showSlots"
          :appointments="filteredAppointments"
          :professionals="professionalsWithColors"
          :cabinets="clinic.cabinets.value.filter(c => c.is_active !== false)"
          :current-date="currentDate"
          :highlighted-appointment-id="highlightedAppointmentId"
          @appointment-click="openAppointment"
          @date-change="(d) => navigateDay(d)"
          @create-at="(d) => openCreateModal(d)"
          @free-slot-tap="handleFreeSlotTap"
          @highlight-cleared="clearHighlight"
        />
        <AppointmentCalendar
          v-else-if="weekly"
          :appointments="filteredAppointments"
          :cabinets="clinic.cabinets.value"
          :professionals="professionalsWithColors"
          :current-week-start="monday"
          :highlighted-appointment-id="highlightedAppointmentId"
          @slot-click="openCreateModal"
          @slot-drag-create="openCreateModal"
          @appointment-click="openAppointment"
          @appointment-move="reschedule"
          @appointment-resize="resize"
          @highlight-cleared="clearHighlight"
        />
        <AppointmentDailyView
          v-else-if="viewMode === 'day'"
          :appointments="filteredAppointments"
          :professionals="shownProfessionals"
          :current-date="currentDate"
          :highlighted-appointment-id="highlightedAppointmentId"
          @slot-click="(id, start) => openCreateModal(currentDate, start, undefined, id)"
          @slot-drag-create="(id, start, end) => openCreateModal(currentDate, start, end, id)"
          @appointment-click="openAppointment"
          @appointment-move="(id, pro, start, end) => reschedule(id, dateKey, start, end, pro)"
          @appointment-resize="resize"
          @highlight-cleared="clearHighlight"
        />
        <AppointmentKanbanView
          v-else
          :appointments="filteredAppointments"
          :cabinets="clinic.cabinets.value"
          :professionals="professionalsWithColors"
          :current-date="currentDate"
          :professional-filter="selectedProfessionals.length === 1 ? selectedProfessionals[0] : null"
          @appointment-click="openAppointment"
          @professional-filter="(id) => selectedProfessionals = id ? [id] : []"
        />
      </div>
    </div>

    <AppointmentModal
      v-model:open="isModalOpen"
      :appointment="selectedAppointment"
      :initial-date="initialDate"
      :initial-time="initialTime"
      :initial-end-time="initialEndTime"
      :initial-professional-id="initialProfessionalId"
      :initial-cabinet="initialCabinet"
      :initial-patient-id="initialPatientId"
      :initial-plan-id="initialPlanId"
      :existing-appointments="appointments"
      @saved="handleSaved"
    />
    <CompletionFollowupHost />
  </section>
</template>
