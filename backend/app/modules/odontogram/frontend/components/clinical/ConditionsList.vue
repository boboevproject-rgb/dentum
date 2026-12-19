<script setup lang="ts">
/**
 * ConditionsList - Display diagnosed conditions (status='existing')
 *
 * Shows diagnosed conditions newest first, including general conditions.
 * Supports hover linking with odontogram.
 */

import type { Treatment } from '~~/app/types'
import { getTreatmentDisplayName } from '~~/app/utils/treatmentView'
import { diagnosisRows } from './diagnosisOrder'

const props = defineProps<{
  conditions: Treatment[]
  highlightedTeeth?: number[]
  /** Forwarded into the per-treatment action slot ctx for downstream
   *  attachments / clinical-notes composer. */
  patientId?: string | null
}>()

const emit = defineEmits<{
  'tooth-hover': [toothNumber: number | null]
  'open-condition': [condition: Treatment, tooth: number | null]
}>()

const { t, locale } = useI18n()
const { currentClinic } = useClinic()

const rows = computed(() => diagnosisRows(props.conditions))

function getTreatmentLabel(treatment: Treatment): string {
  return getTreatmentDisplayName({
    treatment_type: treatment.clinical_type,
    catalog_item: treatment.catalog_item
  }, locale.value, t)
}

const dateFormatter = computed(() => new Intl.DateTimeFormat(locale.value, {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  timeZone: currentClinic.value?.timezone || undefined
}))

function isHighlighted(toothNumber: number | null): boolean {
  return toothNumber !== null && !!props.highlightedTeeth?.includes(toothNumber)
}
</script>

<template>
  <div>
    <!-- No conditions -->
    <div
      v-if="conditions.length === 0"
      class="text-center py-6 text-muted"
    >
      <UIcon
        name="i-lucide-clipboard-check"
        class="w-10 h-10 mx-auto mb-2 opacity-50"
      />
      <p class="font-medium">
        {{ t('clinical.diagnosis.noConditions') }}
      </p>
      <p class="text-sm">
        {{ t('clinical.diagnosis.startDiagnosis') }}
      </p>
    </div>

    <ul
      v-else
      class="divide-y divide-[var(--color-border-subtle)]"
    >
      <li
        v-for="{ key, toothNumber, condition, surfaces, date } in rows"
        :key="key"
        class="flex items-start gap-2.5 rounded-lg px-1 transition-colors"
        :class="isHighlighted(toothNumber) ? 'alert-surface-warning' : 'hover:bg-surface-muted/60'"
        @mouseenter="emit('tooth-hover', toothNumber)"
        @mouseleave="emit('tooth-hover', null)"
        @focusin="emit('tooth-hover', toothNumber)"
        @focusout="emit('tooth-hover', null)"
      >
        <span
          class="mt-1.5 inline-flex h-7 w-9 shrink-0 items-center justify-center rounded-md bg-surface-muted text-sm font-semibold tabular-nums text-default"
        >
          <template v-if="toothNumber !== null">{{ toothNumber }}</template>
          <template v-else>
            <UIcon
              name="i-lucide-user"
              class="size-4 text-info-accent"
            />
            <span class="sr-only">{{ t('clinical.diagnosis.generalConditions') }}</span>
          </template>
        </span>
        <div class="min-w-0 flex-1 py-1">
          <button
            type="button"
            data-testid="open-condition"
            class="flex min-h-8 w-full flex-wrap items-center gap-x-2 gap-y-1 rounded-sm text-start text-sm font-medium leading-5 text-default hover:text-primary focus-visible:outline-2 focus-visible:outline-primary"
            @click="emit('open-condition', condition, toothNumber)"
          >
            <span class="[overflow-wrap:anywhere]">
              {{ getTreatmentLabel(condition) }}
            </span>
            <span
              v-if="surfaces.length"
              class="text-caption font-medium text-muted whitespace-nowrap"
              dir="ltr"
            >
              ({{ surfaces.join(', ') }})
            </span>
          </button>
          <div class="mt-0.5 flex flex-wrap items-center gap-x-2">
            <time
              v-if="date"
              :datetime="date"
              class="text-caption whitespace-nowrap tabular-nums text-muted"
            >
              {{ dateFormatter.format(new Date(date)) }}
            </time>
            <div
              class="ms-auto inline-flex items-center gap-1 empty:hidden [&_button]:min-h-8 [&_button]:min-w-8 [&_button]:justify-center"
            >
              <ModuleSlot
                name="odontogram.condition.actions"
                :ctx="{
                  treatmentId: condition.id,
                  toothNumber,
                  status: condition.status,
                  patientId
                }"
              />
            </div>
          </div>
        </div>
      </li>
    </ul>
  </div>
</template>
