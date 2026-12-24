<script setup lang="ts">
import { PERMISSIONS } from '~~/app/config/permissions'
import type { ApiResponse } from '~~/app/types'
import { receptionPath, type ReceptionForm, type ReceptionSettings } from '../../composables/useAiReception'
import ReceptionConsent from './ReceptionConsent.vue'

interface QueuePreview {
  total: number
  eligible: number
  remaining_today: number
  calling_now: boolean
  reasons: Record<string, number>
}

const props = defineProps<{ settings: ReceptionSettings, dirty: boolean }>()
const form = defineModel<ReceptionForm>('form', { required: true })
defineEmits<{ configureVoice: [], configureAssistant: [] }>()
const { t } = useI18n()
const { can } = usePermissions()
const api = useApi()
const enabled = computed(() => props.settings.enabled && props.settings.voice_enabled && props.settings.outbound_enabled)
const prepared = computed(() => form.value.enabled && form.value.voice_enabled)
const stats = shallowRef<QueuePreview>()
const pending = ref(false)
const skipped = computed(() => Object.entries(stats.value?.reasons ?? {})
  .filter(([key, count]) => key !== 'ready' && count > 0)
  .sort((a, b) => b[1] - a[1]))
const hours = Array.from({ length: 13 }, (_, i) => i + 8)
const time = (hour: number) => String(hour).padStart(2, '0') + ':00'

let sequence = 0
async function refresh() {
  const request = ++sequence
  pending.value = true
  try {
    const response = await api.get<ApiResponse<QueuePreview>>(receptionPath + '/outbound/preview', { transportErrorToast: false })
    if (request === sequence) stats.value = response.data
  } catch {
    if (request === sequence) stats.value = undefined
  } finally {
    if (request === sequence) pending.value = false
  }
}
watch(() => props.settings, refresh, { immediate: true })
onBeforeUnmount(() => {
  sequence++
})
</script>

