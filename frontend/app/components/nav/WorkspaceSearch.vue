<script setup lang="ts">
import type { PaginatedResponse, Patient } from '~/types'

const { t } = useI18n()
const api = useApi()
const route = useRoute()
const open = ref(false)
const query = ref('')
const results = ref<Patient[]>([])
const busy = ref(false)
const failed = ref(false)
const index = ref(-1)
const retry = ref(0)
const search = computed(() => query.value.trim())
const prefix = useId()

function shortcut(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && !event.shiftKey && !event.altKey && event.code === 'KeyK') {
    if (!open.value && document.querySelector('[role="dialog"][data-state="open"]')) return
    event.preventDefault()
    open.value = !open.value
  }
}
onMounted(() => window.addEventListener('keydown', shortcut))
onBeforeUnmount(() => window.removeEventListener('keydown', shortcut))
watch(() => route.fullPath, () => {
  open.value = false
})
watch(open, (show) => {
  if (!show) query.value = ''
})

watch([search, retry, open], ([term], _, cleanup) => {
  results.value = []
  index.value = -1
  failed.value = false
  busy.value = open.value && term.length >= 2
  if (!busy.value) return
  const controller = new AbortController()
  const timer = setTimeout(async () => {
    try {
      const response = await api.get<PaginatedResponse<Patient>>('/api/v1/patients', {
        query: { search: term, page_size: 8 },
        signal: controller.signal
      })
      if (!controller.signal.aborted) results.value = response.data
    } catch {
      if (!controller.signal.aborted) failed.value = true
    } finally {
      if (!controller.signal.aborted) busy.value = false
    }
  }, 250)
  cleanup(() => {
    clearTimeout(timer)
    controller.abort()
  })
})

function move(delta: number) {
  if (!results.value.length) return
  index.value = Math.min(results.value.length - 1, Math.max(0, index.value + delta))
  document.getElementById(prefix + index.value)?.scrollIntoView({ block: 'nearest' })
}

function select(patient?: Patient) {
  if (!patient) return
  open.value = false
  navigateTo('/patients/' + patient.id)
}
</script>

<template>
  <button
    class="flex size-11 items-center justify-center gap-2 rounded-lg text-subtle transition hover:text-default sm:h-10 sm:w-auto sm:flex-1 sm:justify-start sm:border sm:border-default sm:bg-surface-muted sm:px-3 lg:max-w-[24rem]"
    type="button"
    :aria-label="t('dashboard.quickActions.search')"
    aria-haspopup="dialog"
    aria-keyshortcuts="Control+K Meta+K"
    data-testid="workspace-search"
    @click="open = true"
  >
    <UIcon
      name="i-lucide-search"
      class="size-[18px] shrink-0"
    />
    <span class="hidden min-w-0 truncate text-sm sm:block">{{ t('dashboard.quickActions.search') }}</span>
    <kbd class="ms-auto hidden rounded border border-default bg-surface px-1.5 py-0.5 text-xs lg:block">⌘ / Ctrl K</kbd>
  </button>
  <UModal
    v-model:open="open"
    :title="t('dashboard.quickActions.search')"
    :ui="{ body: 'space-y-3' }"
  >
    <template #body>
      <UInput
        v-model="query"
        class="w-full"
        autofocus
        size="xl"
        icon="i-lucide-search"
        autocomplete="off"
        :placeholder="t('dashboard.quickActions.searchPlaceholder')"
        :aria-label="t('dashboard.quickActions.searchPlaceholder')"
        role="combobox"
        aria-autocomplete="list"
        :aria-expanded="!!results.length"
        :aria-controls="prefix"
        :aria-activedescendant="index >= 0 ? prefix + index : undefined"
        :loading="busy"
        @keydown.down.prevent="move(1)"
        @keydown.up.prevent="move(-1)"
        @keydown.enter.prevent="select(results[index] ?? (results.length === 1 ? results[0] : undefined))"
      />
      <div
        v-if="failed"
        role="alert"
      >
        <UButton
          icon="i-lucide-refresh-cw"
          @click="retry++"
        >
          {{ t('common.retry') }}
        </UButton>
      </div>
      <p
        v-else-if="!busy && !results.length"
        class="text-sm text-muted"
        role="status"
      >
        {{ search.length < 2 ? t('workspace.searchHint') : t('selector.noMatches') }}
      </p>
      <ul
        :id="prefix"
        role="listbox"
        :aria-label="t('nav.patients')"
        class="divide-y divide-default"
      >
        <li
          v-for="(patient, i) in results"
          :id="prefix + i"
          :key="patient.id"
          role="option"
          :aria-selected="index === i"
          class="flex min-h-14 cursor-pointer items-center gap-3 rounded-lg px-3 py-2 hover:bg-surface-muted aria-selected:bg-(--color-primary-soft)"
          @click="select(patient)"
        >
          <UIcon
            name="i-lucide-user-round"
            class="size-5 shrink-0 text-subtle"
          />
          <span class="min-w-0 flex-1 break-words text-start font-medium">
            {{ patient.last_name }} {{ patient.first_name }}
            <span class="block text-xs text-muted">{{ patient.phone || patient.email }}</span>
          </span>
          <UIcon
            name="i-lucide-arrow-up-right"
            class="size-4 shrink-0"
          />
        </li>
      </ul>
    </template>
  </UModal>
</template>
