<script setup lang="ts">
import type {
  Appointment,
  AppointmentCreate,
  NotificationChannel,
  Patient,
  PlannedTreatmentItem,
  Surface
} from '~~/app/types'
import { PERMISSIONS } from '~~/app/config/permissions'
import { formatLocalDate, isoPartsToDateKey, parseIsoParts } from '../../utils/date'
import { clinicToday, parseWallClock } from '~~/app/utils/wallClock'
import { agendaDay, appointmentChanges, endTimestamp, patientChartLink, timeAfter } from '../../utils/scheduling'
import { protectedTreatmentIds } from '../../utils/clinicalAccess'
import { countAppointmentOverlaps } from '../../composables/countAppointmentOverlaps'
import { errorMessage } from '~~/app/utils/error'

const props = defineProps<{
  open: boolean
  appointment?: Appointment | null
  initialDate?: Date
  initialTime?: string
  initialEndTime?: string
  initialProfessionalId?: string
  /** Pre-fill the cabinet field (#61, mobile free-slot tap when track = cabinet). */
  initialCabinet?: string | null
  initialPatientId?: string
  /** Preselect this plan's pending treatments (treatment-plan flow, #207). */
  initialPlanId?: string
  existingAppointments?: Appointment[]
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  'saved': [appointment: Appointment]
}>()

const { t, locale } = useI18n()
const toast = useToast()
const auth = useAuth()
const clinic = useClinic()
const api = useApi()
const { can } = usePermissions()
const { isMobile } = useBreakpoint()
const { createAppointment, updateAppointment, listRange } = useAppointments()
const { isTerminal, statusLabel, statusIcon } = useAppointmentStatus()
const { fetchFor: refreshNotes } = useAppointmentNotesIndicator()
const edit = ref(false)
const showDetails = computed(() => props.appointment && !edit.value)
const canEdit = computed(() => can(PERMISSIONS.appointments.write) && (!props.appointment || !isTerminal(props.appointment.status)))
const canSend = computed(() => can(PERMISSIONS.notifications.send))
const initialDataLoaded = ref(false)
const formError = ref('')
const timeLabel = computed(() => {
  const apt = props.appointment
  if (!apt) return ''
  const day = parseWallClock(apt.start_time).toLocaleDateString(locale.value, { weekday: 'long', day: 'numeric', month: 'long' })
  return `${day} · ${apt.start_time.slice(11, 16)}–${apt.end_time.slice(11, 16)}`
})
const { professionals, fetchProfessionals } = useProfessionals()
const { fetchSettings, getAutoSendStatus } = useNotificationSettings()
const { buttonsForPatient, preferredChannel } = useClinicNotificationChannels()
const { sendConfirmation, sendReminder, sendCancellation, isSending: isSendingNotification } = useNotificationSend()
const scheduleAvailability = useScheduleAvailability()

// Sentinel value for the "assign later" cabinet option. Reka UI's
// SelectItem rejects empty strings (it reserves them for the
// placeholder state), so we round-trip this token and normalise it
// to null on submit.
const UNASSIGNED_CABINET = '__unassigned__'
const UNASSIGNED_ASSISTANT = '__unassigned__'

// Form state
const isSubmitting = ref(false)
const attemptedSave = ref(false)
const selectedPatient = ref<Patient | null>(null)
const selectedProfessionalId = ref<string>('')
const selectedAssistantId = ref<string>(UNASSIGNED_ASSISTANT)
const assistants = ref<Array<{ id: string, first_name: string, last_name: string }>>([])
// Create mode, auto-send OFF: the channel the confirmation goes out on.
// One control per clinic manual channel (issue #287); null = don't send.
const confirmationChannel = ref<NotificationChannel | null>(null)
const selectedTreatments = ref<PlannedTreatmentItem[]>([])
const lockedTreatmentIds = computed(() => protectedTreatmentIds(props.appointment?.treatments, can))
const formData = reactive({
  date: '',
  startTime: '09:00',
  duration: 30,
  cabinet: UNASSIGNED_CABINET
})

