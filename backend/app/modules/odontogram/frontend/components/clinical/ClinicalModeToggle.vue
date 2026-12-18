<script setup lang="ts">
/**
 * ClinicalModeToggle — compact, responsive navigation for the patient
 * clinical workspace. Every mode remains one tap away on touch screens
 * and arrow-key accessible on desktop.
 */
import type { ClinicalMode } from '~~/app/types'

interface ModeBadges {
  diagnosis?: string | number
  plans?: string | number
  appointments?: string | number
  history?: string | number
}

const props = defineProps<{
  modelValue: ClinicalMode
  available?: ClinicalMode[]
  badges?: ModeBadges
}>()

const emit = defineEmits<{
  'update:modelValue': [mode: ClinicalMode]
}>()

const { t } = useI18n()
const tablist = ref<HTMLElement | null>(null)

const options = computed(() => [
  {
    value: 'diagnosis',
    label: t('clinical.modes.diagnosis'),
    icon: 'i-lucide-stethoscope',
    badge: props.badges?.diagnosis
  },
  {
    value: 'plans',
    label: t('clinical.modes.plans'),
    icon: 'i-lucide-clipboard-list',
    badge: props.badges?.plans
  },
  {
    value: 'appointments',
    label: t('clinical.modes.appointments'),
    icon: 'i-lucide-calendar',
    badge: props.badges?.appointments
  },
  {
    value: 'history',
    label: t('clinical.modes.history'),
    icon: 'i-lucide-history',
    badge: props.badges?.history
  }
].filter(option => !props.available || props.available.includes(option.value as ClinicalMode)))

function handleKeydown(event: KeyboardEvent, index: number) {
  let nextIndex = index

  if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
    nextIndex = (index + 1) % options.value.length
  } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
    nextIndex = (index - 1 + options.value.length) % options.value.length
  } else if (event.key === 'Home') {
    nextIndex = 0
  } else if (event.key === 'End') {
    nextIndex = options.value.length - 1
  } else {
    return
  }

  event.preventDefault()
  const nextOption = options.value[nextIndex]
  if (!nextOption) return

  emit('update:modelValue', nextOption.value as ClinicalMode)
  nextTick(() => {
    tablist.value
      ?.querySelector<HTMLButtonElement>('[data-clinical-mode="' + nextOption.value + '"]')
      ?.focus()
  })
}
</script>

<template>
  <div
    ref="tablist"
    class="clinical-mode-nav grid gap-1 rounded-xl border border-default bg-surface p-1"
    role="tablist"
    :aria-label="t('patientDetail.tabs.clinical')"
  >
    <button
      v-for="(option, index) in options"
      :id="'clinical-mode-' + option.value"
      :key="option.value"
      type="button"
      role="tab"
      :data-clinical-mode="option.value"
      :aria-selected="modelValue === option.value"
      aria-controls="clinical-mode-panel"
      :tabindex="modelValue === option.value ? 0 : -1"
      class="clinical-mode-button flex min-w-0 min-h-11 items-center justify-center gap-2 rounded-lg px-2 py-2"
      :class="{ 'is-active': modelValue === option.value }"
      @click="emit('update:modelValue', option.value as ClinicalMode)"
      @keydown="handleKeydown($event, index)"
    >
      <UIcon
        :name="option.icon"
        class="size-4 shrink-0"
        aria-hidden="true"
      />
      <span class="min-w-0 text-sm font-semibold leading-tight [overflow-wrap:anywhere]">
        {{ option.label }}
      </span>
      <UBadge
        v-if="option.badge != null && option.badge !== ''"
        color="neutral"
        variant="subtle"
        size="xs"
        class="tnum shrink-0"
      >
        {{ option.badge }}
      </UBadge>
    </button>
  </div>
</template>

<style scoped>
.clinical-mode-nav {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 9.5rem), 1fr));
}

@media (max-width: 40rem) {
  .clinical-mode-nav {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.clinical-mode-button {
  color: var(--color-text-muted);
  transition: background-color 160ms ease, color 160ms ease;
  touch-action: manipulation;
}

.clinical-mode-button:hover {
  background: var(--color-surface-muted);
  color: var(--color-text);
}

.clinical-mode-button:focus-visible {
  outline: 2px solid var(--color-primary-accent);
}

.clinical-mode-button.is-active {
  background: var(--color-primary-soft);
  color: var(--color-primary-soft-text);
}

@media (prefers-reduced-motion: reduce) {
  .clinical-mode-button { transition: none; }
}
</style>
