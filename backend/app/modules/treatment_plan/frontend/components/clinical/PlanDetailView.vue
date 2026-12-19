<script setup lang="ts">
/**
 * PlanDetailView - Expanded view of a treatment plan
 *
 * Features:
 * - Odontogram with plan treatments highlighted
 * - Treatment list with hover linking
 * - Actions: activate, generate budget, add treatments
 * - Two-column layout on larger screens
 */

import { PERMISSIONS } from '~~/app/config/permissions'
import type { PlannedTreatmentItem, TreatmentPlanDetail } from '~~/app/types'

import ConfirmPlanModal from './modals/ConfirmPlanModal.vue'
import ClosePlanModal from './modals/ClosePlanModal.vue'
import ReactivatePlanModal from './modals/ReactivatePlanModal.vue'
import ContactLogModal from './modals/ContactLogModal.vue'
import { itemEffectivePrice } from '../../composables/useTreatmentPlans'

const props = withDefaults(defineProps<{
  plan: TreatmentPlanDetail
  patientId: string
  readonly?: boolean
  /** Standalone mode: show patient link */
  standalone?: boolean
}>(), {
  standalone: false
})

const emit = defineEmits<{
  'updated': []
  'generate-budget': []
  'schedule': []
  'cancelled': []
}>()

const { t, locale } = useI18n()
const toast = useToast()
const { can } = usePermissions()
const canWritePlan = computed(() => !props.readonly && can(PERMISSIONS.treatmentPlans.write))
const canSchedule = computed(() => can(PERMISSIONS.appointments.write) && props.plan.status === 'active')
const canReadChart = computed(() => can(PERMISSIONS.odontogram.read) && can(PERMISSIONS.odontogram.treatmentsRead))
const canEditChart = computed(() => canReadChart.value && can(PERMISSIONS.odontogram.treatmentsWrite))

const {
  completeItem,
  completeSession,
  cancelSession,
  removeItem,
  reorderItems,
  changeItemDoctor,
  updatePlan,
  deletePlan,
  loading,
  confirmPlan,
  closePlan,
  reactivatePlan,
  logContact
} = useTreatmentPlans()

// ============================================================================
// Workflow modals — owned by this view so any parent (standalone page,
// patient ficha clinical tab, sidebar mini-views) gets the same flow
// without re-wiring events.
// ============================================================================

const showConfirmModal = ref(false)
const showCloseModal = ref(false)
const showReactivateModal = ref(false)
const showContactLogModal = ref(false)
const showEditPlanModal = ref(false)
const showDeletePlanModal = ref(false)
const editedTitle = ref('')
const planTitle = computed(() => props.plan.title?.trim() || '')
const titleChanged = computed(() => editedTitle.value.trim() !== planTitle.value)
const transitioning = ref(false)

const planSummary = computed(() => {
  const total = props.plan.items.reduce((acc, item) => acc + (itemEffectivePrice(item) ?? 0), 0)
  return {
    number: props.plan.plan_number,
    count: props.plan.items.length,
    total
  }
})

async function refreshPlan() {
  emit('updated')
  await nextTick()
}

async function onConfirmPlan() {
  if (!canWritePlan.value || !can(PERMISSIONS.treatmentPlans.confirm)) return
  transitioning.value = true
  try {
    const result = await confirmPlan(props.plan.id)
    if (result) {
      showConfirmModal.value = false
      await refreshPlan()
    }
  } finally {
    transitioning.value = false
  }
}

async function onClosePlanSubmit(payload: { closure_reason: string, closure_note?: string }) {
  if (!canWritePlan.value || !can(PERMISSIONS.treatmentPlans.close)) return
  transitioning.value = true
  try {
    const result = await closePlan(props.plan.id, payload)
    if (result) {
      showCloseModal.value = false
      await refreshPlan()
      emit('cancelled')
    }
  } finally {
    transitioning.value = false
  }
}

async function onReactivatePlan() {
  if (!canWritePlan.value || !can(PERMISSIONS.treatmentPlans.reactivate)) return
  transitioning.value = true
  try {
    const result = await reactivatePlan(props.plan.id)
    if (result) {
      showReactivateModal.value = false
      await refreshPlan()
    }
  } finally {
    transitioning.value = false
  }
}

