<script setup lang="ts">
import { PERMISSIONS } from '~~/app/config/permissions'
import { channels, useAiReception, type Channel } from '../../composables/useAiReception'
import ReceptionChannels from '../../components/reception/ReceptionChannels.vue'
import ReceptionOutbound from '../../components/reception/ReceptionOutbound.vue'
import ReceptionAnalytics from '../../components/reception/ReceptionAnalytics.vue'
import ReceptionHandoffs from '../../components/reception/ReceptionHandoffs.vue'
import ReceptionPreview from '../../components/reception/ReceptionPreview.vue'
import ReceptionSecret from '../../components/reception/ReceptionSecret.vue'

definePageMeta({ middleware: 'auth' })

const { t } = useI18n()
const { can } = usePermissions()
const allowed = computed(() => can(PERMISSIONS.admin.clinicWrite))
const { settings, form, secrets, saving, loading, dirty, saveError, problem, reset, load, save } = useAiReception()
const toast = useToast()
const tabs = ['assistant', 'channels', 'outbound', 'staff', 'analytics', 'preview'] as const
const tab = ref<typeof tabs[number]>('assistant')
const opened = ref<Channel | null>(null)
const count = ref(0)
const testing = ref(false)
const attempted = ref(false)
const confirmingCalls = ref(false)
const wide = computed(() => tab.value === 'analytics' || tab.value === 'outbound')
const version = ref(0)
const activeChannels = computed(() => channels.filter(c => settings.value?.[`${c}_enabled`]).length)
const active = computed(() => settings.value?.enabled && activeChannels.value > 0)
const current = computed(() => tab.value === 'preview' ? 'assistant' : tab.value)

function confirmLeave(e: BeforeUnloadEvent) {
  if (dirty.value) {
    e.preventDefault()
    e.returnValue = true
  }
}

onMounted(() => {
  if (allowed.value) load()
  window.addEventListener('beforeunload', confirmLeave)
})
onBeforeUnmount(() => window.removeEventListener('beforeunload', confirmLeave))
onBeforeRouteLeave(() => !dirty.value || window.confirm(t('aiReception.leave')))

function configureVoice() {
  opened.value = 'voice'
  tab.value = 'channels'
}

async function persist(approved = false) {
  if (testing.value || saving.value || !dirty.value) return
  attempted.value = true
  if (problem.value) {
    tab.value = problem.value.section
    if (problem.value.channel) opened.value = problem.value.channel
    return
  }
  if (!approved && form.value.outbound_enabled && !settings.value?.outbound_enabled) {
    confirmingCalls.value = true
    return
  }
  confirmingCalls.value = false
  if (await save()) {
    attempted.value = false
    version.value++
    toast.add({ title: t('aiReception.saved'), color: 'success' })
  }
}

function discard() {
  attempted.value = false
  reset()
}
</script>

