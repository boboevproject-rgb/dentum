<script setup lang="ts">
/**
 * Diagnosis mode container.
 *
 * Renders the odontogram-owned `DiagnosisMode` as the "Odontograma" tab
 * and exposes the `patient.diagnosis.subtabs` slot so optional modules
 * (periodontogram, future imaging tools) can plug in additional
 * diagnostic surfaces without `patients` importing them.
 *
 * Falls back to the plain `<DiagnosisMode>` when the slot is empty —
 * UI stays identical to the pre-slot world when no optional module is
 * installed. Preserves the uninstall promise.
 */
import { computed } from 'vue'
import { useModuleSlots } from '~~/app/composables/useModuleSlots'

const props = defineProps<{
  patientId: string
  readonly?: boolean
}>()

const emit = defineEmits<{
  'create-plan': []
  'continue-plan': [planId: string]
}>()

interface DiagnosisSubtabCtx {
  patientId: string
  readonly?: boolean
}

const route = useRoute()
const router = useRouter()
const { resolve } = useModuleSlots()
const { t } = useI18n()

const subtabs = computed(() =>
  resolve<DiagnosisSubtabCtx>('patient.diagnosis.subtabs', {
    patientId: props.patientId,
    readonly: props.readonly
  })
)

const tabItems = computed(() => {
  const items: Array<{ value: string, label: string }> = [
    { value: 'odontogram', label: t('clinical.diagnosis.odontogramTab') }
  ]
  for (const entry of subtabs.value) {
    items.push({
      value: entry.id,
      label: entry.labelKey ? t(entry.labelKey) : entry.id
    })
  }
  return items
})

const activeKey = computed({
  get: () => tabItems.value.find(item => item.value === route.query.diagnosisView)?.value ?? 'odontogram',
  set(value: string) {
    router.replace({
      query: {
        ...route.query, tab: 'clinical', clinicalMode: 'diagnosis',
        diagnosisView: value === 'odontogram' ? undefined : value
      }
    })
  }
})
</script>

<template>
  <!-- No optional sub-tabs installed: keep the pre-slot UX intact. -->
  <DiagnosisMode
    v-if="subtabs.length === 0"
    class="w-full min-w-0"
    :patient-id="patientId"
    :readonly="readonly"
    @create-plan="emit('create-plan')"
    @continue-plan="(planId) => emit('continue-plan', planId)"
  />

  <div
    v-else
    class="diagnosis-mode-container space-y-3 w-full min-w-0"
  >
    <UTabs
      v-model="activeKey"
      :items="tabItems"
      variant="link"
      :content="false"
      :ui="{ list: 'max-w-full justify-start overflow-x-auto', trigger: 'shrink-0 min-h-11', indicator: 'pointer-events-none' }"
      class="diagnosis-subtabs"
    />

    <div
      v-if="activeKey === 'odontogram'"
      class="w-full min-w-0"
    >
      <DiagnosisMode
        :patient-id="patientId"
        :readonly="readonly"
        @create-plan="emit('create-plan')"
        @continue-plan="(planId) => emit('continue-plan', planId)"
      />
    </div>

    <template
      v-for="entry in subtabs"
      :key="entry.id"
    >
      <div v-if="activeKey === entry.id">
        <component
          :is="entry.component"
          :patient-id="patientId"
          :readonly="readonly"
        />
      </div>
    </template>
  </div>
</template>

<style scoped>
.diagnosis-mode-container {
  container-type: inline-size;
  container-name: diagnosis-mode;
}
</style>
