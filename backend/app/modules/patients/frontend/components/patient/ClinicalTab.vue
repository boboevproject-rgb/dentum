<script setup lang="ts">
import type { ClinicalMode, TreatmentPlan } from '~~/app/types'
import { patientWorkspace } from '../../utils/patientWorkspace'

const props = defineProps<{ patientId: string, readonly?: boolean }>()
const { can } = usePermissions()
const { t } = useI18n()
const router = useRouter()
const route = useRoute()
const access = computed(() => patientWorkspace(can))
const showPlanModal = ref(false)
const targetPlanId = computed(() => typeof route.query.planId === 'string' ? route.query.planId : null)

const currentMode = computed(() => {
  const requested = targetPlanId.value ? 'plans' : route.query.clinicalMode
  return access.value.modes.find(mode => mode === requested) ?? access.value.modes[0]
})

function selectMode(mode: ClinicalMode, planId?: string) {
  if (!access.value.modes.includes(mode)) return
  router.replace({
    query: {
      ...route.query,
      tab: 'clinical',
      clinicalMode: mode,
      action: undefined,
      tooth: undefined,
      diagnosisView: mode === 'diagnosis' ? route.query.diagnosisView : undefined,
      planId: mode === 'plans' ? planId : undefined
    }
  })
}

function handleCreatePlan() {
  if (access.value.editPlans) showPlanModal.value = true
}

function handlePlanCreated(plan: TreatmentPlan) {
  showPlanModal.value = false
  if (plan.patient_id === props.patientId) selectMode('plans', plan.id)
}

watch(() => route.query.action, (action) => {
  if (action === 'createPlan' && import.meta.client) {
    handleCreatePlan()
    router.replace({ query: { ...route.query, action: undefined } })
  }
}, { immediate: true })
</script>

<template>
  <div
    v-if="currentMode"
    class="clinical-tab min-w-0 space-y-3 pb-2"
  >
    <ClinicalModeToggle
      :model-value="currentMode"
      :available="access.modes"
      @update:model-value="selectMode"
    />

    <section
      id="clinical-mode-panel"
      class="clinical-mode-panel min-w-0"
      role="tabpanel"
      tabindex="0"
      :aria-labelledby="'clinical-mode-' + currentMode"
    >
      <HistoryMode
        v-if="currentMode === 'history'"
        :patient-id="patientId"
      />

      <DiagnosisModeContainer
        v-else-if="currentMode === 'diagnosis'"
        :patient-id="patientId"
        :readonly="readonly"
        @create-plan="handleCreatePlan"
        @continue-plan="id => selectMode('plans', id)"
      />

      <PlansMode
        v-else-if="currentMode === 'plans'"
        :patient-id="patientId"
        :initial-plan-id="targetPlanId"
        :readonly="!access.editPlans"
        @select-plan="id => selectMode('plans', id)"
        @budget-generated="id => router.push({ path: '/budgets/' + id, query: { from: 'patient', patientId } })"
      />

      <AppointmentsMode
        v-else-if="currentMode === 'appointments'"
        :patient-id="patientId"
      />
    </section>

    <TreatmentPlanModal
      v-if="access.editPlans"
      v-model="showPlanModal"
      :patient-id="patientId"
      @saved="handlePlanCreated"
    />
  </div>
  <p
    v-else
    class="text-muted"
  >
    {{ t('common.forbidden') }}
  </p>
</template>

<style scoped>
.clinical-mode-panel {
  container: diagnosis-mode / inline-size;
}

.clinical-mode-panel:focus-visible {
  outline: 3px solid color-mix(in oklab, var(--color-primary-accent) 40%, transparent);
  outline-offset: 4px;
  border-radius: var(--radius-lg);
}
</style>
