<script setup lang="ts">
import type { SecretKey } from '../../composables/useAiReception'

const props = defineProps<{ name: SecretKey, configured?: boolean }>()
const value = defineModel<string | undefined>()
const { t } = useI18n()
const cleared = computed(() => props.configured && value.value === '')

function update(event: Event) {
  // Blanking a field cancels the replacement. Only the explicit removal
  // button marks a previously saved key for deletion.
  value.value = (event.target as HTMLInputElement).value.trim() || undefined
}
</script>

<template>
  <div class="reception-field">
    <label :for="'secret-' + name">{{ t('aiReception.keys.' + name) }}</label>
    <div class="flex items-center gap-1">
      <input
        :id="'secret-' + name"
        :value="value"
        type="password"
        autocomplete="new-password"
        spellcheck="false"
        autocapitalize="off"
        :placeholder="cleared ? t('aiReception.marked') : configured ? t('aiReception.replace') : t('aiReception.enterSecret')"
        :disabled="cleared"
        @input="update"
      >
      <UButton
        v-if="configured"
        type="button"
        variant="ghost"
        :color="cleared ? 'neutral' : 'error'"
        :icon="cleared ? 'i-lucide-undo-2' : 'i-lucide-trash-2'"
        :aria-label="t(cleared ? 'aiReception.restore' : 'aiReception.remove', { key: t('aiReception.keys.' + name) })"
        @click="value = cleared ? undefined : ''"
      />
    </div>
  </div>
</template>
