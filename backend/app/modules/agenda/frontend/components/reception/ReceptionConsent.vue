<script setup lang="ts">
import type { ApiResponse, Patient } from '~~/app/types'
import { receptionPath } from '../../composables/useAiReception'

interface Consent {
  patient_id: string
  phone_hint: string
  phone_token: string
  enabled: boolean
  reason: string
}

const emit = defineEmits<{ changed: [] }>()
const { t } = useI18n()
const api = useApi()
const toast = useToast()
const patient = shallowRef<Patient | null>(null)
const consent = shallowRef<Consent | null>(null)
const confirmed = ref(false)
const busy = ref(false)
const failed = ref(false)
const canApprove = computed(() => consent.value
  && ['no_consent', 'opted_out'].includes(consent.value.reason)
  && !!consent.value.phone_token)
const endpoint = receptionPath + '/outbound/consents/'

// Each consent is tied to the patient and their current phone. Never let
// a late GET populate a different patient or retry a PUT with a stale token.
let sequence = 0
async function load() {
  const id = patient.value?.id
  const request = ++sequence
  confirmed.value = false
  failed.value = false
  consent.value = null
  busy.value = !!id
  if (!id) return
  try {
    const { data } = await api.get<ApiResponse<Consent>>(endpoint + id, { transportErrorToast: false })
    if (data.patient_id !== id) throw new Error('Mismatched patient')
    if (request === sequence) consent.value = data
  } catch {
    if (request === sequence) failed.value = true
  } finally {
    if (request === sequence) busy.value = false
  }
}

async function update() {
  const item = consent.value
  if (busy.value || !item || patient.value?.id !== item.patient_id) return
  if (!item.enabled && (!confirmed.value || !canApprove.value)) return
  const request = ++sequence
  busy.value = true
  try {
    const { data } = await api.put<ApiResponse<Consent>>(
      endpoint + item.patient_id,
      { enabled: !item.enabled, phone_token: item.phone_token },
      { errorToast: false, transportErrorToast: false }
    )
    if (data.patient_id !== item.patient_id) throw new Error('Mismatched patient')
    if (request !== sequence) return
    consent.value = data
    toast.add({ title: t(data.enabled ? 'aiReception.permission.granted' : 'aiReception.permission.withdrawn'), color: 'success' })
    emit('changed')
  } catch {
    if (request === sequence) {
      consent.value = null
      failed.value = true
    }
  } finally {
    if (request === sequence) {
      confirmed.value = false
      busy.value = false
    }
  }
}

watch(patient, load)
onBeforeUnmount(() => {
  sequence++
})
</script>

<template>
  <section
    class="reception-panel reception-section consent-panel"
    data-testid="call-consent"
  >
    <h3 class="text-h3">
      {{ t('aiReception.permission.title') }}
    </h3>
    <p class="reception-help mb-4">
      {{ t('aiReception.permission.description') }}
    </p>
    <PatientSearch
      v-if="!patient"
      v-model="patient"
      :placeholder="t('aiReception.permission.search')"
    />
    <template v-else>
      <div class="flex items-start justify-between flex-wrap gap-2">
        <div class="min-w-0">
          <p class="text-sm font-semibold [overflow-wrap:anywhere]">
            {{ patient.first_name }} {{ patient.last_name }}
          </p>
          <p
            v-if="consent?.phone_hint"
            class="text-sm text-muted"
            dir="ltr"
          >
            {{ consent.phone_hint }}
          </p>
        </div>
        <UButton
          size="sm"
          variant="ghost"
          color="neutral"
          :disabled="busy"
          @click="patient = null"
        >
          {{ t('aiReception.permission.change') }}
        </UButton>
      </div>
      <UAlert
        v-if="failed"
        class="mt-3"
        color="warning"
        :title="t('aiReception.permission.error')"
        :actions="[{ label: t('common.retry'), onClick: load }]"
      />
      <USkeleton
        v-else-if="!consent"
        class="h-12 mt-3"
      />
      <div
        v-else
        class="space-y-3 mt-3"
      >
        <p
          class="reception-note"
          role="status"
        >
          {{ consent.enabled
            ? t('aiReception.permission.granted')
            : t('aiReception.skip.' + consent.reason) }}
        </p>
        <UCheckbox
          v-if="!consent.enabled && canApprove"
          v-model="confirmed"
          data-testid="approve-consent"
          :disabled="busy"
          :label="t('aiReception.permission.confirm')"
        />
        <UButton
          v-if="consent.enabled || canApprove"
          data-testid="save-consent"
          block
          class="whitespace-normal"
          :color="consent.enabled ? 'error' : 'primary'"
          :variant="consent.enabled ? 'outline' : 'solid'"
          :loading="busy"
          :disabled="!consent.enabled && !confirmed"
          @click="update"
        >
          {{ t(consent.enabled ? 'aiReception.permission.revoke' : 'aiReception.permission.grant') }}
        </UButton>
      </div>
    </template>
  </section>
</template>

<style scoped>
.consent-panel { overflow: visible; }
.consent-panel :deep([data-slot="root"]) { max-width: 100%; }
.consent-panel :deep(input[type="text"]) { min-height: 44px; }
</style>
