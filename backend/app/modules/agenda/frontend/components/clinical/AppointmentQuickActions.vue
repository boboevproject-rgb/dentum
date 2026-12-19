<script setup lang="ts">
import { PERMISSIONS } from '~~/app/config/permissions'
import { clinicToday } from '~~/app/utils/wallClock'
import { canCompleteVisit } from '../../utils/clinicalAccess'
import type { Appointment } from '~~/app/types'
import type { TransitionDescriptor } from '../../composables/useAppointmentStatus'

const props = defineProps<{
  appointment: Appointment
  /** Compact icon-only button (for calendar/daily cards). Default: icon button. */
  dense?: boolean
  primary?: boolean
}>()

const emit = defineEmits<{
  transitioned: [appointment: Appointment, to: TransitionDescriptor['to']]
  failed: [err: unknown]
}>()

const { t } = useI18n()
const toast = useToast()
const { transition, assignCabinet } = useAppointments()
const { can } = usePermissions()
const { currentClinic } = useClinicState()
const canWrite = computed(() => can(PERMISSIONS.appointments.write))
const cabinets = computed(() => (currentClinic.value?.cabinets || [])
  .filter(c => c.is_active !== false)
  .map(c => ({ label: c.name, value: c.id })))
const selectedCabinetId = ref<string>()
const needsCabinet = computed(() => pendingDescriptor.value?.to === 'in_treatment')
const { nextTransitions, statusIcon } = useAppointmentStatus()

const isBusy = ref(false)
const pendingDescriptor = ref<TransitionDescriptor | null>(null)
const pendingNote = ref('')
const showCheckinQr = ref(false)

const canCheckin = computed(
  () => props.appointment.status === 'scheduled' || props.appointment.status === 'confirmed'
)

// Post-completion follow-up modal is hosted once at the agenda page
// level (`CompletionFollowupHost.vue`) so it stays consistent across
// the dropdown path and the kanban drag-drop path.
const completionFollowup = useCompletionFollowup()

const transitions = computed(() => nextTransitions(props.appointment.status)
  .filter(tr => tr.to !== 'completed' || canCompleteVisit(props.appointment.treatments, can)))
const primaryAction = computed(() => {
  if (!props.primary || !canWrite.value) return
  if (props.appointment.start_time.slice(0, 10) > clinicToday(currentClinic.value?.timezone)) {
    return transitions.value.find(tr => tr.to === 'confirmed')
  }
  return transitions.value.find(tr => !tr.destructive)
})

function choose(tr: TransitionDescriptor) {
  if (isBusy.value || !canWrite.value) return
  if (tr.destructive || (tr.to === 'in_treatment' && !props.appointment.cabinet_id)) {
    pendingDescriptor.value = tr
    selectedCabinetId.value = undefined
    pendingNote.value = ''
  } else {
    void runTransition(tr)
  }
}

function dropdownItems() {
  const items: Array<{
    label: string
    icon?: string
    color?: 'error'
    onSelect: () => void
  }> = []
  if (canCheckin.value) {
    items.push({
      label: t('appointments.checkin.qr'),
      icon: 'i-lucide-qr-code',
      onSelect: () => {
        showCheckinQr.value = true
      }
    })
  }
  transitions.value.forEach((tr) => {
    items.push({
      label: t(tr.labelKey),
      icon: tr.icon,
      color: tr.destructive ? ('error' as const) : undefined,
      onSelect: () => choose(tr)
    })
  })
  return items
}

async function runTransition(tr: TransitionDescriptor, note?: string) {
  if (!canWrite.value || isBusy.value || !transitions.value.some(item => item.to === tr.to)) return
  isBusy.value = true
  try {
    if (tr.to === 'in_treatment' && !props.appointment.cabinet_id) {
      if (!selectedCabinetId.value) return
      await assignCabinet(props.appointment.id, selectedCabinetId.value)
    }
    const updated = await transition(props.appointment.id, tr.to, note?.trim() || undefined)
    emit('transitioned', updated, tr.to)
    if (tr.to === 'completed') completionFollowup.trigger(updated)
    toast.add({ title: t(`appointments.status.${updated.status}`), color: 'success' })
  } catch (err) {
    toast.add({ title: t('appointments.transitionFailed'), color: 'error' })
    emit('failed', err)
  } finally {
    isBusy.value = false
  }
}

