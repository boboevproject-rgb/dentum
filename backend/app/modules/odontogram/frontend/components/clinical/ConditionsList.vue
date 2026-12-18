<script setup lang="ts">
/**
 * ConditionsList - Display diagnosed conditions (status='existing')
 *
 * Shows treatments with existing status grouped by tooth.
 * Supports hover linking with odontogram.
 */

import type { ToothTreatmentView, Treatment } from '~~/app/types'
import { getTreatmentDisplayName, viewForTooth } from '~~/app/utils/treatmentView'

const props = defineProps<{
  conditions: Treatment[]
  highlightedTeeth?: number[]
  /** Forwarded into the per-treatment action slot ctx for downstream
   *  attachments / clinical-notes composer. */
  patientId?: string | null
}>()

const emit = defineEmits<{
  'tooth-hover': [toothNumber: number | null]
}>()

const { t, locale } = useI18n()
const { currentClinic } = useClinic()

// Flatten Treatment[] into per-tooth views and group by tooth number.
const groupedByTooth = computed(() => {
  const groups = new Map<number, ToothTreatmentView[]>()
  for (const treatment of props.conditions) {
    for (const tooth of treatment.teeth) {
      const v = viewForTooth(treatment, tooth.tooth_number)
      if (!v) continue
      const existing = groups.get(v.tooth_number) || []
      existing.push(v)
      groups.set(v.tooth_number, existing)
    }
  }
  return Array.from(groups.entries())
    .sort(([a], [b]) => a - b)
    .map(([toothNumber, treatments]) => ({ toothNumber, treatments }))
})

const generalConditions = computed(() => props.conditions.filter(row => !row.teeth.length))

function getTreatmentLabel(treatment: ToothTreatmentView): string {
  return getTreatmentDisplayName(treatment, locale.value, t)
}

function formatSurfaces(surfaces: string[] | undefined): string {
  if (!surfaces || surfaces.length === 0) return ''
  return `(${surfaces.join(', ')})`
}

const dateFormatter = computed(() => new Intl.DateTimeFormat(locale.value, {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  timeZone: currentClinic.value?.timezone || undefined
}))

function isHighlighted(toothNumber: number): boolean {
  return props.highlightedTeeth?.includes(toothNumber) ?? false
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

    <!-- Conditions by tooth: one compact row per tooth -->
    <ul
      v-else
      class="divide-y divide-[var(--color-border-subtle)]"
    >
      <li
        v-for="group in groupedByTooth"
        :key="group.toothNumber"
        class="flex items-start gap-2.5 rounded-lg px-1 transition-colors"
        :class="{
          'alert-surface-warning': isHighlighted(group.toothNumber),
          'hover:bg-surface-muted/60': !isHighlighted(group.toothNumber)
        }"
        @mouseenter="emit('tooth-hover', group.toothNumber)"
        @mouseleave="emit('tooth-hover', null)"
        @focusin="emit('tooth-hover', group.toothNumber)"
        @focusout="emit('tooth-hover', null)"
      >
        <span
          class="mt-1.5 inline-flex h-7 w-9 shrink-0 items-center justify-center rounded-md bg-surface-muted text-sm font-semibold tabular-nums text-default"
        >
          {{ group.toothNumber }}
        </span>
        <div class="min-w-0 flex-1 divide-y divide-default">
          <div
            v-for="condition in group.treatments"
            :key="condition.id"
            class="py-2"
          >
            <div class="flex flex-wrap items-baseline gap-x-2 gap-y-1">
              <span class="text-sm font-medium leading-5 text-default [overflow-wrap:anywhere]">
                {{ getTreatmentLabel(condition) }}
              </span>
              <span
                v-if="condition.surfaces?.length"
                class="text-caption font-medium text-muted whitespace-nowrap"
                dir="ltr"
              >
                {{ formatSurfaces(condition.surfaces) }}
              </span>
            </div>
            <div class="mt-0.5 flex flex-wrap items-center gap-x-2">
              <time
                v-if="condition.recorded_at"
                :datetime="condition.recorded_at"
                class="text-caption whitespace-nowrap tabular-nums text-muted"
              >
                {{ dateFormatter.format(new Date(condition.recorded_at)) }}
              </time>
              <div
                v-if="condition.treatment_id"
                class="ms-auto inline-flex items-center gap-1 empty:hidden [&_button]:min-h-8 [&_button]:min-w-8 [&_button]:justify-center"
              >
                <ModuleSlot
                  name="odontogram.condition.actions"
                  :ctx="{
                    treatmentId: condition.treatment_id,
                    toothNumber: group.toothNumber,
                    status: condition.status,
                    patientId: patientId
                  }"
                />
              </div>
            </div>
          </div>
        </div>
      </li>
    </ul>

    <!-- General conditions (no tooth) -->
    <div
      v-if="generalConditions.length > 0"
      class="mt-3 alert-surface-info rounded-token-lg p-3"
    >
      <div class="flex items-center gap-2 mb-2">
        <UIcon
          name="i-lucide-user"
          class="w-4 h-4 text-info-accent"
        />
        <span class="font-medium">{{ t('clinical.diagnosis.generalConditions') }}</span>
      </div>
      <ul class="ms-6 space-y-1">
        <li
          v-for="condition in generalConditions"
          :key="condition.id"
          class="text-sm"
        >
          {{ getTreatmentDisplayName({ treatment_type: condition.clinical_type, catalog_item: condition.catalog_item }, locale, t) }}
        </li>
      </ul>
    </div>
  </div>
</template>