// Preserve the exact duration for off-grid appointments, drag selections
// and clinic-specific slots. Treatment prices convey no timing information.
const initialDuration = ref(30)
const durationOptions = computed(() => [...new Set([15, 30, 45, 60, 90, 120, initialDuration.value])]
  .sort((a, b) => a - b)
  .map(value => ({ value, label: t('common.durationMinutes', { value }) })))
const endTimeLabel = computed(() => timeAfter(formData.startTime, formData.duration))
const isEditMode = computed(() => !!props.appointment)

// Cabinet options from clinic. Leading "assign later" entry (#51) —
// cabinets are optional at booking and decided at check-in.
const cabinetOptions = computed(() => {
  const assignLater = {
    value: UNASSIGNED_CABINET,
    label: t('appointments.cabinetAssignment.assignLater')
  }
  return [
    assignLater,
    ...clinic.cabinets.value.filter(cab => cab.is_active !== false || cab.name === props.appointment?.cabinet).map(cab => ({
      value: cab.name,
      label: cab.name
    }))
  ]
})

// Professional options
const professionalOptions = computed(() => {
  return professionals.value.map(prof => ({
    value: prof.id,
    label: `${prof.first_name} ${prof.last_name}`
  }))
})

const assistantOptions = computed(() => [
  { value: UNASSIGNED_ASSISTANT, label: t('appointments.assistantUnassigned') },
  ...assistants.value.map(assistant => ({
    value: assistant.id,
    label: `${assistant.first_name} ${assistant.last_name}`.trim()
  }))
])

async function fetchAssistants() {
  try {
    const response = await api.get<{ data: Array<{ id: string, first_name: string, last_name: string }> }>(
      '/api/v1/agenda/appointment-assistants'
    )
    assistants.value = response.data
  } catch {
    assistants.value = []
  }
}

// Computed
const modalTitle = computed(() =>
  showDetails.value ? t('appointments.schedule.details') : isEditMode.value ? t('appointments.edit') : t('appointments.create')
)

// Send menu in edit mode — Nuxt UI v4 uses an items-prop API instead
// of <UDropdownMenuItem> children. One group per clinic manual channel
// the patient can actually receive (issue #287); items are the
// notification types the staff can (re)send on that channel.
const sendMenuItems = computed(() => {
  const apt = props.appointment
  if (!canSend.value || !apt?.id || !apt.patient_id || ['completed', 'no_show'].includes(apt.status)) return []
  const appointmentId = apt.id
  const patientId = apt.patient_id
  const groups: { label: string, icon: string, onSelect: () => void }[][] = []
  for (const btn of buttonsForPatient(apt.patient)) {
    if (btn.disabled) continue
    const channel = btn.channel
    const channelLabel = t(`notifications.channels.${channel}`)
    const group = [
      {
        label: t('appointments.resendConfirmationVia', { channel: channelLabel }),
        icon: 'i-lucide-check-circle',
        onSelect: () => { sendConfirmation(appointmentId, patientId, channel) }
      },
      {
        label: t('appointments.sendReminderVia', { channel: channelLabel }),
        icon: 'i-lucide-clock',
        onSelect: () => { sendReminder(appointmentId, patientId, channel) }
      }
    ]
    // Cancellation notice is only meaningful once the visit is cancelled.
    if (apt.status === 'cancelled') {
      group.splice(0, group.length, {
        label: t('appointments.sendCancellationVia', { channel: channelLabel }),
        icon: 'i-lucide-calendar-x',
        onSelect: () => { sendCancellation(appointmentId, patientId, channel) }
      })
    }
    groups.push(group)
  }
  return groups
})

const hasSendMenu = computed(() => sendMenuItems.value.length > 0)

const canSave = computed(() => {
  // Cabinet is optional (#51) — only patient + date + start time +
  // professional are required to book.
  return Boolean(initialDataLoaded.value && canEdit.value && selectedPatient.value && agendaDay(formData.date)
    && endTimeLabel.value && selectedProfessionalId.value
    && !(props.appointment?.status === 'in_treatment' && formData.cabinet === UNASSIGNED_CABINET))
})

// Notification computed properties
const autoSendEnabled = computed(() => getAutoSendStatus('appointment_confirmation'))