async function onLogContact(payload: { channel: string, note?: string }) {
  if (!canWritePlan.value) return
  transitioning.value = true
  try {
    const ok = await logContact(props.plan.id, payload)
    if (ok) showContactLogModal.value = false
  } finally {
    transitioning.value = false
  }
}

// Cross-module composable provided by the clinical_notes layer. Frontend
// auto-imports resolve to that layer's implementation.
const { createNote: createTreatmentNoteRaw } = useClinicalNotes()

async function createTreatmentNote(treatmentId: string, body: string) {
  await createTreatmentNoteRaw({
    note_type: 'treatment',
    owner_type: 'treatment',
    owner_id: treatmentId,
    body
  })
}

// ============================================================================
// Lock state — a plan with a sent/accepted budget is locked for editing.
// Mutations require explicit transitions: ``Reabrir`` (pending → draft) for
// pre-acceptance edits, or ``Renegociar`` from the budget UI for an
// already-accepted budget. The ``isLocked`` flag drives the read-only banner
// and gates inline mutations.
// ============================================================================

const isLocked = computed(() => {
  if (!props.plan.budget_id) return false
  const status = props.plan.budget?.status
  // Mirrors backend `_is_plan_locked`: only a sent/accepted budget is a
  // patient-facing contract. Draft never left the clinic; terminal
  // budgets (cancelled/rejected/expired) are dead paper (issue #162).
  return status === 'sent' || status === 'accepted'
})

const isPaid = computed(() => props.plan.is_paid === true)
// An accepted quote allows operational reassignment, but cannot grant write access.
const canChangeDoctor = computed(() =>
  canWritePlan.value && !isPaid.value && !['closed', 'completed', 'archived'].includes(props.plan.status)
)
const canEditPlan = computed(() => canChangeDoctor.value && !isLocked.value)

function beginEditPlan() {
  if (!canEditPlan.value) return
  editedTitle.value = planTitle.value
  showEditPlanModal.value = true
}

async function savePlanEdits() {
  if (!canEditPlan.value || !titleChanged.value || loading.value) return
  const updated = await updatePlan(props.plan.id, { title: editedTitle.value.trim() })
  if (updated) {
    showEditPlanModal.value = false
    await refreshPlan()
  }
}

async function confirmDeletePlan() {
  if (!canEditPlan.value) return
  const deleted = await deletePlan(props.plan.id)
  if (deleted) {
    showDeletePlanModal.value = false
    emit('cancelled')
  }
}

// ============================================================================
// Cancel plan — delegated to the parent's ClosePlanModal. The legacy in-line
// modal kept for status-only cancellation (without closure_reason); the new
// flow surfaces ``request-close`` so the page collects a reason.
// ============================================================================

// ============================================================================
// Visual feedback: pulse right-column card when first item lands on a draft plan
// ============================================================================

const listPulse = ref(false)
watch(
  () => props.plan.items.length,
  (next, prev) => {
    // Only celebrate the first treatment on a draft plan to keep feedback focused.
    if (prev === 0 && next > 0 && props.plan.status === 'draft') {
      toast.add({
        title: t('clinical.plans.addedToPlan'),
        color: 'success',
        icon: 'i-lucide-check-circle'
      })
      listPulse.value = true
      setTimeout(() => {
        listPulse.value = false
      }, 900)
    }
  }
)

// ============================================================================
// Hover linking state
// ============================================================================

const hoveredToothNumber = ref<number | null>(null)
const hoveredItemId = ref<string | null>(null)
/** Treatment id currently under hover in the globals strip (chart → list). */
const hoveredGlobalTreatmentId = ref<string | null>(null)

function itemTeeth(item: { treatment?: { teeth?: Array<{ tooth_number: number }> } }): number[] {
  return (item.treatment?.teeth ?? []).map(t => t.tooth_number)
}

function itemGlobalTreatmentId(item: { treatment?: { id: string, scope?: string } | null }): string | null {
  const scope = item.treatment?.scope
  if (scope === 'global_mouth' || scope === 'global_arch') {
    return item.treatment?.id ?? null
  }
  return null
}

