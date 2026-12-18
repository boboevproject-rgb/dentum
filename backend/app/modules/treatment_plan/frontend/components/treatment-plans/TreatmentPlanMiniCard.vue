<script setup lang="ts">
import { PERMISSIONS } from '~~/app/config/permissions'
import type { TreatmentPlan, TreatmentPlanStatus } from '~~/app/types'
import type { UiColor } from '~~/app/config/severity'

const props = defineProps<{
  plan: TreatmentPlan
  isActive?: boolean
}>()

const emit = defineEmits<{
  'view': [plan: TreatmentPlan]
  'schedule': [plan: TreatmentPlan]
  'generate-budget': [plan: TreatmentPlan]
}>()

const { t } = useI18n()
const { can } = usePermissions()
const canGenerateBudget = computed(() =>
  can(PERMISSIONS.treatmentPlans.write) && can(PERMISSIONS.budget.write)
  && ['active', 'completed'].includes(props.plan.status)
  && (!props.plan.budget_id || ['cancelled', 'rejected', 'expired'].includes(props.plan.budget?.status ?? ''))
  && totalCount.value > 0
)

// Progress calculations
const totalCount = computed(() => props.plan.item_count || 0)
const completedCount = computed(() => props.plan.completed_count || 0)
const progress = computed(() => {
  if (totalCount.value === 0) return 0
  return Math.round((completedCount.value / totalCount.value) * 100)
})

// Status badge color mapping
const statusColors: Record<TreatmentPlanStatus, UiColor> = {
  draft: 'warning',
  pending: 'warning',
  active: 'success',
  completed: 'info',
  closed: 'error',
  archived: 'neutral'
}

function getStatusColor(status: TreatmentPlanStatus) {
  return statusColors[status]
}

// Format currency — clinic-wide via useCurrency.
const { format: formatCurrency } = useCurrency()
</script>

<template>
  <div
    class="plan-mini-card min-w-0"
    :class="{ 'is-active': isActive }"
  >
    <button
      type="button"
      class="plan-card-hit-area"
      :aria-label="`${t('common.viewDetails')}: ${plan.title || plan.plan_number}`"
      @click="emit('view', plan)"
    >
      <span class="sr-only">{{ t('common.viewDetails') }}: {{ plan.title || plan.plan_number }}</span>
    </button>
    <div class="relative z-10 pointer-events-none">
      <!-- Header: Title + Status -->
      <div class="flex items-start justify-between gap-2 mb-3">
        <div class="flex items-center gap-2 min-w-0">
          <UIcon
            v-if="isActive"
            name="i-lucide-star"
            class="w-4 h-4 text-warning-accent shrink-0"
          />
          <h4 class="font-semibold text-sm text-default truncate">
            {{ plan.title || plan.plan_number }}
          </h4>
        </div>
        <UBadge
          :color="getStatusColor(plan.status)"
          size="xs"
          variant="subtle"
          class="shrink-0"
        >
          {{ t(`treatmentPlans.status.${plan.status}`) }}
        </UBadge>
      </div>

      <!-- Progress bar -->
      <div class="mb-3">
        <div class="flex justify-between items-center mb-1">
          <span class="text-caption text-subtle">
            {{ completedCount }}/{{ totalCount }} {{ t('treatmentPlans.treatments') }}
          </span>
          <span class="text-xs font-medium text-muted">
            {{ progress }}%
          </span>
        </div>
        <div class="w-full bg-surface-sunken rounded-full h-1.5">
          <div
            class="h-1.5 rounded-full transition-all duration-300"
            :class="isActive ? 'bg-[var(--color-primary)]' : 'bg-[var(--color-text-subtle)]'"
            :style="{ width: `${progress}%` }"
          />
        </div>
      </div>

      <!-- Total amount (if available) -->
      <div
        v-if="plan.total !== undefined"
        class="flex items-center gap-1 text-xs text-muted mb-3"
      >
        <UIcon
          name="i-lucide-banknote"
          class="w-3.5 h-3.5"
        />
        <span class="font-medium text-muted">
          {{ formatCurrency(plan.total) }}
        </span>
      </div>

      <!-- Budget link (if exists) -->
      <div
        v-if="plan.budget"
        class="flex items-center gap-2 text-xs mb-3 p-2 bg-surface-muted rounded"
      >
        <UIcon
          name="i-lucide-file-text"
          class="w-3.5 h-3.5 text-subtle"
        />
        <span class="text-muted">
          {{ plan.budget.budget_number }}
        </span>
        <UBadge
          :color="plan.budget.status === 'accepted' ? 'success' : 'warning'"
          size="xs"
          variant="subtle"
        >
          {{ t(`budget.status.${plan.budget.status}`) }}
        </UBadge>
      </div>

      <!-- Actions -->
      <div class="flex flex-col items-stretch gap-2 pointer-events-auto">
        <div class="flex items-center gap-2 flex-wrap">
          <UButton
            size="sm"
            variant="soft"
            color="neutral"
            @click="emit('view', plan)"
          >
            {{ t('common.viewDetails') }}
          </UButton>

          <UButton
            v-if="canGenerateBudget"
            size="sm"
            variant="soft"
            color="neutral"
            icon="i-lucide-file-plus"
            @click="emit('generate-budget', plan)"
          >
            {{ t('treatmentPlans.generateBudget') }}
          </UButton>
        </div>
        <UButton
          v-if="plan.status === 'active' && can(PERMISSIONS.appointments.write)"
          size="lg"
          variant="solid"
          color="primary"
          block
          icon="i-lucide-calendar-plus"
          @click="emit('schedule', plan)"
        >
          {{ t('treatmentPlans.scheduleAppointment') }}
        </UButton>
      </div>
    </div>
  </div>
</template>

<style scoped>
.plan-mini-card {
  position: relative;
  padding: var(--density-card-padding-y, 16px) var(--density-card-padding-x, 20px);
  border-radius: 0.875rem;
  border: 1px solid var(--color-border);
  background-color: var(--color-surface);
  transition: border-color 0.2s ease;
}

.plan-card-hit-area {
  position: absolute;
  inset: 0;
  z-index: 0;
  border: 0;
  padding: 0;
  background: transparent;
  border-radius: inherit;
  cursor: pointer;
}

.plan-card-hit-area:focus-visible {
  outline: 3px solid var(--color-primary-accent);
  outline-offset: 3px;
}

.plan-mini-card:hover {
  border-color: var(--color-primary-accent);
}

.plan-mini-card.is-active {
  border-inline-start: 3px solid var(--color-primary-accent);
}
</style>