// Create mode: one control per manual channel; disabled entries stay
// visible so reception sees why a channel is off (no email / no phone).
const confirmationButtons = computed(() => buttonsForPatient(selectedPatient.value))

function channelDisabledReason(reason?: 'no_email' | 'no_phone' | 'channel_not_manual'): string | undefined {
  if (reason === 'no_email') return t('notifications.channels.noEmail')
  if (reason === 'no_phone') return t('notifications.channels.noPhone')
  return undefined
}

// Default the confirmation channel to the clinic preference (falling
// back to the first channel the patient can receive) whenever the
// patient changes in create mode.
function resetConfirmationDefault() {
  const enabled = confirmationButtons.value.filter(b => !b.disabled)
  const preferred = enabled.find(b => b.channel === preferredChannel.value)
  confirmationChannel.value = (preferred ?? enabled[0])?.channel ?? null
}

watch(selectedPatient, (patient, previous) => {
  if (initialDataLoaded.value && patient?.id !== previous?.id) {
    selectedTreatments.value = []
    formError.value = ''
  }
  if (!isEditMode.value) resetConfirmationDefault()
})

function overlapWarning(rows: readonly Appointment[]) {
  const overlaps = countAppointmentOverlaps(rows, {
    appointmentId: props.appointment?.id || '',
    date: formData.date,
    startTime: formData.startTime,
    endTime: endTimeLabel.value,
    professionalId: selectedProfessionalId.value,
    cabinet: formData.cabinet === UNASSIGNED_CABINET ? null : formData.cabinet
  })
  return [
    overlaps.sameProfessional && t('appointments.overlapProfessional', { count: overlaps.sameProfessional }),
    overlaps.sameCabinet && t('appointments.overlapCabinet', { count: overlaps.sameCabinet })
  ].filter(Boolean).join(' · ')
}

const previewWarning = computed(() => initialDataLoaded.value && endTimeLabel.value
  ? overlapWarning(props.existingAppointments || [])
  : '')

watch(() => props.open, (open) => {
  edit.value = false
  if (!open && props.appointment?.id) {
    void refreshNotes((props.existingAppointments || [props.appointment]).map(a => a.id))
  }
})

