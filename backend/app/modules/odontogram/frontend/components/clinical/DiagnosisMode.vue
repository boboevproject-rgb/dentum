<script setup lang="ts">
/**
 * DiagnosisMode - Record current patient conditions
 *
 * Features:
 * - Odontogram in diagnosis mode (only diagnostic categories)
 * - List of recorded conditions with hover linking
 * - Contextual CTA to create/continue treatment plan
 */

import { PERMISSIONS } from '~~/app/config/permissions'
import type { PlannedTreatmentItemCreate, Treatment } from '~~/app/types'

const props = defineProps<{
  patientId: string
  readonly?: boolean
}>()

const emit = defineEmits<{
  'create-plan': []
  'continue-plan': [planId: string]
}>()

const { t } = useI18n()
const route = useRoute()

// ============================================================================
// Composables
// ============================================================================

const { can } = usePermissions()
const canPlan = computed(() => can(PERMISSIONS.treatmentPlans.read) && can(PERMISSIONS.treatmentPlans.write))
const { plans, fetchPlans, createPlanBatch, addItem, loading: plansLoading } = useTreatmentPlans()
const chart = ref<{ openDiagnosis: (condition: Treatment, tooth: number | null) => void } | null>(null)
const treatments = shallowRef<Treatment[]>([])
const loading = ref(true)
const failed = ref(false)

function receiveChart(rows: Treatment[] | null, error: boolean) {
  treatments.value = rows ?? []
  failed.value = error
  loading.value = rows === null && !error
}

// ============================================================================
// State
// ============================================================================

// Hover linking between odontogram and conditions list
const hoveredTeeth = ref<number[]>([])
// Last clicked tooth — surfaced via slot ctx so a sidebar (issue #60) can
// pre-bind its diagnosis composer to the tooth without going through the
// odontogram itself.
// Following a note should reveal its tooth without opening an editor.
const linkedTooth = typeof route.query.tooth === 'string' && /^(?:[1-4][1-8]|[5-8][1-5])$/.test(route.query.tooth)
  ? Number(route.query.tooth)
  : null
const selectedTooth = ref<number | null>(linkedTooth)
const highlightedTeeth = computed(() =>
  hoveredTeeth.value.length ? hoveredTeeth.value : selectedTooth.value ? [selectedTooth.value] : []
)

// ============================================================================
// Computed
// ============================================================================

// Filter only diagnostic conditions (status = 'existing'). Migrated
// historical treatments are hidden from this panel — bulk-importing a
// patient's entire chart history floods the diagnosis tab and makes
// the active workflow ("what am I diagnosing today?") unusable.
// The artefacts they leave (missing tooth, crown, implant…) are still
// reflected in the odontogram via ``ToothRecord.general_condition``,
// and the full historical record stays accessible from the History
// tab and the treatment plans created by the importer.
const conditions = computed(() =>
  treatments.value.filter(
    t => t.status === 'existing' && t.source_module !== 'migration_import'
  )
)

// Draft plans for contextual CTA
const draftPlans = computed(() =>
  plans.value.filter(p => p.status === 'draft')
)

// Collapsible state for conditions block
const conditionsCollapsed = ref(false)
const recommendation = ref<{ catalogItemId: string, diagnosisName: string, toothNumber: number } | null>(null)
const recommendationPlanId = ref('__new__')
const recommendationPlanTitle = ref('')
const applyingRecommendation = ref(false)
const draftPlanOptions = computed(() => [
  ...draftPlans.value.map(plan => ({ value: plan.id, label: plan.title || plan.plan_number })),
  { value: '__new__', label: t('clinical.diagnosis.createNewPlanOption', 'Создать новый план') }
])

// ============================================================================
// Lifecycle
// ============================================================================

onMounted(() => {
  if (canPlan.value) fetchPlans({ patient_id: props.patientId, status: 'draft', page_size: 100 })
})

// ============================================================================
// Handlers
// ============================================================================

function handleToothHover(toothNumber: number | null) {
  hoveredTeeth.value = toothNumber ? [toothNumber] : []
}

function handleConditionHover(toothNumber: number | null) {
  hoveredTeeth.value = toothNumber ? [toothNumber] : []
}

const sessionTreatmentIds = computed(() =>
  conditions.value.map(c => c.id).filter((id): id is string => Boolean(id))
)

