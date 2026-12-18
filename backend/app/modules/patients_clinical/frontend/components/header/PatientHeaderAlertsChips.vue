<script setup lang="ts">
/**
 * PatientHeaderAlertsChips — inline alert chips rendered inside the
 * persistent patient sticky header.
 *
 * Registered into ``patient.header.alerts`` by patients_clinical. The
 * patients module never imports this file — the slot name is the only
 * contract. Surfaces only critical+high severity alerts to keep the
 * header line uncluttered; the full medical history lives in its own
 * smart-card on the Resumen.
 */
import type { PatientExtended, PatientAlert } from '~~/app/types'

import { patientAlertColor, patientAlertIcon } from '../../composables/usePatientAlerts'

interface Ctx {
  patient: PatientExtended
}

const props = defineProps<{ ctx: Ctx }>()

const { t } = useI18n()

const importantAlerts = computed<PatientAlert[]>(() =>
  props.ctx.patient.active_alerts.filter(a => a.severity === 'critical' || a.severity === 'high')
)
</script>

<template>
  <UTooltip
    v-for="(alert, index) in importantAlerts"
    :key="`${alert.type}-${alert.title}-${index}`"
    :text="alert.details || alert.title"
  >
    <UBadge
      :color="patientAlertColor(alert.severity)"
      size="sm"
      variant="subtle"
      class="max-w-full whitespace-normal [overflow-wrap:anywhere]"
      :aria-label="t('patients.alerts.label') + ' ' + alert.title"
    >
      <UIcon
        :name="patientAlertIcon(alert.type)"
        class="size-4 shrink-0"
      />
      {{ alert.title }}
    </UBadge>
  </UTooltip>
</template>