// A close/reopen while loading must never let an old patient populate
// another patient's form. Do not mount any selectors until ready.
watch([() => props.open, edit], async ([open], _, onCleanup) => {
  let stale = false
  onCleanup(() => {
    stale = true
  })
  initialDataLoaded.value = false
  attemptedSave.value = false
  formError.value = ''
  selectedPatient.value = null
  selectedTreatments.value = []
  if (!open || showDetails.value || !canEdit.value) return

  // Fetch professionals always. Notification settings only if the user
  // has permission to read them — receptionists don't, and unconditional
  // fetching produced "Access denied" / "Error loading settings" toasts
  // every time they opened the modal. When skipped, getAutoSendStatus
  // falls back to its sensible default (auto-send on).
  const tasks: Array<Promise<unknown>> = [fetchProfessionals(), fetchAssistants()]
  if (can(PERMISSIONS.notifications.settingsRead)) {
    tasks.push(fetchSettings())
  }
  await Promise.all(tasks)
  if (stale) return

  if (props.appointment) {
    // Edit mode - populate from appointment
    const apt = props.appointment
    selectedPatient.value = apt.patient || null
    selectedProfessionalId.value = apt.professional_id
    selectedAssistantId.value = apt.assistant_id ?? UNASSIGNED_ASSISTANT
    formData.date = apt.start_time.split('T')[0] ?? ''
    formData.startTime = apt.start_time.split('T')[1]?.substring(0, 5) ?? '09:00'
    // null cabinet (#51) maps to the "assign later" option.
    formData.cabinet = apt.cabinet ?? UNASSIGNED_CABINET

    // Map each AppointmentTreatmentBrief into a PlannedTreatmentItem shape so the
    // shared selector can render it. The Treatment.id is not available in the
    // brief, so we leave treatment_id empty; it is only used server-side when
    // submitting, and the selector keys off the PlannedTreatmentItem.id.
    if (apt.treatments && apt.treatments.length > 0) {
      selectedTreatments.value = apt.treatments.map((t): PlannedTreatmentItem => ({
        id: t.planned_item_id,
        clinic_id: apt.clinic_id,
        treatment_plan_id: t.plan_id || '',
        treatment_id: '',
        sequence_order: 0,
        status: t.planned_item_status,
        completed_without_appointment: false,
        completed_at: undefined,
        completed_by: undefined,
        notes: undefined,
        created_at: '',
        updated_at: '',
        treatment: {
          id: '',
          clinical_type: 'crown',
          scope: 'tooth',
          arch: null,
          status: 'planned',
          catalog_item_id: t.catalog_item_id,
          price_snapshot: t.default_price ? String(t.default_price) : null,
          teeth: t.tooth_number
            ? [{
                tooth_number: t.tooth_number,
                role: null,
                surfaces: (t.surfaces as Surface[] | undefined) ?? null
              }]
            : []
        },
        catalog_item: t.catalog_item_id
          ? {
              id: t.catalog_item_id,
              internal_code: t.internal_code,
              names: t.names,
              default_price: t.default_price != null ? String(t.default_price) : null
            }
          : undefined
      }))
    } else {
      selectedTreatments.value = []
    }

    formData.duration = Math.round((Date.parse(apt.end_time) - Date.parse(apt.start_time)) / 60000)
  } else {
    // Create mode - use initial values
    selectedAssistantId.value = UNASSIGNED_ASSISTANT
    if (props.initialDate) {
      formData.date = formatLocalDate(props.initialDate)
    } else {
      formData.date = clinicToday(clinic.currentClinic.value?.timezone)
    }

    if (props.initialTime) {
      formData.startTime = props.initialTime
    } else {
      formData.startTime = '09:00'
    }

    // Set professional - use initialProfessionalId, current user if professional, or first available
    if (props.initialProfessionalId) {
      selectedProfessionalId.value = props.initialProfessionalId
    } else {
      // Check if current user is a professional
      const currentUserId = auth.user.value?.id
      const isCurrentUserProfessional = professionals.value.some(p => p.id === currentUserId)
      if (isCurrentUserProfessional && currentUserId) {
        selectedProfessionalId.value = currentUserId
      } else {
        selectedProfessionalId.value = professionals.value[0]?.id || ''
      }
    }

    // Pre-select patient if initialPatientId provided
    if (props.initialPatientId) {
      try {
        const response = await api.get<{ data: Patient }>(`/api/v1/patients/${props.initialPatientId}`)
        if (stale) return
        selectedPatient.value = response.data
      } catch {
        if (stale) return
        formError.value = t('appointments.schedule.invalidPatient')
        selectedPatient.value = null
      }
    } else {
      selectedPatient.value = null
    }
    if (props.initialEndTime) {
      const startParts = formData.startTime.split(':').map(Number)
      const endParts = props.initialEndTime.split(':').map(Number)
      const startMin = (startParts[0] ?? 9) * 60 + (startParts[1] ?? 0)
      const endMin = (endParts[0] ?? 9) * 60 + (endParts[1] ?? 0)
      const draggedMinutes = endMin - startMin
      formData.duration = draggedMinutes > 0 ? draggedMinutes : clinic.slotDuration.value
    } else {
      formData.duration = clinic.slotDuration.value || 30
    }
    // Default to unassigned (#51): the cabinet is decided at check-in.
    // Free-slot tap (#61) may pre-fill a cabinet when the user was
    // viewing a cabinet-track on mobile.
    if (props.initialCabinet) {
      const matchesClinicCabinet = clinic.cabinets.value.some(c => c.name === props.initialCabinet)
      formData.cabinet = matchesClinicCabinet ? props.initialCabinet : UNASSIGNED_CABINET
    } else {
      formData.cabinet = UNASSIGNED_CABINET
    }
    selectedTreatments.value = []
    // Reset the confirmation channel for create mode (clinic preference
    // first, then whatever the patient can receive).
    resetConfirmationDefault()
  }

  initialDuration.value = formData.duration
  await nextTick()
  if (!stale) initialDataLoaded.value = true
})