// Items of the hovered tooth (any of whose members touches that tooth).
const highlightedItems = computed(() => {
  const fromTooth = hoveredToothNumber.value
    ? props.plan.items
        .filter(item => itemTeeth(item).includes(hoveredToothNumber.value!))
        .map(item => item.id)
    : []
  const fromGlobal = hoveredGlobalTreatmentId.value
    ? props.plan.items
        .filter(item => item.treatment?.id === hoveredGlobalTreatmentId.value)
        .map(item => item.id)
    : []
  return [...fromTooth, ...fromGlobal]
})

// Teeth of the hovered item (from Treatment.teeth[]).
const highlightedTeeth = computed(() => {
  if (!hoveredItemId.value) return []
  const item = props.plan.items.find(i => i.id === hoveredItemId.value)
  return item ? itemTeeth(item) : []
})

// Global treatment ids to highlight in the strip when hovering a list item.
const highlightedGlobalIds = computed(() => {
  if (!hoveredItemId.value) return []
  const item = props.plan.items.find(i => i.id === hoveredItemId.value)
  if (!item) return []
  const globalId = itemGlobalTreatmentId(item)
  return globalId ? [globalId] : []
})

// ============================================================================
// Computed
// ============================================================================

// Pending items count
const pendingCount = computed(() =>
  props.plan.items.filter(i => i.status === 'pending').length
)

// Can create budget: active or completed plan, without a live budget
// (terminal statuses — cancelled/rejected/expired — don't count).
const canGenerateBudget = computed(() => {
  const validStatus = ['active', 'completed'].includes(props.plan.status)
  const budgetStatus = props.plan.budget?.status
  const noActiveBudget = !props.plan.budget_id
    || ['cancelled', 'rejected', 'expired'].includes(budgetStatus ?? '')
  return validStatus && noActiveBudget && props.plan.items.length > 0 && can(PERMISSIONS.budget.write)
})

const isDraft = computed(() => props.plan.status === 'draft')
const canConfirm = computed(() => isDraft.value && pendingCount.value > 0)

// ============================================================================
// Actions
// ============================================================================

const odontogramRef = ref<{ refetchTreatments: () => Promise<void> } | null>(null)
const notesTimelineRef = ref<{ refresh: () => Promise<void> } | null>(null)

async function handleCompleteItem(
  itemId: string,
  payload: { noteBody: string | null }
) {
  // Clinical-note capture moved to the clinical_notes module — orchestrate
  // both calls from the client so neither module imports the other.
  const item = props.plan.items.find(i => i.id === itemId)
  if (!item || loading.value || !canWritePlan.value || props.plan.status !== 'active') return
  const completed = await completeItem(props.plan.id, itemId, {})
  if (!completed) return
  if (payload.noteBody && item?.treatment_id && can(PERMISSIONS.clinicalNotes.write)) {
    await createTreatmentNote(item.treatment_id, payload.noteBody)
  }
  await odontogramRef.value?.refetchTreatments()
  await notesTimelineRef.value?.refresh()
  emit('updated')
}

// Removing a plan item is destructive (no undo endpoint) — the trash button
// in PlanTreatmentList opens a confirmation first (issue #101).
const showRemoveItemConfirm = ref(false)
const removingItem = ref(false)
const itemToRemove = ref<PlannedTreatmentItem | null>(null)

// Mirrors PlanTreatmentList.getItemName: catalog name (localized) >
// clinical_type i18n key > generic fallback.
const removeItemName = computed(() => {
  const item = itemToRemove.value
  if (!item) return ''
  const names = item.catalog_item?.names || item.treatment?.catalog_item?.names
  if (names) {
    const name = names[locale.value] || names.es
    if (name) return name
  }
  const clinicalType = item.treatment?.clinical_type
  if (clinicalType) {
    const key = `odontogram.treatments.types.${clinicalType}`
    const translated = t(key)
    if (translated !== key) return translated
  }
  return t('clinical.plans.unknownTreatment')
})

