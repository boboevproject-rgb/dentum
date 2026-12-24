<script setup lang="ts">
import type { Surface, Treatment } from '~~/app/types'
import { getTreatmentDisplayName } from '~~/app/utils/treatmentView'
import { diagnosisRows } from '../clinical/diagnosisOrder'

export interface PlanDiagnosis {
  toothNumber: number | null
  surfaces: Surface[]
  catalogItemId?: string | null
  label: string
}

const props = defineProps<{
  treatments: Treatment[]
  disabled: boolean
}>()
const emit = defineEmits<{ add: [diagnosis: PlanDiagnosis] }>()
const { t, locale } = useI18n()
const { currentClinic } = useClinic()

const rows = computed(() => {
  // Performed plan items also arrive as 'existing'. Only offer diagnoses
  // recorded in the chart, never a completed plan or an imported procedure.
  const conditions = props.treatments.filter(row =>
    row.status === 'existing' && row.source_module === 'odontogram' && !row.budget_item_id
    && (!row.performed_at || Date.parse(row.performed_at) === Date.parse(row.recorded_at))
  )
  const formatter = new Intl.DateTimeFormat(locale.value, {
    day: '2-digit', month: '2-digit', year: 'numeric',
    timeZone: currentClinic.value?.timezone || undefined
  })
  return diagnosisRows(conditions).map(({ key, condition, toothNumber, surfaces, date }) => {
    const name = getTreatmentDisplayName({
      treatment_type: condition.clinical_type, catalog_item: condition.catalog_item
    }, locale.value, t)
    const location = toothNumber !== null
      ? `${t('odontogram.tooth')} ${toothNumber}`
      : condition.arch
        ? t(condition.arch === 'upper' ? 'odontogram.globals.upperArch' : 'odontogram.globals.lowerArch')
        : t('clinical.diagnosis.generalConditions')
    const details = [surfaces.join(', '), date && formatter.format(new Date(date))].filter(Boolean).join(' · ')
    const diagnosis: PlanDiagnosis = {
      toothNumber, surfaces,
      catalogItemId: condition.catalog_item_id ?? condition.catalog_item?.id,
      label: [location, name, details].filter(Boolean).join(' · ')
    }
    return { key, name, location, details, diagnosis }
  })
})
</script>

<template>
  <section
    v-if="rows.length"
    class="min-w-0 space-y-2"
    :aria-label="t('clinical.diagnosis.registeredConditions')"
    data-testid="plan-diagnoses"
  >
    <h3 class="flex items-center gap-2 text-sm font-semibold text-default">
      <UIcon
        name="i-lucide-clipboard-list"
        class="size-4 text-primary-accent"
      />
      {{ t('clinical.diagnosis.registeredConditions') }}
    </h3>
    <ul class="flex snap-x gap-2 overflow-x-auto overscroll-x-contain pb-2">
      <li
        v-for="{ key, name, location, details, diagnosis } in rows"
        :key="key"
        class="flex max-w-full shrink-0 snap-start items-center gap-2 rounded-xl border border-default bg-surface p-2"
      >
        <span
          v-if="diagnosis.toothNumber !== null"
          class="rounded-lg bg-surface-muted px-2 py-1 text-sm font-semibold tabular-nums"
          :title="location"
        >
          {{ diagnosis.toothNumber }}
        </span>
        <div class="min-w-0 max-w-48 [overflow-wrap:anywhere]">
          <p class="text-sm font-medium text-default">
            {{ name }}
          </p>
          <p
            v-if="diagnosis.toothNumber === null"
            class="text-caption text-muted"
          >
            {{ location }}
          </p>
          <p
            v-if="details"
            class="text-caption text-muted"
          >
            {{ details }}
          </p>
        </div>
        <UButton
          size="sm"
          class="min-h-9 shrink-0"
          icon="i-lucide-plus"
          :aria-label="`${t('common.add')} · ${diagnosis.label}`"
          :disabled="disabled"
          @click="emit('add', diagnosis)"
        >
          {{ t('common.add') }}
        </UButton>
      </li>
    </ul>
  </section>
</template>