// Map every treatment of this patient (not only diagnosis-mode conditions)
// to its teeth, so the sidebar can resolve a treatment-owned note to the
// tooth it belongs to without importing odontogram. Treatment-typed notes
// survive plan churn and may belong to any status.
const treatmentsToothById = computed<Record<string, number[]>>(() => {
  const map: Record<string, number[]> = {}
  for (const t of treatments.value) {
    if (!t.id) continue
    const teeth = (t.teeth || [])
      .map(x => x.tooth_number)
      .filter((n): n is number => typeof n === 'number')
    if (teeth.length) map[t.id] = teeth
  }
  return map
})

function handleNoteTeethHover(teeth: number[] | null) {
  hoveredTeeth.value = teeth && teeth.length ? teeth : []
}

const sidebarCtx = computed(() => ({
  patientId: props.patientId,
  selectedTooth: selectedTooth.value,
  sessionTreatmentIds: sessionTreatmentIds.value,
  treatmentsToothById: treatmentsToothById.value,
  onTeethHover: handleNoteTeethHover
}))

function handleTreatmentRecommendation(value: { catalogItemId: string, diagnosisName: string, toothNumber: number }) {
  if (!canPlan.value || props.readonly) return
  recommendation.value = value
  recommendationPlanTitle.value = t('clinical.diagnosis.planFromDiagnosis', { diagnosis: value.diagnosisName }).slice(0, 200)
  recommendationPlanId.value = draftPlans.value[0]?.id ?? '__new__'
}

async function confirmTreatmentRecommendation() {
  if (props.readonly || !canPlan.value || !recommendation.value || applyingRecommendation.value || plansLoading.value) return
  applyingRecommendation.value = true
  const { catalogItemId, toothNumber } = recommendation.value
  const item: PlannedTreatmentItemCreate = {
    create_treatment: { catalog_item_id: catalogItemId, status: 'planned', scope: 'tooth', tooth_numbers: [toothNumber] }
  }
  try {
    let planId = recommendationPlanId.value
    if (planId === '__new__') {
      // Commit the draft and the recommended item together. A retry after
      // validation failure must not leave a trail of empty plans.
      const plan = await createPlanBatch({
        plan: {
          patient_id: props.patientId,
          title: recommendationPlanTitle.value.trim() || undefined
        },
        items: [item]
      })
      if (!plan) return
      planId = plan.id
    } else if (!await addItem(planId, item)) return
    recommendation.value = null
    emit('continue-plan', planId)
  } finally {
    applyingRecommendation.value = false
  }
}
</script>