<template>
  <div class="outbound">
    <section class="reception-panel">
      <header class="reception-section">
        <div class="flex items-center gap-3">
          <span class="reception-icon">
            <UIcon
              name="i-lucide-phone-outgoing"
              class="size-5"
            />
          </span>
          <h2 class="text-h2 flex-1">
            {{ t('aiReception.outbound.title') }}
          </h2>
          <USwitch
            v-model="form.outbound_enabled"
            data-testid="outbound-switch"
            :disabled="!prepared"
            :aria-label="t('aiReception.outbound.title')"
            aria-describedby="calls-help"
          />
        </div>
        <p
          id="calls-help"
          class="reception-help"
        >
          {{ t('aiReception.outbound.description') }}
        </p>
        <div
          v-if="!prepared"
          class="reception-note mt-4"
        >
          {{ t('aiReception.outbound.requires') }}
          <div class="flex items-center gap-2 flex-wrap mt-2">
            <UButton
              v-if="!form.enabled"
              variant="outline"
              @click="$emit('configureAssistant')"
            >
              {{ t('aiReception.tabs.assistant') }}
            </UButton>
            <UButton
              v-if="!form.voice_enabled"
              variant="outline"
              @click="$emit('configureVoice')"
            >
              {{ t('aiReception.channel.voice') }}
            </UButton>
          </div>
        </div>
      </header>

      <section class="reception-section">
        <h3 class="text-h3">
          {{ t('aiReception.outbound.schedule') }}
        </h3>
        <p class="reception-help">
          {{ t('aiReception.outbound.timezone', { zone: settings.timezone }) }}
        </p>
        <div class="reception-grid mt-4">
          <label class="reception-field">
            {{ t('aiReception.outbound.before') }}
            <input
              v-model.number="form.outbound_hours_before"
              data-testid="outbound-before"
              type="number"
              inputmode="numeric"
              min="1"
              max="72"
            >
          </label>
          <label class="reception-field">
            {{ t('aiReception.outbound.limit') }}
            <input
              v-model.number="form.outbound_daily_limit"
              data-testid="outbound-limit"
              type="number"
              inputmode="numeric"
              min="1"
              max="200"
            >
          </label>
          <label class="reception-field">
            {{ t('aiReception.outbound.start') }}
            <select
              v-model="form.outbound_start_hour"
              data-testid="outbound-start"
            >
              <option
                v-for="h in hours.slice(0, -1)"
                :key="h"
                :value="h"
              >{{ time(h) }}</option>
            </select>
          </label>
          <label class="reception-field">
            {{ t('aiReception.outbound.end') }}
            <select
              v-model="form.outbound_end_hour"
              data-testid="outbound-end"
            >
              <option
                v-for="h in hours.slice(1)"
                :key="h"
                :value="h"
              >{{ time(h) }}</option>
            </select>
          </label>
        </div>
        <p
          v-if="form.outbound_end_hour <= form.outbound_start_hour"
          class="text-sm text-error mt-3"
        >
          {{ t('aiReception.outbound.invalidWindow') }}
        </p>
      </section>

      <section class="reception-section">
        <h3 class="text-h3">
          {{ t('aiReception.outbound.steps') }}
        </h3>
        <p class="reception-help">
          {{ t('aiReception.outbound.first') }}
        </p>
        <dl class="mt-4 space-y-2">
          <div
            v-for="digit in [1, 2, 0, 9]"
            :key="digit"
            class="flex items-baseline gap-3 text-sm"
          >
            <dt class="key">
              {{ digit }}
            </dt>
            <dd>{{ t('aiReception.outbound.key' + digit) }}</dd>
          </div>
        </dl>
      </section>
    </section>

    <div class="space-y-4 min-w-0">
      <section class="reception-panel reception-section">
        <div class="flex justify-between gap-2 items-center">
          <h3 class="text-h3">
            {{ t('aiReception.outbound.queue') }}
          </h3>
          <UButton
            icon="i-lucide-refresh-cw"
            variant="ghost"
            data-testid="outbound-refresh"
            :loading="pending"
            :aria-label="t('aiReception.refresh')"
            @click="refresh"
          />
        </div>
        <p class="reception-help">
          {{ t('aiReception.outbound.preview', { hours: settings.outbound_hours_before }) }}
        </p>
        <p
          v-if="dirty"
          class="reception-note mt-3"
        >
          {{ t('aiReception.outbound.savedOnly') }}
        </p>
        <USkeleton
          v-if="pending"
          class="mt-4 h-32"
        />
        <UAlert
          v-else-if="!stats"
          class="mt-3"
          color="warning"
          :title="t('errors.loadFailed')"
          :actions="[{ label: t('common.retry'), onClick: refresh }]"
        />
        <div
          v-else
          aria-live="polite"
          data-testid="queue-summary"
        >
          <dl class="queue">
            <div
              v-for="key in ['total', 'eligible', 'remaining_today'] as const"
              :key="key"
            >
              <dt>{{ t('aiReception.outbound.' + key) }}</dt>
              <dd>{{ stats[key] }}</dd>
            </div>
          </dl>
          <UBadge
            :color="enabled && stats.calling_now ? 'success' : 'neutral'"
            variant="subtle"
            class="whitespace-normal"
          >
            {{ t(!enabled ? 'aiReception.outbound.disabled' : stats.calling_now ? 'aiReception.outbound.live' : 'aiReception.outbound.idle') }}
          </UBadge>
          <dl
            v-if="skipped.length"
            class="mt-4 space-y-2 text-sm"
          >
            <div
              v-for="[key, count] in skipped"
              :key="key"
              class="flex items-baseline justify-between gap-3"
            >
              <dt class="text-muted">
                {{ t('aiReception.skip.' + key) }}
              </dt>
              <dd class="tabular-nums font-semibold">
                {{ count }}
              </dd>
            </div>
          </dl>
        </div>
      </section>
      <ReceptionConsent
        v-if="can(PERMISSIONS.patients.read)"
        @changed="refresh"
      />
    </div>
  </div>
</template>

<style scoped>
.outbound { display: grid; align-items: start; gap: 1rem; grid-template-columns: minmax(0, 1fr); }
.outbound .reception-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.outbound .reception-field { align-content: end; }
.key { min-width: 1.85rem; border: 1px solid var(--color-border); font-weight: 650; border-radius: .45rem; text-align: center; line-height: 1.8rem; }
.queue { display: grid; grid-template-columns: repeat(3, 1fr); gap: .5rem; margin: 1rem 0; }
.queue > div { display: flex; flex-direction: column-reverse; justify-content: end; min-width: 0; }
.queue dt { font-size: .78rem; color: var(--color-text-muted); overflow-wrap: anywhere; }
.queue dd { font-size: 1.55rem; font-weight: 630; font-variant-numeric: tabular-nums; }
@media (min-width: 1000px) {
  .outbound { grid-template-columns: minmax(0, 1.4fr) minmax(20rem, 1fr); }
}
@media (max-width: 480px) {
  .outbound .reception-grid { grid-template-columns: 1fr; }
}
</style>
