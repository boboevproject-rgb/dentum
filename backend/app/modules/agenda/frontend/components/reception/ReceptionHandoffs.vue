<script setup lang="ts">
import type { ApiResponse } from '~~/app/types'
import { channelIcons, receptionPath, type Handoff } from '../../composables/useAiReception'

const emit = defineEmits<{ count: [value: number] }>()
const { t, locale, te } = useI18n()
const api = useApi()
const list = ref<Handoff[]>([])
const loading = ref(true)
const failed = ref(false)
const resolving = ref('')
const confirming = ref('')
const toast = useToast()

async function refresh() {
  loading.value = true
  try {
    list.value = (await api.get<ApiResponse<Handoff[]>>(receptionPath + '/handoffs')).data
    emit('count', list.value.length)
    failed.value = false
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

async function resolve(id: string) {
  if (resolving.value || loading.value) return
  resolving.value = id
  try {
    await api.post(receptionPath + '/handoffs/' + id + '/resolve')
    list.value = list.value.filter(item => item.id !== id)
    emit('count', list.value.length)
    confirming.value = ''
    toast.add({ title: t('aiReception.resolved'), color: 'success' })
  } catch {
    toast.add({ title: t('aiReception.resolveFailed'), color: 'error' })
  } finally {
    resolving.value = ''
  }
}

onMounted(refresh)
</script>

<template>
  <section class="reception-panel">
    <header class="reception-section flex items-start gap-2 justify-between">
      <div>
        <h2 class="text-h2">
          {{ t('aiReception.staffTitle') }}
        </h2>
        <p class="reception-help">
          {{ t('aiReception.staffHelp') }}
        </p>
      </div>
      <UButton
        icon="i-lucide-refresh-cw"
        :aria-label="t('aiReception.refresh')"
        :loading="loading"
        :disabled="!!resolving"
        variant="outline"
        @click="refresh"
      />
    </header>
    <USkeleton
      v-if="loading"
      class="m-5 h-28"
    />
    <UAlert
      v-else-if="failed"
      color="warning"
      :title="t('errors.loadFailed')"
      :actions="[{ label: t('common.retry'), onClick: refresh }]"
    />
    <EmptyState
      v-else-if="!list.length"
      icon="i-lucide-inbox"
      :title="t('aiReception.empty')"
    />
    <template v-else>
      <article
        v-for="item in list"
        :key="item.id"
        class="reception-section space-y-3"
      >
        <div class="flex items-center gap-2 flex-wrap">
          <UIcon
            :name="channelIcons[item.channel]"
            class="size-5"
          />
          <span class="text-h3">{{ t('aiReception.channel.' + item.channel) }}</span>
          <time
            class="text-caption text-muted"
            :datetime="item.created_at"
          >{{ new Date(item.created_at).toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' }) }}</time>
        </div>
        <p class="text-sm font-medium break-all">
          {{ item.sender }}
        </p>
        <p
          v-if="item.text"
          class="min-w-0 text-sm whitespace-pre-wrap [overflow-wrap:anywhere]"
        >
          {{ item.text }}
        </p>
        <div class="flex flex-wrap items-center justify-between gap-3">
          <span
            class="min-w-0 text-sm [overflow-wrap:anywhere]"
            :class="item.reason === 'urgent' ? 'text-error font-semibold' : 'text-muted'"
          >{{ te('aiReception.reason.' + item.reason) ? t('aiReception.reason.' + item.reason) : t('aiReception.review') }}</span>
          <div
            v-if="confirming === item.id"
            class="flex gap-2"
          >
            <UButton
              color="neutral"
              variant="ghost"
              :disabled="!!resolving"
              @click="confirming = ''"
            >
              {{ t('common.cancel') }}
            </UButton>
            <UButton
              :loading="resolving === item.id"
              @click="resolve(item.id)"
            >
              {{ t('aiReception.done') }}
            </UButton>
          </div>
          <UButton
            v-else
            icon="i-lucide-check"
            variant="soft"
            :disabled="!!resolving"
            @click="confirming = item.id"
          >
            {{ t('aiReception.resolve') }}
          </UButton>
        </div>
      </article>
    </template>
  </section>
</template>