function handleRemoveItem(itemId: string) {
  itemToRemove.value = props.plan.items.find(item => item.id === itemId) ?? null
  showRemoveItemConfirm.value = true
}

async function confirmRemoveItem() {
  if (!itemToRemove.value || removingItem.value || !canEditPlan.value) return
  removingItem.value = true
  try {
    if (!await removeItem(props.plan.id, itemToRemove.value.id)) return
    await odontogramRef.value?.refetchTreatments()
    emit('updated')
  } finally {
    removingItem.value = false
    showRemoveItemConfirm.value = false
    itemToRemove.value = null
  }
}

async function handleReorder(itemIds: string[]) {
  if (!canEditPlan.value) return
  await reorderItems(props.plan.id, itemIds)
  emit('updated')
}

async function handleItemDoctorChange(itemId: string, professionalId: string | null) {
  if (!canChangeDoctor.value) return
  await changeItemDoctor(props.plan.id, itemId, professionalId)
  emit('updated')
}

async function handleSessionComplete(itemId: string, sessionId: string) {
  if (loading.value || !canWritePlan.value || props.plan.status !== 'active') return
  if (!await completeSession(props.plan.id, itemId, sessionId, {})) return
  await odontogramRef.value?.refetchTreatments()
  emit('updated')
}

async function handleSessionCancel(itemId: string, sessionId: string) {
  if (!canEditPlan.value) return
  await cancelSession(props.plan.id, itemId, sessionId, {})
  emit('updated')
}

// The legacy "Activate plan" CTA used to fire ``update_status`` with
// ``status='active'`` — an invalid transition under the new state
// machine (must go through ``pending``). Both the in-page CTA and
// this open handler now delegate to the page-level ConfirmPlanModal
// via the ``request-confirm`` event.
function openActivateModal() {
  // Big body CTA + any other "confirm plan" entry point.
  showConfirmModal.value = true
}

function handleGenerateBudget() {
  emit('generate-budget')
}
</script>

