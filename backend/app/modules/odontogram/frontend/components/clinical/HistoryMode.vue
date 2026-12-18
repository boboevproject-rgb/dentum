<script setup lang="ts">
/**
 * HistoryMode - View historical odontogram states
 *
 * Features:
 * - Timeline slider to navigate through dates
 * - Read-only odontogram showing state at selected date
 * - List of changes that occurred on selected date
 */

import type { OdontogramHistoryEntry } from '~~/app/types'
import { parseDateOnly } from '~~/app/utils/wallClock'

const props = defineProps<{
  patientId: string
}>()

const { t, locale } = useI18n()
const { currentClinic } = useClinic()
// Compare instants in the same calendar as the clinic's timeline.
const clinicDate = computed(() => new Intl.DateTimeFormat('sv-SE', {
  timeZone: currentClinic.value?.timezone || 'UTC'
}))

// ============================================================================
// Composables
// ============================================================================

const {
  timelineDates,
  viewingDate,
  timelineLoading,
  isViewingHistory,
  historicalTreatments,
  displayTeeth,
  displayTreatments,
  timelineError,
  error,
  treatmentsError,
  fetchOdontogram,
  fetchTimeline,
  fetchOdontogramAtDate,
  fetchTreatments,
  fetchPatientHistory,
  returnToCurrentView
} = useOdontogram()

// ============================================================================
// State
// ============================================================================

const loading = ref(true)
const requestedDate = ref<string | null>(null)
const historyData = ref<OdontogramHistoryEntry[]>([])
const historyLoading = ref(false)

// ============================================================================
// Computed
// ============================================================================

// Format viewing date for display
const formattedViewingDate = computed(() => {
  if (!viewingDate.value) return t('common.today')
  return parseDateOnly(viewingDate.value).toLocaleDateString(locale.value, { dateStyle: 'long' })
})

// Changes at the currently selected date
const changesAtDate = computed(() => {
  if (!viewingDate.value) return []

  return historicalTreatments.value.filter(treatment =>
    [treatment.recorded_at, treatment.performed_at].some(instant =>
      instant && clinicDate.value.format(new Date(instant)) === viewingDate.value
    )
  )
})

// ============================================================================
// Lifecycle
// ============================================================================

onMounted(loadTimeline)

async function loadTimeline() {
  loading.value = true
  await fetchTimeline(props.patientId)
  const mostRecent = timelineDates.value.at(-1)
  if (mostRecent) await handleDateChange(mostRecent.date)
  loading.value = false
}

async function handleDateChange(date: string | null) {
  requestedDate.value = date
  loading.value = true
  try {
    if (date) {
      await fetchOdontogramAtDate(props.patientId, date)
    } else {
      returnToCurrentView()
      await Promise.all([fetchOdontogram(props.patientId), fetchTreatments(props.patientId)])
    }
  } finally {
    loading.value = false
  }
}

function retry() {
  if (!timelineDates.value.length) return loadTimeline()
  return handleDateChange(requestedDate.value)
}

async function onHistoryExpanded(expanded: boolean) {
  if (expanded && !historyData.value.length) {
    historyLoading.value = true
    const response = await fetchPatientHistory(props.patientId)
    if (response) historyData.value = response.data
    historyLoading.value = false
  }
}
</script>

<template>
  <div class="space-y-4">
    <!-- Loading state -->
    <div
      v-if="loading || timelineLoading"
      class="flex items-center justify-center py-8"
    >
      <UIcon
        name="i-lucide-loader-2"
        class="w-8 h-8 animate-spin text-primary-accent"
      />
    </div>

    <UAlert
      v-else-if="timelineError || (!viewingDate && (error || treatmentsError))"
      color="error"
      icon="i-lucide-triangle-alert"
      variant="subtle"
      :title="t('odontogram.messages.loadError')"
      :actions="[{ label: t('common.retry'), variant: 'soft', color: 'error', onClick: retry }]"
    />
    <template v-else>
      <!-- No history available -->
      <UCard v-if="timelineDates.length === 0">
        <EmptyState
          icon="i-lucide-history"
          :title="t('odontogram.timeline.noHistory')"
          :description="t('clinical.history.noChanges')"
        />
      </UCard>

      <template v-else>
        <!-- Timeline Slider -->
        <UCard>
          <template #header>
            <SectionHeader
              icon="i-lucide-history"
              :title="t('odontogram.timeline.title')"
            >
              <template
                v-if="isViewingHistory"
                #action
              >
                <UButton
                  variant="ghost"
                  size="xs"
                  icon="i-lucide-arrow-right"
                  trailing
                  @click="handleDateChange(null)"
                >
                  {{ t('odontogram.timeline.returnToNow') }}
                </UButton>
              </template>
            </SectionHeader>
          </template>

          <TimelineSlider
            :dates="timelineDates"
            :current-date="viewingDate"
            @update:current-date="handleDateChange"
          />
        </UCard>

        <!-- Odontogram (read-only) -->
        <UCard>
          <template #header>
            <div class="flex items-center gap-2">
              <UIcon
                name="i-lucide-calendar"
                class="w-5 h-5 text-subtle"
              />
              <span>{{ t('clinical.history.stateAt') }}</span>
              <UBadge
                color="primary"
                variant="subtle"
              >
                {{ formattedViewingDate }}
              </UBadge>
            </div>
          </template>

          <OdontogramChart
            :patient-id="patientId"
            mode="view-only"
            :snapshot="{ teeth: displayTeeth, treatments: displayTreatments }"
          />
        </UCard>

        <!-- Changes on this date -->
        <UCard v-if="viewingDate">
          <template #header>
            <SectionHeader
              icon="i-lucide-file-diff"
              :title="t('clinical.history.changesOnDate')"
            />
          </template>

          <ChangesList :changes="changesAtDate" />
        </UCard>

        <!-- Treatment list -->
        <TreatmentListSection :treatments="displayTreatments" />

        <!-- Change history -->
        <ChangeHistorySection
          :history="historyData"
          :treatments="displayTreatments"
          :loading="historyLoading"
          @update:expanded="onHistoryExpanded"
        />
      </template>
    </template>
  </div>
</template>
