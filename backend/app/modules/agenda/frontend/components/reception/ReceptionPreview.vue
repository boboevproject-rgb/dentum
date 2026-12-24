<script setup lang="ts">
import type { ApiResponse } from '~~/app/types'
import { receptionPath, type PreviewReply, type ReceptionForm } from '../../composables/useAiReception'

const props = defineProps<{ dirty: boolean, greeting: string, llm: boolean, language: ReceptionForm['voice_language'] }>()
const emit = defineEmits<{ pending: [value: boolean] }>()
const { t } = useI18n()
const api = useApi()
const messages = ref<{ patient: boolean, text: string }[]>([])
const input = ref('')
const session = ref<string>()
const status = ref<PreviewReply['status']>('active')
const pending = ref(false)
const failed = ref(false)
const log = ref<HTMLElement>()
const editor = ref<HTMLInputElement>()
const closed = computed(() => status.value !== 'active')
const examples = computed(() => props.language === 'tg-TJ' ? 'exampleTajik' : 'example')

function reset() {
  if (pending.value) return
  messages.value = []
  session.value = undefined
  input.value = ''
  status.value = 'active'
  failed.value = false
  nextTick(() => editor.value?.focus())
}

function scrollToEnd() {
  nextTick(() => {
    if (log.value) log.value.scrollTop = log.value.scrollHeight
  })
}

async function send(message: string) {
  const text = message.trim()
  if (!text || pending.value || props.dirty || closed.value) return
  pending.value = true
  emit('pending', true)
  failed.value = false
  input.value = ''
  messages.value.push({ patient: true, text })
  scrollToEnd()
  try {
    const { data } = await api.post<ApiResponse<PreviewReply>>(
      receptionPath + '/preview', { text, session_id: session.value }, { errorToast: false }
    )
    session.value = data.session_id
    status.value = data.status
    messages.value.push({ patient: false, text: data.text })
  } catch {
    messages.value.pop()
    input.value = text
    failed.value = true
  } finally {
    pending.value = false
    emit('pending', false)
    scrollToEnd()
    if (!closed.value) nextTick(() => editor.value?.focus())
  }
}
</script>

<template>
  <section
    class="reception-panel"
    data-testid="reception-preview"
    :aria-label="t('aiReception.preview')"
  >
    <header class="flex items-center gap-3 px-4 py-3">
      <span class="reception-icon">
        <UIcon
          name="i-lucide-bot-message-square"
          class="size-5"
        />
      </span>
      <div class="flex-1">
        <h2 class="text-h3">
          {{ t('aiReception.preview') }}
        </h2>
        <p class="text-caption text-muted">
          {{ t('aiReception.simulated') }}
        </p>
      </div>
      <UButton
        v-if="messages.length"
        icon="i-lucide-rotate-ccw"
        :aria-label="t('aiReception.restart')"
        :title="t('aiReception.restart')"
        variant="ghost"
        color="neutral"
        :disabled="pending"
        @click="reset"
      />
    </header>
    <div
      ref="log"
      role="log"
      aria-live="polite"
      class="conversation"
    >
      <p
        v-if="greeting"
        class="bubble"
      >
        {{ greeting }}
      </p>
      <div
        v-if="!messages.length"
        class="mt-auto"
      >
        <p class="text-caption text-muted mb-2">
          {{ t('aiReception.examples') }}
        </p>
        <button
          v-for="example in ['book', 'info', 'operator']"
          :key="example"
          type="button"
          :disabled="dirty || pending"
          class="example"
          @click="send(t(`aiReception.${examples}.${example}`))"
        >
          {{ t(`aiReception.${examples}.${example}`) }}
        </button>
      </div>
      <p
        v-for="(message, i) in messages"
        :key="i"
        class="bubble"
        :class="{ patient: message.patient }"
      >
        {{ message.text }}
      </p>
      <p
        v-if="pending"
        class="text-caption text-muted"
        role="status"
      >
        {{ t('aiReception.typing') }}
      </p>
    </div>

    <div class="p-4 space-y-3">
      <p
        v-if="dirty"
        class="reception-note"
      >
        {{ t('aiReception.saveBeforeTest') }}
      </p>
      <p
        v-if="failed"
        role="alert"
        class="text-caption text-error"
      >
        {{ t('aiReception.chatFailed') }}
      </p>
      <div
        v-if="closed"
        class="space-y-3"
      >
        <p class="reception-note">
          {{ t('aiReception.outcome.' + status) }}
        </p>
        <UButton
          block
          variant="soft"
          icon="i-lucide-rotate-ccw"
          @click="reset"
        >
          {{ t('aiReception.restart') }}
        </UButton>
      </div>
      <form
        v-else
        class="flex items-center gap-2 reception-field"
        @submit.prevent="send(input)"
      >
        <input
          ref="editor"
          v-model="input"
          :placeholder="t('aiReception.asPatient')"
          :aria-label="t('aiReception.asPatient')"
          :disabled="dirty || pending"
          autocomplete="off"
          maxlength="500"
        >
        <UButton
          type="submit"
          class="size-11 justify-center shrink-0"
          icon="i-lucide-send-horizontal"
          :disabled="dirty || !input.trim()"
          :loading="pending"
          :aria-label="t('aiReception.send')"
        />
      </form>
      <p class="text-caption text-muted">
        {{ t(llm ? 'aiReception.aiSafety' : 'aiReception.testSafety') }}
      </p>
    </div>
  </section>
</template>

<style scoped>
.conversation {
  display: flex;
  flex-direction: column;
  gap: .8rem;
  height: clamp(15rem, 39dvh, 29rem);
  overflow: auto;
  padding: 1.25rem 1rem;
  background: var(--color-canvas);
  border-block: 1px solid var(--color-border-subtle);
}
.conversation > * { flex-shrink: 0; }
.bubble, .example {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  color: var(--color-text);
  font-size: .875rem;
  line-height: 1.55;
  overflow-wrap: anywhere;
  white-space: pre-line;
}
.bubble {
  width: fit-content;
  max-width: 92%;
  padding: .65rem .85rem;
  border-radius: 0 .9rem .9rem .9rem;
}
.patient {
  margin-inline-start: auto;
  background: var(--color-primary-soft);
  border-color: transparent;
  color: var(--color-primary-soft-text);
  border-radius: .9rem .9rem 0 .9rem;
}
.example {
  display: block;
  text-align: start;
  color: var(--color-primary);
  border-radius: 1.35rem;
  margin-top: .45rem;
  padding: .5rem .85rem;
  min-height: 2.625rem;
}
.example:hover:enabled { border-color: var(--color-primary); }
.example:disabled { opacity: .6; cursor: not-allowed; }
</style>