<template>
  <div class="diagnosis-workspace">
    <section
      class="diagnosis-chart-column min-w-0"
      :aria-label="t('clinical.diagnosis.registerConditions')"
    >
      <UCard
        class="diagnosis-chart-card min-w-0"
        :ui="{ body: 'p-3 sm:p-4' }"
      >
        <OdontogramChart
          ref="chart"
          :patient-id="patientId"
          mode="diagnosis"
          :readonly="readonly"
          :highlighted-teeth-prop="highlightedTeeth"
          :initial-tooth="linkedTooth"
          @tooth-hover="handleToothHover"
          @tooth-selected="selectedTooth = $event"
          @chart-data="receiveChart"
          @treatment-recommendation="handleTreatmentRecommendation"
        />
      </UCard>
    </section>

    <aside
      class="diagnosis-rail min-w-0"
      :aria-label="t('clinical.diagnosis.registeredConditions')"
    >
      <div
        v-if="loading"
        class="space-y-3"
        aria-hidden="true"
      >
        <USkeleton class="h-48 w-full rounded-token-lg" />
        <USkeleton class="h-36 w-full rounded-token-lg" />
      </div>

      <template v-else-if="!failed">
        <UCard
          class="diagnosis-conditions-card min-w-0"
          :ui="{ header: 'p-3 sm:p-3', body: conditionsCollapsed ? 'hidden' : 'p-2 sm:p-3 max-h-80 overflow-auto' }"
        >
          <template #header>
            <button
              type="button"
              class="diagnosis-conditions-trigger flex min-h-11 w-full items-center justify-between gap-3 text-start"
              :aria-expanded="!conditionsCollapsed"
              @click="conditionsCollapsed = !conditionsCollapsed"
            >
              <span class="flex min-w-0 items-center gap-2.5">
                <span class="diagnosis-section-icon flex size-9 shrink-0 items-center justify-center rounded-token-md">
                  <UIcon
                    name="i-lucide-clipboard-list"
                    class="size-4.5"
                  />
                </span>
                <span class="min-w-0">
                  <span class="block text-ui font-semibold text-default">
                    {{ t('clinical.diagnosis.registeredConditions') }}
                  </span>
                </span>
              </span>
              <span class="flex shrink-0 items-center gap-2">
                <UBadge
                  color="neutral"
                  variant="subtle"
                  class="tnum"
                >
                  {{ conditions.length }}
                </UBadge>
                <UIcon
                  :name="conditionsCollapsed ? 'i-lucide-chevron-right' : 'i-lucide-chevron-down'"
                  class="size-4 text-subtle"
                  aria-hidden="true"
                />
              </span>
            </button>
          </template>

          <ConditionsList
            v-if="!conditionsCollapsed"
            :conditions="conditions"
            :patient-id="patientId"
            :highlighted-teeth="highlightedTeeth"
            @tooth-hover="handleConditionHover"
            @open-condition="(condition, tooth) => chart?.openDiagnosis(condition, tooth)"
          />
        </UCard>

        <DiagnosisCTA
          v-if="!readonly && canPlan && !plansLoading && conditions.length > 0"
          class="diagnosis-next-step"
          :draft-plans="draftPlans"
          @create="emit('create-plan')"
          @continue="emit('continue-plan', $event)"
        />
      </template>
      <div class="diagnosis-notes-slot">
        <ModuleSlot
          name="odontogram.diagnosis.sidebar"
          :ctx="sidebarCtx"
        />
      </div>
    </aside>

    <UModal
      :open="!!recommendation"
      :dismissible="!applyingRecommendation"
      :title="t('clinical.diagnosis.recommendedTreatmentTitle')"
      @update:open="(open) => { if (!open) recommendation = null }"
    >
      <template #content>
        <div class="space-y-4 p-5">
          <h2 class="text-h3 font-semibold text-default">
            {{ t('clinical.diagnosis.recommendedTreatmentTitle', 'Добавить процедуру в план?') }}
          </h2>
          <p class="text-caption text-subtle">
            {{ t('clinical.diagnosis.recommendedTreatmentDescription', { diagnosis: recommendation?.diagnosisName, tooth: recommendation?.toothNumber }) }}
          </p>
          <UFormField :label="t('clinical.diagnosis.planForTreatment', 'План лечения')">
            <USelect
              v-model="recommendationPlanId"
              :disabled="applyingRecommendation || plansLoading"
              class="w-full"
              :items="draftPlanOptions"
              value-key="value"
              label-key="label"
            />
          </UFormField>
          <UFormField
            v-if="recommendationPlanId === '__new__'"
            :label="t('clinical.plans.planTitle')"
          >
            <UInput
              v-model="recommendationPlanTitle"
              class="w-full"
              maxlength="200"
              :placeholder="t('treatmentPlans.fields.titlePlaceholder')"
              :disabled="applyingRecommendation || plansLoading"
            />
          </UFormField>
          <div class="flex flex-wrap justify-end gap-2">
            <UButton
              color="neutral"
              variant="ghost"
              :disabled="applyingRecommendation"
              @click="recommendation = null"
            >
              {{ t('common.cancel') }}
            </UButton>
            <UButton
              color="primary"
              :loading="applyingRecommendation || plansLoading"
              @click="confirmTreatmentRecommendation"
            >
              {{ t('clinical.diagnosis.addToPlan', 'Добавить в план') }}
            </UButton>
          </div>
        </div>
      </template>
    </UModal>
  </div>
</template>

<style scoped>
.diagnosis-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: start;
  width: 100%;
  min-width: 0;
  gap: 1rem;
}

.diagnosis-chart-column,
.diagnosis-chart-card,
.diagnosis-rail,
.diagnosis-conditions-card {
  min-width: 0;
}

.diagnosis-chart-card {
  overflow: hidden;
}

.diagnosis-section-icon {
  background-color: var(--color-primary-soft);
  color: var(--color-primary-soft-text);
}

.diagnosis-rail {
  display: grid;
  align-content: start;
  gap: 1rem;
}

.diagnosis-conditions-trigger {
  border-radius: var(--radius-sm);
  touch-action: manipulation;
}

.diagnosis-conditions-trigger:focus-visible {
  outline: 3px solid color-mix(in oklab, var(--color-primary-accent) 38%, transparent);
  outline-offset: 2px;
}

.diagnosis-notes-slot {
  min-width: 0;
  max-height: 42rem;
  overflow-y: auto;
}

@container diagnosis-mode (min-width: 1000px) {
  .diagnosis-workspace {
    grid-template-columns: minmax(0, 1fr) minmax(18rem, 21rem);
    gap: 1.25rem;
  }
}
</style>