async function handleSave() {
  if (isSubmitting.value || !initialDataLoaded.value) return
  attemptedSave.value = true
  if (!canSave.value || !selectedPatient.value) {
    await nextTick()
    document.querySelector<HTMLElement>('[data-agenda-error]')?.focus()
    return
  }
  isSubmitting.value = true
  formError.value = ''

  try {
    const startTime = `${formData.date}T${formData.startTime}:00`
    const endTime = endTimestamp(formData.date, endTimeLabel.value)
    const day = agendaDay(formData.date)
    if (!day) return
    const apt = props.appointment
    const slotChanged = !apt || apt.start_time.slice(0, 16) !== startTime.slice(0, 16)
      || apt.end_time.slice(0, 16) !== endTime.slice(0, 16)
      || apt.professional_id !== selectedProfessionalId.value
      || (apt.cabinet ?? UNASSIGNED_CABINET) !== formData.cabinet
    if (slotChanged) {
      // Recheck the chosen day, including a move beyond the loaded range
      // or a booking just made by another receptionist.
      try {
        const warning = overlapWarning(await listRange(day, day))
        if (warning && !window.confirm(`${warning}\n${t('appointments.schedule.conflictConfirm')}`)) return
      } catch {
        formError.value = t('appointments.schedule.checkFailed')
        return
      }
    }

    // Schedules-module enforcement (UI-only). The composable is
    // 404-tolerant: if schedules is uninstalled it returns null and
    // we skip the check. Otherwise warn the user when the slot is
    // outside open hours and ask for confirmation.
    const availability = slotChanged && await scheduleAvailability.fetch({
      start: formData.date,
      end: formData.date,
      professional_id: selectedProfessionalId.value
    })
    if (availability) {
      // Compare wall-clock minutes against the clinic-TZ ranges instead
      // of routing both sides through ``new Date()``. The form values are
      // naive (browser-local) while ``r.start``/``r.end`` carry the clinic
      // offset (e.g. ``-04:00`` for an NY clinic), so comparing instants
      // shifted slots by the browser↔clinic gap and flagged in-hours
      // slots as outside hours when the two zones disagree. Mirrors the
      // wall-clock approach used by ``useCalendarBounds`` /
      // ``useBlockedSegments``.
      const [fh, fm] = formData.startTime.split(':').map(Number)
      const formStart = (fh ?? 0) * 60 + (fm ?? 0)
      const formEnd = formStart + formData.duration
      const conflict = availability.ranges.find((r) => {
        if (r.state === 'open') return false
        const sParts = parseIsoParts(r.start)
        const eParts = parseIsoParts(r.end)
        const sDate = isoPartsToDateKey(sParts)
        const eDate = isoPartsToDateKey(eParts)
        if (sDate !== formData.date && eDate !== formData.date) return false
        const rStart = sDate === formData.date ? sParts.hour * 60 + sParts.minute : 0
        const rEnd = eDate === formData.date ? eParts.hour * 60 + eParts.minute : 24 * 60
        return rStart < formEnd && rEnd > formStart
      })
      if (conflict) {
        const confirmed = window.confirm(t('schedules.availability.confirmOutside'))
        if (!confirmed) {
          isSubmitting.value = false
          return
        }
      }
    }

    // The "assign later" sentinel (#51) means no cabinet yet — normalise
    // to null so the API stores NULL and downstream UIs can identify
    // unassigned appointments unambiguously.
    const cabinetValue = formData.cabinet && formData.cabinet !== UNASSIGNED_CABINET
      ? formData.cabinet
      : null

    const appointmentData: AppointmentCreate = {
      patient_id: selectedPatient.value.id,
      professional_id: selectedProfessionalId.value,
      assistant_id: selectedAssistantId.value === UNASSIGNED_ASSISTANT ? null : selectedAssistantId.value,
      cabinet: cabinetValue,
      start_time: startTime,
      end_time: endTime,
      // An omitted key keeps the existing links, so when the user removed
      // the last linked item on edit, [] has to be sent to unlink it (#743).
      planned_item_ids: selectedTreatments.value.length > 0 || props.appointment?.treatments?.length
        ? selectedTreatments.value.map(t => t.id)
        : undefined
    }

    let savedAppointment: Appointment

    if (isEditMode.value && props.appointment) {
      const patch = appointmentChanges(props.appointment, appointmentData)
      if (Object.keys(patch).length === 0) {
        emit('update:open', false)
        return
      }
      savedAppointment = await updateAppointment(props.appointment.id, patch)
      toast.add({
        title: t('common.success'),
        description: t('appointments.updated'),
        color: 'success'
      })
    } else {
      savedAppointment = await createAppointment(appointmentData)
      toast.add({
        title: t('common.success'),
        description: t('appointments.created'),
        color: 'success'
      })

      // Explicit send only when auto-send is off and a channel is picked —
      // with auto-send on, the appointment.scheduled event drives it.
      if (canSend.value && !autoSendEnabled.value && confirmationChannel.value) {
        await sendConfirmation(
          savedAppointment.id,
          savedAppointment.patient_id || '',
          confirmationChannel.value
        )
      }
    }

    emit('saved', savedAppointment)
    emit('update:open', false)
  } catch (error: unknown) {
    const fetchError = error as { statusCode?: number }

    formError.value = fetchError.statusCode === 409
      ? t('appointments.conflict')
      : errorMessage(error, t('common.serverError'))
  } finally {
    isSubmitting.value = false
  }
}