function confirmPending() {
  if (!pendingDescriptor.value) return
  const tr = pendingDescriptor.value
  const note = pendingNote.value
  pendingDescriptor.value = null
  void runTransition(tr, note)
}

function cancelPending() {
  pendingDescriptor.value = null
  pendingNote.value = ''
}

const confirmMessage = computed(() => {
  if (!pendingDescriptor.value) return ''
  if (pendingDescriptor.value.to === 'no_show') {
    return t('appointments.confirmNoShowMessage')
  }
  return t('appointments.confirmCancelMessage')
})
</script>

<template>
  <UButton
    v-if="primaryAction"
    :data-testid="`agenda-${primaryAction.to}`"
    :icon="primaryAction.icon"
    :loading="isBusy"
    class="min-h-10"
    variant="soft"
    @click.stop="choose(primaryAction)"
  >
    {{ t(primaryAction.labelKey) }}
  </UButton>
  <UDropdownMenu
    v-if="canWrite && transitions.length"
    :items="dropdownItems()"
    :ui="{ content: 'min-w-56' }"
  >
    <UButton
      :icon="props.dense ? statusIcon(props.appointment.status) : 'i-lucide-ellipsis'"
      :class="{ 'min-h-10 min-w-10 justify-center': primary }"
      :size="props.dense ? 'xs' : 'sm'"
      color="neutral"
      variant="ghost"
      data-testid="agenda-actions"
      :aria-label="t('appointments.actionsMenu')"
      :loading="isBusy"
      :disabled="isBusy"
      @click.stop
    />
  </UDropdownMenu>

  <UModal
    :open="!!pendingDescriptor"
    :title="t(needsCabinet ? 'appointments.cabinetAssignment.assign' : 'appointments.confirmTransitionTitle')"
    @update:open="(v: boolean) => { if (!v) cancelPending() }"
  >
    <template #body>
      <div class="space-y-3 p-4">
        <p class="text-sm font-semibold">
          {{ appointment.start_time.slice(11, 16) }} · {{ appointment.patient?.first_name }} {{ appointment.patient?.last_name }}
        </p>
        <p class="text-sm text-default">
          {{ needsCabinet ? t('appointments.cabinetAssignment.requiredForTreatment') : confirmMessage }}
        </p>
        <USelect
          v-if="needsCabinet"
          v-model="selectedCabinetId"
          :aria-label="t('appointments.cabinet')"
          :placeholder="t('appointments.schedule.selectRoom')"
          :items="cabinets"
          class="w-full"
        />
        <UFormField :label="t('appointments.noteLabel')">
          <UTextarea
            v-model="pendingNote"
            :rows="2"
            :maxlength="500"
          />
        </UFormField>
      </div>
    </template>
    <template #footer>
      <div class="flex justify-end gap-2 p-2">
        <UButton
          color="neutral"
          variant="ghost"
          @click="cancelPending"
        >
          {{ t('actions.cancel') }}
        </UButton>
        <UButton
          :color="needsCabinet ? 'primary' : 'error'"
          :disabled="needsCabinet && !selectedCabinetId"
          :loading="isBusy"
          @click="confirmPending"
        >
          {{ pendingDescriptor ? t(pendingDescriptor.labelKey) : '' }}
        </UButton>
      </div>
    </template>
  </UModal>

  <!-- Post-completion modal lives once in `CompletionFollowupHost`
       at the page level, not here. -->
  <CheckinQrDialog
    v-if="showCheckinQr"
    :appointment-id="props.appointment.id"
    :open="showCheckinQr"
    @close="showCheckinQr = false"
  />
</template>