<template>
  <div class="reception">
    <SettingsBackLink
      to="/settings/integrations"
      :label="t('settings.categories.integrations.label')"
    />
    <header class="flex items-center justify-between flex-wrap gap-3 mt-4 mb-5">
      <div>
        <h1 class="text-display">
          {{ t('aiReception.title') }}
        </h1>
        <p class="reception-help">
          {{ t('aiReception.description') }}
        </p>
      </div>
      <UBadge
        v-if="allowed && settings"
        :color="active ? 'success' : 'neutral'"
        variant="subtle"
        size="lg"
      >
        {{ active ? t('aiReception.active', { count: activeChannels }) : t('aiReception.paused') }}
      </UBadge>
    </header>
    <EmptyState
      v-if="!allowed"
      icon="i-lucide-lock"
      :title="t('settings.locked.title')"
      :description="t('settings.locked.description')"
    />
    <USkeleton
      v-else-if="loading"
      class="h-64 w-full"
    />
    <UAlert
      v-else-if="!settings"
      color="warning"
      :title="t('errors.loadFailed')"
      :actions="[{ label: t('common.retry'), onClick: load }]"
    />
    <template v-else>
      <div
        class="reception-workspace"
        :class="{ 'reception-wide': wide }"
      >
        <div class="min-w-0">
          <nav
            class="reception-tabs"
            :aria-label="t('aiReception.title')"
          >
            <button
              v-for="key in tabs"
              :key="key"
              type="button"
              :aria-pressed="tab === key"
              :data-testid="'reception-' + key"
              @click="tab = key"
            >
              {{ t('aiReception.tabs.' + key) }}
              <span v-if="key === 'staff' && count">{{ count }}</span>
            </button>
          </nav>

          <fieldset
            v-show="tab !== 'staff' && tab !== 'analytics'"
            :disabled="saving"
            class="reception-fields"
            :class="{ 'preview-open': tab === 'preview' }"
          >
            <section
              v-if="current === 'assistant'"
              class="reception-panel"
            >
              <div class="reception-section">
                <div class="flex items-center justify-between gap-4">
                  <h2 class="text-h2">
                    {{ t('aiReception.auto') }}
                  </h2>
                  <USwitch
                    v-model="form.enabled"
                    :aria-label="t('aiReception.auto')"
                    data-testid="auto-enable"
                  />
                </div>
                <p class="reception-help">
                  {{ t('aiReception.autoHelp') }}
                </p>
                <button
                  v-if="!channels.some(c => form[`${c}_enabled`])"
                  type="button"
                  class="mt-3 text-sm text-primary font-medium inline-flex items-center gap-2"
                  @click="tab = 'channels'"
                >
                  {{ t('aiReception.connectChannels') }}
                  <UIcon
                    name="i-lucide-arrow-right"
                    class="size-4"
                  />
                </button>
                <div class="mt-5 space-y-4">
                  <label class="reception-field">
                    {{ t('aiReception.greeting') }}
                    <textarea
                      v-model="form.greeting"
                      rows="2"
                      maxlength="450"
                      :placeholder="t('aiReception.greetingExample')"
                    />
                  </label>
                  <label class="reception-field">
                    {{ t('aiReception.facts') }}
                    <textarea
                      v-model="form.clinic_info"
                      rows="4"
                      maxlength="6000"
                      :placeholder="t('aiReception.factsExample')"
                    />
                  </label>
                  <p class="reception-help">
                    {{ t('aiReception.factsHelp') }}
                  </p>
                </div>
              </div>
              <div class="reception-section">
                <div class="flex gap-3 items-center">
                  <UIcon
                    name="i-lucide-calendar-check"
                    class="size-5 text-primary shrink-0"
                  />
                  <h2 class="text-h3 flex-1">
                    {{ t('aiReception.booking') }}
                  </h2>
                  <USwitch
                    v-model="form.booking_enabled"
                    :aria-label="t('aiReception.booking')"
                  />
                </div>
                <p class="reception-help">
                  {{ t('aiReception.bookingHelp') }}
                </p>
                <template v-if="form.booking_enabled">
                  <p
                    v-if="!settings.schedules_active"
                    class="reception-note mt-3"
                  >
                    {{ t('aiReception.scheduleRequired') }}
                  </p>
                  <div class="reception-grid mt-4">
                    <label class="reception-field">
                      {{ t('aiReception.doctor') }}
                      <select v-model="form.professional_id">
                        <option :value="null">{{ t('aiReception.pickDoctor') }}</option>
                        <option
                          v-for="item in settings.professionals"
                          :key="item.id"
                          :value="item.id"
                        >{{ item.name }}</option>
                      </select>
                    </label>
                    <label class="reception-field">
                      {{ t('aiReception.room') }}
                      <select v-model="form.cabinet_id">
                        <option :value="null">{{ t('aiReception.noRoom') }}</option>
                        <option
                          v-for="room in settings.cabinets"
                          :key="room.id"
                          :value="room.id"
                        >{{ room.name }}</option>
                      </select>
                    </label>
                    <label class="reception-field">
                      {{ t('aiReception.duration') }}
                      <select v-model="form.slot_minutes">
                        <option
                          v-for="mins in [15, 30, 45, 60]"
                          :key="mins"
                          :value="mins"
                        >{{ t('aiReception.mins', { mins }) }}</option>
                      </select>
                    </label>
                    <label class="reception-field">
                      {{ t('aiReception.horizon') }}
                      <input
                        v-model.number="form.horizon_days"
                        type="number"
                        min="1"
                        max="30"
                      >
                    </label>
                  </div>
                </template>
              </div>
              <div class="reception-section">
                <div class="flex items-center gap-3">
                  <UIcon
                    name="i-lucide-sparkles"
                    class="size-5 text-primary shrink-0"
                  />
                  <h2 class="text-h3 flex-1">
                    {{ t('aiReception.ai') }}
                  </h2>
                  <USwitch
                    v-model="form.llm_enabled"
                    :aria-label="t('aiReception.ai')"
                    data-testid="enable-openai"
                  />
                </div>
                <p class="reception-help">
                  {{ t('aiReception.aiHelp') }}
                </p>
                <div class="flex items-center gap-3 mt-5">
                  <UIcon
                    name="i-lucide-audio-lines"
                    class="size-5 text-primary shrink-0"
                  />
                  <h2 class="text-h3 flex-1">
                    {{ t('aiReception.transcription') }}
                  </h2>
                  <USwitch
                    v-model="form.transcribe_enabled"
                    :aria-label="t('aiReception.transcription')"
                    aria-describedby="transcription-help"
                    data-testid="enable-transcription"
                  />
                </div>
                <p
                  id="transcription-help"
                  class="reception-help"
                >
                  {{ t('aiReception.transcriptionHelp') }}
                </p>
                <template v-if="form.llm_enabled || form.transcribe_enabled || settings.configured.openai_api_key || secrets.openai_api_key !== undefined">
                  <div class="reception-grid mt-4">
                    <label
                      v-if="form.llm_enabled"
                      class="reception-field"
                    >
                      {{ t('aiReception.model') }}
                      <input
                        v-model.trim="form.openai_model"
                        autocomplete="off"
                      >
                    </label>
                    <ReceptionSecret
                      v-model="secrets.openai_api_key"
                      name="openai_api_key"
                      :configured="settings.configured.openai_api_key"
                    />
                  </div>
                  <p
                    v-if="form.llm_enabled || form.transcribe_enabled"
                    class="reception-note mt-4"
                  >
                    {{ t('aiReception.consent') }}
                  </p>
                </template>
              </div>
            </section>
            <ReceptionChannels
              v-else-if="current === 'channels'"
              v-model:form="form"
              v-model:secrets="secrets"
              v-model:current="opened"
              :settings="settings"
            />
            <ReceptionOutbound
              v-else-if="current === 'outbound'"
              v-model:form="form"
              :settings="settings"
              :dirty="dirty"
              @configure-voice="configureVoice"
              @configure-assistant="tab = 'assistant'"
            />
          </fieldset>
          <ReceptionAnalytics v-if="tab === 'analytics'" />
          <ReceptionHandoffs
            v-show="tab === 'staff'"
            @count="count = $event"
          />
        </div>
        <aside
          v-show="!wide"
          class="preview"
          :class="{ 'show-preview': tab === 'preview' }"
        >
          <ReceptionPreview
            :key="version"
            :greeting="settings.greeting"
            :language="settings.voice_language"
            :llm="settings.llm_enabled"
            :dirty="dirty"
            @pending="testing = $event"
          />
        </aside>
      </div>
      <footer
        v-if="dirty"
        class="save-bar"
      >
        <p
          v-if="attempted && problem"
          role="alert"
          class="text-sm text-error"
        >
          {{ t('aiReception.' + problem.message, { channel: problem.channel ? t('aiReception.channel.' + problem.channel) : '' }) }}
        </p>
        <p
          v-else-if="saveError"
          role="alert"
          class="text-sm text-error"
        >
          {{ t('aiReception.failed') }}
        </p>
        <p
          v-else
          class="text-sm text-muted"
        >
          {{ t('aiReception.unsaved') }}
        </p>
        <div class="flex items-center gap-2">
          <UButton
            color="neutral"
            variant="ghost"
            :disabled="saving"
            @click="discard"
          >
            {{ t('common.cancel') }}
          </UButton>
          <UButton
            icon="i-lucide-save"
            :loading="saving"
            :disabled="testing"
            data-testid="reception-save"
            @click="persist()"
          >
            {{ t('common.save') }}
          </UButton>
        </div>
      </footer>
      <UModal
        v-model:open="confirmingCalls"
        :title="t('aiReception.outbound.confirmTitle')"
        :description="t('aiReception.outbound.confirmHelp')"
        :ui="{ footer: 'flex-wrap justify-end' }"
      >
        <template #body>
          <p class="reception-note">
            {{ t('aiReception.outbound.confirmSchedule', {
              start: String(form.outbound_start_hour).padStart(2, '0'),
              end: String(form.outbound_end_hour).padStart(2, '0'),
              zone: settings.timezone,
              limit: form.outbound_daily_limit,
              hours: form.outbound_hours_before
            }) }}
          </p>
        </template>
        <template #footer>
          <UButton
            color="neutral"
            variant="outline"
            @click="confirmingCalls = false"
          >
            {{ t('common.cancel') }}
          </UButton>
          <UButton
            data-testid="confirm-outbound-enable"
            @click="persist(true)"
          >
            {{ t('aiReception.outbound.confirmButton') }}
          </UButton>
        </template>
      </UModal>
    </template>
  </div>