function handleTransition(apt: Appointment) {
  emit('saved', apt)
  closeModal()
}

function closeModal() {
  if (!isSubmitting.value) emit('update:open', false)
}
</script>

<template>
  <UModal
    :open="open"
    :title="modalTitle"
    :description="showDetails ? timeLabel : undefined"
    :fullscreen="isMobile"
    :dismissible="!isSubmitting"
    :close="!isSubmitting"
    :ui="{ content: isMobile ? '' : 'max-w-2xl', footer: 'flex flex-wrap justify-end gap-2 pb-[max(1rem,env(safe-area-inset-bottom))]' }"
    @update:open="v => { if (!v) closeModal() }"
  >
    <template #body>
      <div
        v-if="showDetails && appointment"
        class="space-y-5"
      >
        <div class="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-default bg-elevated/40 p-4">
          <div class="min-w-0 space-y-1">
            <p class="break-words text-lg font-semibold text-default">
              {{ appointment.patient ? `${appointment.patient.last_name} ${appointment.patient.first_name}` : t('appointments.noPatient') }}
            </p>
            <p class="text-sm text-muted">
              {{ appointment.patient?.phone }}
            </p>
          </div>
          <UButton
            v-if="appointment.patient_id && can(PERMISSIONS.patients.read)"
            :to="patientChartLink(appointment)"
            variant="outline"
            color="neutral"
            icon="i-lucide-folder-open"
            @click="closeModal"
          >
            {{ t('appointments.openPatientFile') }}
          </UButton>
        </div>
        <dl class="grid grid-cols-1 gap-4 text-sm sm:grid-cols-2">
          <div>
            <dt class="mb-1 text-muted">
              {{ t('appointments.status.label') }}
            </dt>
            <dd>
              <UBadge
                :icon="statusIcon(appointment.status)"
                variant="subtle"
              >
                {{ statusLabel(appointment.status) }}
              </UBadge>
            </dd>
          </div>
          <div>
            <dt class="mb-1 text-muted">
              {{ t('appointments.cabinet') }}
            </dt>
            <dd class="font-medium">
              {{ appointment.cabinet || t('appointments.cabinetAssignment.unassigned') }}
            </dd>
          </div>
          <div>
            <dt class="mb-1 text-muted">
              {{ t('appointments.professional') }}
            </dt>
            <dd class="font-medium">
              {{ appointment.professional?.first_name }} {{ appointment.professional?.last_name }}
            </dd>
          </div>
          <div>
            <dt class="mb-1 text-muted">
              {{ t('appointments.assistant') }}
            </dt>
            <dd class="font-medium">
              {{ appointment.assistant ? `${appointment.assistant.first_name} ${appointment.assistant.last_name}` : t('appointments.assistantUnassigned') }}
            </dd>
          </div>
        </dl>
        <section v-if="appointment.treatment_type || appointment.treatments?.length">
          <h3 class="mb-2 font-semibold">
            {{ t('appointments.treatments') }}
          </h3>
          <p v-if="appointment.treatment_type">
            {{ appointment.treatment_type }}
          </p>
          <p
            v-for="item in appointment.treatments"
            :key="item.id"
            class="text-sm"
          >
            {{ item.tooth_number }} {{ item.names?.[locale] || item.names?.en || item.internal_code }}
          </p>
        </section>
        <ModuleSlot
          v-if="can('clinical_notes.notes.read')"
          name="appointment.detail.notes"
          :ctx="{ appointmentId: appointment.id, patientId: appointment.patient_id }"
        />
        <UDropdownMenu
          v-if="hasSendMenu"
          :items="sendMenuItems"
        >
          <UButton
            variant="ghost"
            icon="i-lucide-send"
            :loading="isSendingNotification"
          >
            {{ t('appointments.sendMessage') }}
          </UButton>
        </UDropdownMenu>
      </div>

      <div
        v-else-if="!initialDataLoaded"
        class="grid gap-4"
        aria-busy="true"
      >
        <USkeleton
          v-for="i of 3"
          :key="i"
          class="h-16 w-full"
        />
      </div>

      <fieldset
        v-else
        :disabled="isSubmitting"
        class="min-w-0 space-y-5"
      >
        <section class="space-y-2">
          <h3 class="font-semibold text-default">
            {{ t('appointments.patient') }}
          </h3>
          <p
            v-if="appointment?.patient"
            class="rounded-lg bg-elevated p-3 text-sm font-medium"
          >
            {{ appointment.patient.last_name }} {{ appointment.patient.first_name }}
          </p>
          <PatientVisualSelector
            v-else
            v-model="selectedPatient"
            in-modal
          />
          <p
            v-if="attemptedSave && !selectedPatient"
            role="alert"
            tabindex="-1"
            data-agenda-error
            class="text-sm text-error"
          >
            {{ t('appointments.selectPatient') }}
          </p>
        </section>

        <section class="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <UFormField
            :label="t('appointments.professional')"
            required
            class="sm:col-span-2"
          >
            <USelectMenu
              v-model="selectedProfessionalId"
              data-testid="agenda-professional"
              :items="professionalOptions"
              value-key="value"
              icon="i-lucide-stethoscope"
              :placeholder="t('appointments.selectProfessional')"
              :aria-label="t('appointments.professional')"
              class="w-full"
              size="lg"
            />
            <p
              v-if="!professionalOptions.length || (attemptedSave && !selectedProfessionalId)"
              role="alert"
              tabindex="-1"
              data-agenda-error
              class="mt-1 text-sm text-error"
            >
              {{ t(professionalOptions.length ? 'appointments.selectProfessional' : 'appointments.noProfessionals') }}
            </p>
          </UFormField>
          <UFormField :label="t('appointments.cabinet')">
            <USelect
              v-model="formData.cabinet"
              data-testid="agenda-room"
              :items="cabinetOptions"
              :aria-label="t('appointments.cabinet')"
              icon="i-lucide-door-open"
              size="lg"
              class="w-full"
            />
            <p
              v-if="appointment?.status === 'in_treatment' && formData.cabinet === UNASSIGNED_CABINET"
              role="alert"
              tabindex="-1"
              data-agenda-error
              class="mt-1 text-sm text-error"
            >
              {{ t('appointments.cabinetAssignment.requiredForTreatment') }}
            </p>
          </UFormField>
          <UFormField :label="t('appointments.assistant')">
            <USelect
              v-model="selectedAssistantId"
              data-testid="agenda-assistant"
              :items="assistantOptions"
              :aria-label="t('appointments.assistant')"
              icon="i-lucide-user-round-plus"
              size="lg"
              class="w-full"
            />
          </UFormField>
        </section>

        <section class="space-y-3 rounded-xl bg-elevated/50 p-3 sm:p-4">
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <UFormField
              :label="t('appointments.date')"
              required
            >
              <DatePickerField
                v-model="formData.date"
                size="lg"
                :invalid="attemptedSave && !formData.date"
              />
            </UFormField>
            <UFormField
              :label="t('appointments.startTime')"
              required
            >
              <TimePickerField
                v-model="formData.startTime"
                data-testid="agenda-start"
                :step="clinic.slotDuration.value"
                size="lg"
                :invalid="attemptedSave && !endTimeLabel"
              />
            </UFormField>
          </div>
          <div class="flex flex-wrap justify-between gap-2 text-sm">
            <span>{{ t('appointments.duration') }}</span>
            <span
              v-if="endTimeLabel"
              class="font-semibold text-primary-accent tabular-nums"
              aria-live="polite"
            >
              {{ t('appointments.schedule.end') }} · {{ endTimeLabel }}
            </span>
          </div>
          <div class="flex flex-wrap gap-2">
            <button
              v-for="d in durationOptions"
              :key="d.value"
              type="button"
              class="min-h-10 flex-auto rounded-lg border px-2 py-1 text-sm font-medium transition-colors"
              :class="formData.duration === d.value
                ? 'border-primary bg-primary/10 text-primary-accent'
                : 'border-default bg-surface text-default hover:bg-elevated'"
              :aria-pressed="formData.duration === d.value"
              @click="formData.duration = d.value"
            >
              {{ d.label }}
            </button>
          </div>
          <p
            v-if="!endTimeLabel"
            role="alert"
            tabindex="-1"
            data-agenda-error
            class="text-sm text-error"
          >
            {{ t('appointments.schedule.timeError') }}
          </p>
          <UAlert
            v-if="previewWarning"
            color="warning"
            variant="soft"
            icon="i-lucide-triangle-alert"
            :title="t('appointments.overlapWarning')"
            :description="previewWarning"
          />
        </section>

        <section
          v-if="selectedPatient && can(PERMISSIONS.treatmentPlans.read)"
          class="space-y-2"
        >
          <h3 class="text-sm font-semibold">
            {{ t('appointments.treatments') }}
          </h3>
          <PlannedTreatmentSelector
            :key="selectedPatient.id"
            v-model="selectedTreatments"
            :patient-id="selectedPatient.id"
            :locked-item-ids="lockedTreatmentIds"
            :preselect-plan-id="!appointment && selectedPatient.id === initialPatientId ? initialPlanId : undefined"
          />
        </section>
        <div
          v-if="canSend && !isEditMode && !autoSendEnabled && selectedPatient && confirmationButtons.length"
          class="flex flex-wrap items-center gap-3 text-sm text-muted"
        >
          <span>{{ t('appointments.sendConfirmationEmail') }}</span>
          <UCheckbox
            v-for="btn of confirmationButtons"
            :key="btn.channel"
            :model-value="confirmationChannel === btn.channel"
            :disabled="btn.disabled"
            :title="channelDisabledReason(btn.reason)"
            :label="t(`notifications.channels.${btn.channel}`)"
            @update:model-value="(v: boolean | 'indeterminate') => confirmationChannel = v === true ? btn.channel : null"
          />
        </div>
      </fieldset>
    </template>
    <template #footer>
      <template v-if="showDetails && appointment">
        <UButton
          v-if="canEdit"
          color="neutral"
          variant="outline"
          icon="i-lucide-pencil"
          class="me-auto min-h-10"
          @click="edit = true"
        >
          {{ t('appointments.edit') }}
        </UButton>
        <UButton
          v-else
          variant="outline"
          color="neutral"
          @click="closeModal"
        >
          {{ t('common.close') }}
        </UButton>
        <AppointmentQuickActions
          v-if="canEdit"
          primary
          :appointment="appointment"
          @transitioned="handleTransition"
        />
      </template>
      <template v-else>
        <p
          v-if="formError"
          role="alert"
          class="w-full text-sm text-error"
        >
          {{ formError }}
        </p>
        <UButton
          variant="ghost"
          color="neutral"
          :disabled="isSubmitting"
          size="lg"
          @click="appointment ? edit = false : closeModal()"
        >
          {{ t('common.cancel') }}
        </UButton>
        <UButton
          icon="i-lucide-check"
          size="lg"
          :loading="isSubmitting"
          :disabled="!initialDataLoaded"
          data-testid="agenda-save"
          @click="handleSave"
        >
          {{ t('common.save') }}
        </UButton>
      </template>
    </template>
  </UModal>
</template>