<template>
  <div class="space-y-4">
    <div class="plan-header">
      <div class="plan-header-title">
        <h2 class="text-h1 text-default [overflow-wrap:anywhere]">
          {{ planTitle || t('treatmentPlans.untitledPlan') }}
        </h2>
        <div class="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
          <span class="text-caption text-muted tabular-nums">{{ plan.plan_number }}</span>
          <UButton
            v-if="canEditPlan && !planTitle"
            variant="link"
            size="sm"
            icon="i-lucide-pencil"
            class="px-0"
            @click="beginEditPlan"
          >
            {{ t('clinical.plans.namePlan') }}
          </UButton>
        </div>
        <NuxtLink
          v-if="standalone && plan.patient"
          :to="`/patients/${patientId}`"
          class="inline-flex items-center gap-1 text-caption text-primary-accent hover:underline mt-0.5"
        >
          <UIcon
            name="i-lucide-user"
            class="w-3.5 h-3.5"
          />
          {{ plan.patient.first_name }} {{ plan.patient.last_name }}
        </NuxtLink>
      </div>
      <span
        class="plan-header-status text-caption font-semibold justify-self-start"
        :class="{
          'text-warning-accent': plan.status === 'pending',
          'text-success-accent': plan.status === 'active',
          'text-muted': !['pending', 'active'].includes(plan.status)
        }"
      >
        {{ t(`treatmentPlans.status.${plan.status}`, plan.status) }}
      </span>

      <div class="plan-header-actions">
        <UButton
          v-if="plan.budget_id && can(PERMISSIONS.budget.read)"
          :to="{ path: '/budgets/' + plan.budget_id, query: { from: 'patient', patientId } }"
          variant="soft"
          size="sm"
          icon="i-lucide-receipt-text"
        >
          {{ t('clinical.plans.locked.viewBudget') }} {{ plan.budget?.budget_number }}
        </UButton>
        <UButton
          v-if="canWritePlan && canGenerateBudget"
          variant="soft"
          size="sm"
          icon="i-lucide-file-plus"
          :loading="loading"
          @click="handleGenerateBudget"
        >
          {{ t('clinical.plans.generateBudget') }}
        </UButton>

        <UButton
          v-if="canWritePlan && plan.status === 'closed' && can(PERMISSIONS.treatmentPlans.reactivate)"
          variant="solid"
          color="primary"
          size="sm"
          icon="i-lucide-rotate-ccw"
          @click="showReactivateModal = true"
        >
          {{ t('treatmentPlans.actions.reactivate') }}
        </UButton>
      </div>
    </div>

    <!-- Locked banner — shown whenever plan has a live budget attached. -->
    <div
      v-if="isLocked"
      class="plan-locked-banner"
    >
      <UIcon
        name="i-lucide-lock"
        class="w-4 h-4 shrink-0 mt-0.5"
      />
      <div class="plan-locked-text">
        <div class="plan-locked-title">
          {{ t('clinical.plans.locked.title') }}
        </div>
        <div class="plan-locked-subtitle">
          {{ t('clinical.plans.locked.subtitle', { number: plan.budget?.budget_number || '' }) }}
        </div>
      </div>
    </div>

    <div
      class="grid grid-cols-1 gap-4"
      :class="{ 'xl:grid-cols-5': canReadChart }"
    >
      <!-- Left column: Odontogram (wider) -->
      <UCard
        v-if="canReadChart"
        class="min-w-0 self-start xl:col-span-3"
      >
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon
              name="i-lucide-scan"
              class="w-5 h-5 text-primary-accent"
            />
            <span class="text-ui text-default">{{ t('clinical.plans.odontogram') }}</span>
          </div>
        </template>

        <OdontogramChart
          ref="odontogramRef"
          :patient-id="patientId"
          :mode="canEditChart && canEditPlan ? 'planning' : 'view-only'"
          :plan-id="plan.id"
          :plan-title="plan.title || plan.plan_number"
          :highlighted-teeth-prop="highlightedTeeth"
          :highlighted-global-ids="highlightedGlobalIds"
          @tooth-hover="hoveredToothNumber = $event"
          @global-hover="hoveredGlobalTreatmentId = $event"
          @treatments-changed="emit('updated')"
        />
      </UCard>

      <!-- Right column: Treatment list + clinical notes, stacked and auto-height. -->
      <div
        class="flex min-w-0 flex-col gap-4 self-start"
        :class="{ 'xl:col-span-2': canReadChart }"
      >
        <UCard
          class="plan-list-card"
          :class="{ 'plan-list-pulse': listPulse }"
        >
          <template #header>
            <div class="flex items-center justify-between">
              <div class="flex items-center gap-2">
                <UIcon
                  name="i-lucide-list-checks"
                  class="w-5 h-5"
                />
                <span class="font-medium">{{ t('clinical.plans.treatments') }}</span>
              </div>
            </div>
          </template>

          <PlanTreatmentList
            :items="plan.items"
            :highlighted-items="highlightedItems"
            :readonly="!canEditPlan"
            :allow-complete="canWritePlan && plan.status === 'active'"
            :doctor-readonly="!canChangeDoctor"
            :plan-status="plan.status"
            :plan-professional-id="plan.assigned_professional_id ?? null"
            @item-hover="hoveredItemId = $event"
            @item-complete="handleCompleteItem"
            @item-remove="handleRemoveItem"
            @session-complete="handleSessionComplete"
            @session-cancel="handleSessionCancel"
            @reorder="handleReorder"
            @item-doctor-change="handleItemDoctorChange"
          />

          <!-- Sticky confirm-plan CTA: only in draft, adapts to whether items exist. -->
          <template
            v-if="canWritePlan && isDraft && can(PERMISSIONS.treatmentPlans.confirm)"
            #footer
          >
            <div class="confirm-cta">
              <div
                v-if="!canConfirm"
                class="confirm-cta-empty"
              >
                <UIcon
                  name="i-lucide-info"
                  class="w-4 h-4"
                />
                <span>{{ t('clinical.plans.confirmCta.empty') }}</span>
              </div>
              <template v-else>
                <div class="confirm-cta-text">
                  <div class="confirm-cta-title">
                    {{ t('clinical.plans.confirmCta.titleWithItems') }}
                  </div>
                  <div class="confirm-cta-subtitle">
                    {{ t('clinical.plans.confirmCta.subtitleWithItems') }}
                  </div>
                </div>
                <UButton
                  color="primary"
                  size="lg"
                  block
                  icon="i-lucide-check-circle-2"
                  :loading="loading"
                  @click="openActivateModal"
                >
                  {{ t('treatmentPlans.actions.confirm') }}
                </UButton>
              </template>
            </div>
          </template>
        </UCard>

        <UCard v-if="can(PERMISSIONS.clinicalNotes.read)">
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon
                name="i-lucide-notebook-pen"
                class="w-5 h-5"
              />
              <span class="font-medium">{{ t('treatmentPlans.notes.title') }}</span>
            </div>
          </template>
          <PlanNotesTimeline
            ref="notesTimelineRef"
            :plan-id="plan.id"
            :patient-id="plan.patient_id"
            :items="plan.items"
            :readonly="readonly || !can(PERMISSIONS.clinicalNotes.write)"
            @item-hover="hoveredItemId = $event"
          />
        </UCard>
        <div
          v-if="canSchedule || canEditPlan"
          class="grid gap-2 sm:grid-cols-2"
        >
          <UButton
            v-if="canSchedule"
            size="lg"
            block
            class="sm:col-span-2 min-h-12"
            icon="i-lucide-calendar-plus"
            @click="emit('schedule')"
          >
            {{ t('treatmentPlans.scheduleAppointment') }}
          </UButton>
          <UButton
            v-if="canEditPlan"
            size="lg"
            block
            variant="outline"
            icon="i-lucide-pencil"
            @click="beginEditPlan"
          >
            {{ t('common.edit') }}
          </UButton>
          <UButton
            v-if="canEditPlan"
            size="lg"
            block
            variant="outline"
            color="error"
            icon="i-lucide-trash-2"
            @click="showDeletePlanModal = true"
          >
            {{ t('common.delete') }}
          </UButton>
        </div>
      </div>
    </div>

    <!-- Workflow modals (PR1/PR2) — owned by this view so any parent
         (standalone page, patient ficha) gets the same flow. -->
    <ConfirmPlanModal
      :open="showConfirmModal"
      :plan-number="planSummary.number"
      :item-count="planSummary.count"
      :total-estimated="planSummary.total"
      :loading="transitioning"
      @update:open="(v) => (showConfirmModal = v)"
      @confirm="onConfirmPlan"
      @cancel="showConfirmModal = false"
    />
    <ClosePlanModal
      :open="showCloseModal"
      :loading="transitioning"
      @update:open="(v) => (showCloseModal = v)"
      @confirm="onClosePlanSubmit"
      @cancel="showCloseModal = false"
    />
    <ReactivatePlanModal
      :open="showReactivateModal"
      :loading="transitioning"
      :closed-at="plan.closed_at ?? null"
      :previous-reason="plan.closure_reason ?? null"
      @update:open="(v) => (showReactivateModal = v)"
      @confirm="onReactivatePlan"
      @cancel="showReactivateModal = false"
    />
    <ContactLogModal
      :open="showContactLogModal"
      :loading="transitioning"
      @update:open="(v) => (showContactLogModal = v)"
      @confirm="onLogContact"
      @cancel="showContactLogModal = false"
    />

    <UModal
      v-model:open="showEditPlanModal"
      :title="planTitle ? t('clinical.plans.renamePlan') : t('clinical.plans.namePlan')"
      :description="plan.plan_number"
      :dismissible="!loading"
    >
      <template #body>
        <form
          class="space-y-4"
          @submit.prevent="savePlanEdits"
        >
          <UFormField :label="t('clinical.plans.planTitle')">
            <UInput
              v-model="editedTitle"
              class="w-full"
              autofocus
              maxlength="200"
              :disabled="loading"
              :placeholder="t('treatmentPlans.fields.titlePlaceholder')"
            />
          </UFormField>
          <div class="flex justify-end gap-2">
            <UButton
              type="button"
              variant="ghost"
              :disabled="loading"
              @click="showEditPlanModal = false"
            >
              {{ t('common.cancel') }}
            </UButton>
            <UButton
              type="submit"
              :disabled="!canEditPlan || !titleChanged"
              :loading="loading"
            >
              {{ t('common.save') }}
            </UButton>
          </div>
        </form>
      </template>
    </UModal>

    <UModal v-model:open="showDeletePlanModal">
      <template #content>
        <div class="space-y-4 p-4">
          <h2 class="text-h3 text-default">
            {{ t('common.delete') }}
          </h2>
          <p class="text-caption text-subtle">
            {{ t('treatmentPlans.delete') }} «{{ plan.title || plan.plan_number }}»?
          </p>
          <div class="flex justify-end gap-2">
            <UButton
              variant="ghost"
              @click="showDeletePlanModal = false"
            >
              {{ t('common.cancel') }}
            </UButton>
            <UButton
              color="error"
              :loading="loading"
              @click="confirmDeletePlan"
            >
              {{ t('common.delete') }}
            </UButton>
          </div>
        </div>
      </template>
    </UModal>

    <!-- Remove-item confirmation (destructive, no undo endpoint) -->
    <UModal v-model:open="showRemoveItemConfirm">
      <template #content>
        <div class="p-4 space-y-4">
          <h2 class="text-h3 text-default">
            {{ t('clinical.plans.removeItem') }}
          </h2>
          <p class="text-caption text-subtle">
            {{ t('clinical.plans.removeItemConfirm', { name: removeItemName }) }}
          </p>
          <div class="flex justify-end gap-2">
            <UButton
              variant="ghost"
              @click="showRemoveItemConfirm = false"
            >
              {{ t('actions.cancel') }}
            </UButton>
            <UButton
              color="error"
              :loading="removingItem"
              @click="confirmRemoveItem"
            >
              {{ t('common.delete') }}
            </UButton>
          </div>
        </div>
      </template>
    </UModal>
  </div>
