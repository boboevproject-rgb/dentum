<script setup lang="ts">
import {
  channels, channelIcons, channelSecrets,
  type Channel, type ReceptionForm, type ReceptionSettings, type Secrets
} from '../../composables/useAiReception'

const props = defineProps<{ settings: ReceptionSettings }>()
const form = defineModel<ReceptionForm>('form', { required: true })
const secrets = defineModel<Secrets>('secrets', { required: true })
const current = defineModel<Channel | null>('current', { required: true })
const { t } = useI18n()
const toast = useToast()

watch(() => form.value.voice_language, (lang) => {
  if (lang === 'tg-TJ') form.value.voice_provider = 'elevenlabs'
})

function callback(channel: Channel): string {
  const path = props.settings.callback_urls[channel]
  if (!path) return ''
  return path.startsWith('/') ? window.location.origin + path : path
}

async function copy(url: string) {
  try {
    await navigator.clipboard.writeText(url)
    toast.add({ title: t('aiReception.copied'), color: 'success' })
  } catch {
    toast.add({ title: t('aiReception.manualCopy'), color: 'warning' })
  }
}
</script>

<template>
  <div class="space-y-4">
    <div class="reception-panel">
      <div class="reception-section">
        <h2 class="text-h2">
          {{ t('aiReception.inbound') }}
        </h2>
        <p class="reception-help">
          {{ t('aiReception.channelHelp') }}
        </p>
      </div>
      <section
        v-for="channel in channels"
        :key="channel"
        :data-testid="'channel-' + channel"
        class="reception-section"
      >
        <button
          type="button"
          class="flex items-center gap-3 w-full text-start rounded-lg"
          :aria-expanded="current === channel"
          :aria-controls="'configure-' + channel"
          @click="current = current === channel ? null : channel"
        >
          <span
            class="reception-icon"
            :class="'channel-' + channel"
          >
            <UIcon
              :name="channelIcons[channel]"
              class="size-5"
            />
          </span>
          <span class="min-w-0 flex-1">
            <span class="text-h3 block">{{ t('aiReception.channel.' + channel) }}</span>
            <span class="text-caption text-muted">{{ t('aiReception.provider.' + channel) }}</span>
          </span>
          <span
            class="text-caption font-medium"
            :class="settings.enabled && settings[`${channel}_enabled`] ? 'text-primary' : 'text-muted'"
          >
            {{ t(settings.enabled && settings[`${channel}_enabled`] ? 'aiReception.on' : 'aiReception.off') }}
          </span>
          <UIcon
            name="i-lucide-chevron-down"
            class="size-4 text-muted shrink-0"
            :class="{ 'rotate-180': current === channel }"
          />
        </button>

        <div
          v-show="current === channel"
          :id="'configure-' + channel"
          class="mt-5 space-y-4"
        >
          <USwitch
            v-model="form[`${channel}_enabled`]"
            :label="t('aiReception.activate.' + channel)"
          />
          <p class="reception-help">
            {{ t('aiReception.connect.' + channel) }}
          </p>
          <div
            v-if="callback(channel)"
            class="reception-field"
          >
            <label :for="'callback-' + channel">{{ t('aiReception.callback') }}</label>
            <div class="flex items-center gap-1">
              <input
                :id="'callback-' + channel"
                :value="callback(channel)"
                dir="ltr"
                readonly
                @focus="($event.target as HTMLInputElement).select()"
              >
              <UButton
                type="button"
                variant="soft"
                icon="i-lucide-copy"
                :aria-label="t('aiReception.copyCallback')"
                @click="copy(callback(channel))"
              />
            </div>
          </div>
          <p
            v-else
            class="reception-note"
          >
            {{ t('aiReception.saveForUrl') }}
          </p>
          <div class="reception-grid">
            <template v-if="channel === 'voice'">
              <label class="reception-field">
                Twilio Account SID
                <input
                  v-model.trim="form.twilio_account_sid"
                  dir="ltr"
                  autocomplete="off"
                  placeholder="AC…"
                >
              </label>
              <label class="reception-field">
                {{ t('aiReception.speech') }}
                <select
                  v-model="form.voice_language"
                  data-testid="voice-language"
                >
                  <option value="ru-RU">Русский</option>
                  <option value="tg-TJ">Тоҷикӣ</option>
                  <option value="en-US">English</option>
                </select>
              </label>
              <label class="reception-field">
                {{ t('aiReception.voiceNumber') }}
                <input
                  v-model.trim="form.voice_number"
                  type="tel"
                  dir="ltr"
                  autocomplete="off"
                  placeholder="+…"
                >
              </label>
              <label class="reception-field">
                {{ t('aiReception.transferNumber') }}
                <input
                  v-model.trim="form.handoff_number"
                  type="tel"
                  dir="ltr"
                  autocomplete="off"
                  placeholder="+…"
                >
              </label>
            </template>
            <template v-else>
              <label
                v-if="channel === 'whatsapp'"
                class="reception-field"
              >
                WhatsApp Phone Number ID
                <input
                  v-model.trim="form.wa_phone_id"
                  dir="ltr"
                  inputmode="numeric"
                  autocomplete="off"
                >
              </label>
              <label
                v-else
                class="reception-field"
              >
                Instagram Account ID
                <input
                  v-model.trim="form.ig_account_id"
                  dir="ltr"
                  inputmode="numeric"
                  autocomplete="off"
                >
              </label>
              <label class="reception-field">
                {{ t('aiReception.graphVersion') }}
                <input
                  v-model.trim="form.meta_version"
                  dir="ltr"
                  autocomplete="off"
                  placeholder="v24.0"
                >
              </label>
            </template>
            <ReceptionSecret
              v-for="key in channelSecrets[channel]"
              :key="key"
              v-model="secrets[key]"
              :name="key"
              :configured="settings.configured[key]"
            />
          </div>
          <section
            v-if="channel === 'voice'"
            class="space-y-3 pt-3 border-t border-default"
          >
            <h3 class="text-h3 flex items-center gap-2">
              <UIcon
                name="i-lucide-audio-lines"
                class="size-5 text-primary"
              />
              {{ t('aiReception.speechEngine.title') }}
            </h3>
            <label class="reception-field">
              {{ t('aiReception.speechEngine.provider') }}
              <select
                v-model="form.voice_provider"
                data-testid="voice-provider"
              >
                <option
                  value="twilio"
                  :disabled="form.voice_language === 'tg-TJ'"
                >{{ t('aiReception.speechEngine.standard') }}</option>
                <option value="elevenlabs">{{ t('aiReception.speechEngine.natural') }}</option>
              </select>
            </label>
            <p
              v-if="form.voice_language === 'tg-TJ'"
              class="reception-note"
            >
              {{ t('aiReception.speechEngine.tajik') }}
            </p>
            <template v-if="form.voice_provider === 'elevenlabs'">
              <div class="reception-grid">
                <label class="reception-field">
                  {{ t('aiReception.speechEngine.voiceId') }}
                  <input
                    v-model.trim="form.elevenlabs_voice_id"
                    data-testid="elevenlabs-id"
                    autocomplete="off"
                    autocapitalize="off"
                    :spellcheck="false"
                    maxlength="64"
                    dir="ltr"
                  >
                </label>
                <ReceptionSecret
                  v-model="secrets.elevenlabs_api_key"
                  name="elevenlabs_api_key"
                  :configured="settings.configured.elevenlabs_api_key"
                />
              </div>
              <p class="reception-help">
                {{ t('aiReception.speechEngine.disclosure') }}
              </p>
            </template>
          </section>
          <p class="reception-note">
            {{ t(channel === 'voice' ? 'aiReception.voiceGuide' : 'aiReception.metaGuide') }}
          </p>
        </div>
      </section>
    </div>

    <p class="reception-help flex items-start gap-2">
      <UIcon
        name="i-lucide-lock-keyhole"
        class="size-4 shrink-0 mt-0.5"
      />
      {{ t('aiReception.tokensHelp') }}
    </p>
  </div>
</template>
