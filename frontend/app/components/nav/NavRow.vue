<script setup lang="ts">
defineProps<{
  to: string
  label: string
  icon: string
  active: boolean
  padded?: 'compact' | 'roomy'
  hideLabel?: boolean
  count?: number
}>()
</script>

<template>
  <NuxtLink
    :to="to"
    :title="label"
    :aria-label="label"
    :aria-current="active ? 'page' : undefined"
    class="flex min-h-11 items-center gap-3 rounded-xl px-3 text-ui transition-colors"
    :class="[
      hideLabel && 'justify-center',
      active ? 'bg-(--color-primary-soft) font-semibold text-(--color-primary-soft-text)' : 'text-muted hover:bg-surface-muted hover:text-default'
    ]"
  >
    <UIcon
      :name="icon"
      class="size-[19px] shrink-0"
    />
    <span
      v-if="!hideLabel"
      class="min-w-0 truncate"
    >{{ label }}</span>
    <span
      v-if="!hideLabel && count && count > 0"
      class="ms-auto rounded-md bg-surface-muted px-1.5 py-0.5 text-caption text-subtle tnum"
    >
      {{ count > 99 ? '99+' : count }}
    </span>
  </NuxtLink>
</template>