</template>

<style scoped>
.plan-header {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 16px;
}

@media (max-width: 900px) {
  .plan-header {
    grid-template-columns: 1fr;
  }
}

.plan-header-title {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.plan-header-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

/* Confirm CTA footer */
.confirm-cta {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.confirm-cta-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.confirm-cta-title {
  font-weight: 600;
  font-size: 14px;
  color: #1E40AF;
}

:root.dark .confirm-cta-title {
  color: #BFDBFE;
}

.confirm-cta-subtitle {
  font-size: 12px;
  color: #475569;
  line-height: 1.35;
}

:root.dark .confirm-cta-subtitle {
  color: #94A3B8;
}

.confirm-cta-empty {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  font-size: 13px;
  color: #64748B;
  background: #F1F5F9;
  border-radius: 8px;
}

:root.dark .confirm-cta-empty {
  background: rgba(100, 116, 139, 0.15);
  color: #CBD5E1;
}

/* First-item pulse on list card */
.plan-list-card {
  transition: box-shadow 0.3s ease;
}

.plan-list-pulse {
  animation: plan-list-pulse 0.9s ease-out;
}

@keyframes plan-list-pulse {
  0%   { box-shadow: 0 0 0 0 rgba(34, 197, 94, 0.55); }
  50%  { box-shadow: 0 0 0 8px rgba(34, 197, 94, 0.18); }
  100% { box-shadow: 0 0 0 0 rgba(34, 197, 94, 0); }
}

/* Locked banner */
.plan-locked-banner {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 10px 14px;
  background: #FEF3C7;
  border: 1px solid #FCD34D;
  border-radius: 8px;
  color: #92400E;
  font-size: 13px;
  line-height: 1.4;
}

.plan-locked-text {
  flex: 1;
  min-width: 0;
}

.plan-locked-action {
  align-self: center;
}

:root.dark .plan-locked-banner {
  background: rgba(251, 191, 36, 0.12);
  border-color: rgba(251, 191, 36, 0.35);
  color: #FCD34D;
}

.plan-locked-title {
  font-weight: 600;
}

.plan-locked-subtitle {
  font-size: 12px;
  opacity: 0.85;
}
</style>
