<script setup lang="ts">
import type { TreatmentPlan, TreatmentPlanDetail } from '~~/app/types'
import { PERMISSIONS } from '~~/app/config/permissions'

const props = defineProps<{
  patientId: string
  initialPlanId?: string | null
  readonly?: boolean
}>()
const emit = defineEmits<{
  'select-plan': [planId?: string]
  'budget-generated': [budgetId: string]
}>()

const router = useRouter()
const { t } = useI18n()
const { can } = usePermissions()
const { plans, total, loading, fetchPlans, fetchPlan, generateBudget } = useTreatmentPlans()
const selectedPlan = ref<TreatmentPlanDetail | null>(null)
const showCreateModal = ref(false)
const currentPage = ref(1)
const pageSize = 20
const totalPages = computed(() => Math.ceil(total.value / pageSize))
const error = ref(false)
let request = 0

async function loadView() {
  const revision = ++request
  const id = props.initialPlanId
  error.value = false

  if (!id) {
    selectedPlan.value = null
    const success = await fetchPlans({ patient_id: props.patientId, page: currentPage.value, page_size: pageSize })
    if (revision === request) error.value = !success
    return
  }
  if (selectedPlan.value?.id !== id || selectedPlan.value?.patient_id !== props.patientId) {
    selectedPlan.value = null
  }
  const plan = await fetchPlan(id)
  if (revision !== request) return
  // A valid plan ID can still belong to another patient. Never render it
  // under this patient's identity or use its items with this chart.
  if (!plan || plan.id !== id || plan.patient_id !== props.patientId) {
    selectedPlan.value = null
    error.value = true
    return
  }
  selectedPlan.value = plan
}

onMounted(loadView)
watch([currentPage, () => props.initialPlanId, () => props.patientId], loadView)

async function handleGenerateBudget(plan: TreatmentPlan) {
  if (loading.value || props.readonly || plan.patient_id !== props.patientId || !can(PERMISSIONS.budget.write)) return
  const result = await generateBudget(plan.id)
  if (result?.budget_id) emit('budget-generated', result.budget_id)
}

function handleSchedule(plan: TreatmentPlan) {
  if (plan.patient_id !== props.patientId || !can(PERMISSIONS.appointments.write)) return
  router.push({ path: '/appointments', query: { patient_id: props.patientId, new: '1', plan_id: plan.id } })
}

function handlePlanCreated(plan: TreatmentPlan) {
  showCreateModal.value = false
  if (plan.patient_id === props.patientId) emit('select-plan', plan.id)
}
</script>

<template>
  <div class="min-w-0 space-y-3">
    <UAlert
      v-if="!initialPlanId && error"
      color="error"
      :title="t('errors.loadFailed')"
      :actions="[{ label: t('common.retry'), onClick: loadView }]"
    />
    <PlansListView
      v-else-if="!initialPlanId"
      v-model:page="currentPage"
      :plans="plans"
      :patient-id="patientId"
      :loading="loading"
      :total="total"
      :total-pages="totalPages"
      :page-size="pageSize"
      @view-plan="id => emit('select-plan', id)"
      @create-plan="showCreateModal = true"
      @generate-budget="handleGenerateBudget"
      @schedule="handleSchedule"
    />
    <template v-else>
      <UButton
        icon="i-lucide-arrow-left"
        color="neutral"
        variant="ghost"
        @click="emit('select-plan')"
      >
        {{ t('clinical.plans.title') }}
      </UButton>
      <UAlert
        v-if="error"
        color="error"
        :title="t('errors.loadFailed')"
        :actions="[{ label: t('common.retry'), onClick: loadView }]"
      />
      <PlanDetailView
        v-else-if="selectedPlan"
        :key="selectedPlan.id"
        :plan="selectedPlan"
        :patient-id="patientId"
        :readonly="readonly"
        @updated="loadView"
        @generate-budget="selectedPlan && handleGenerateBudget(selectedPlan)"
        @schedule="selectedPlan && handleSchedule(selectedPlan)"
        @cancelled="emit('select-plan')"
      />
      <USkeleton
        v-else
        class="h-64 w-full"
      />
    </template>

    <TreatmentPlanModal
      v-if="!readonly"
      v-model="showCreateModal"
      :patient-id="patientId"
      @saved="handlePlanCreated"
    />
  </div>
</template>