</template>

<style>
.reception { min-width: 0; max-width: 78rem; margin: 0 auto; color: var(--color-text); }
.reception-fields { min-width: 0; }
.reception .reception-workspace { display: grid; gap: 1.25rem; grid-template-columns: minmax(0, 1fr); align-items: start; }
.reception .reception-tabs {
  display: grid;
  grid-template-columns: repeat(2,minmax(0,1fr));
  gap: 3px;
  padding: 4px;
  border-radius: 12px;
  background: var(--color-surface-sunken);
  margin-bottom: 1rem;
}
.reception-tabs button {
  min-height: 42px;
  font-weight: 550;
  font-size: .85rem;
  border-radius: 9px;
  color: var(--color-text-muted);
  padding: 4px;
  overflow-wrap: anywhere;
}
.reception-tabs button[aria-pressed="true"] {
  color: var(--color-primary);
  background: var(--color-surface);
  box-shadow: var(--shadow-xs);
}
.reception-tabs button span {
  margin-inline-start: .25rem;
  padding: .15rem .45rem;
  background: var(--color-primary-soft);
  color: var(--color-primary-soft-text);
  border-radius: 1rem;
}
.reception-panel {
  background: var(--color-surface);
  border-radius: var(--radius-lg);
  border: 1px solid var(--color-border);
  box-shadow: var(--shadow-xs);
  overflow: hidden;
}
.reception-section { padding: clamp(1rem, 2vw, 1.5rem); }
.reception-section + .reception-section { border-top: 1px solid var(--color-border); }
.reception-help { color: var(--color-text-subtle); line-height: 1.55; font-size: .875rem; margin-top: .35rem; }
.reception-note {
  border-radius: var(--radius-md);
  background: var(--color-surface-muted);
  padding: .8rem 1rem;
  color: var(--color-text-muted);
  line-height: 1.55;
  font-size: .83rem;
}
.reception-grid {
  display: grid;
  gap: 1rem;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 12rem), 1fr));
}
.reception-field { min-width: 0; font-size: .875rem; font-weight: 550; }
.reception-field:not(form) { display: grid; gap: .35rem; align-content: start; }
.reception-field :is(input, select, textarea) {
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  min-width: 0;
  width: 100%;
  min-height: 44px;
  font-weight: 400;
  color: var(--color-text);
  padding: .6rem .75rem;
  font-size: 1rem;
  line-height: 1.5;
}
.reception-field :is(input,textarea)::placeholder { color: var(--color-text-subtle); opacity: .85; }
.reception-field :is(input,textarea):is(:disabled,:read-only) { background: var(--color-surface-muted); color: var(--color-text-muted); }
.reception-field :is(input, select, textarea):focus-visible { outline: 2px solid var(--color-primary); outline-offset: 1px; }
.reception-field textarea { resize: vertical; }
.reception-icon {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 2.55rem;
  height: 2.55rem;
  border-radius: 12px;
  background: var(--color-primary-soft);
  color: var(--color-primary-soft-text);
}
.reception .channel-whatsapp { color: var(--color-success-text); background: var(--color-success-soft); }
.reception .channel-instagram { color: #9e2764; background: #ffe8f1; }
.reception .channel-voice { color: var(--color-info-text); background: var(--color-info-soft); }
.reception .save-bar {
  position: sticky;
  bottom: .6rem;
  z-index: 5;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: .5rem;
  flex-wrap: wrap;
  margin-top: 1rem;
  padding: .85rem 1rem;
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
  box-shadow: var(--shadow-md);
}
.reception .save-bar > div { margin-inline-start: auto; }
.reception .preview { min-width: 0; }
.reception .preview:not(.show-preview), .reception .preview-open { display: none; }
@media (min-width: 620px) {
  .reception .reception-tabs { grid-template-columns: repeat(3, minmax(0,1fr)); }
  .reception-field :is(input, select, textarea) { font-size: .875rem; }
}
@media (min-width: 1180px) {
  .reception .reception-workspace { grid-template-columns: minmax(0, 1fr) minmax(19rem, 33%); }
  .reception .reception-tabs { grid-template-columns: repeat(5, minmax(0,1fr)); }
  .reception .reception-wide { grid-template-columns: minmax(0, 1fr); }
  .reception .reception-tabs button:last-child { display: none; }
  .reception .preview, .reception .preview:not(.show-preview) { display: block; position: sticky; top: 5rem; }
  .reception .preview-open { display: block; }
}
</style>
