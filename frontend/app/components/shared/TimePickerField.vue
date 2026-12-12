<script setup lang="ts">
/**
 * TimePickerField — start-time picker in the Untitled UI select pattern:
 * a trigger with a clock icon opening a searchable list of slots aligned
 * to the clinic grid (``step`` minutes). A value off the grid (e.g. an
 * appointment dragged to 09:10) stays selectable instead of being lost.
 *
 * v-model is ``HH:MM`` — the same shape ``<input type="time">`` produces.
 */

const props = withDefaults(defineProps<{
  modelValue: string
  step?: number
  from?: string
  to?: string
  invalid?: boolean
  size?: 'md' | 'lg'
}>(), {
  step: 15,
  from: '00:00',
  to: '23:59',
  invalid: false,
  size: 'md'
})

const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const { t } = useI18n()

function toMinutes(hhmm: string): number {
  const [h, m] = hhmm.split(':').map(Number)
  return (h ?? 0) * 60 + (m ?? 0)
}

function toHhmm(total: number): string {
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
}

const items = computed(() => {
  const step = Math.max(5, props.step)
  const slots: string[] = []
  for (let m = toMinutes(props.from); m <= toMinutes(props.to); m += step) slots.push(toHhmm(m))
  if (/^\d{2}:\d{2}$/.test(props.modelValue) && !slots.includes(props.modelValue)) {
    slots.push(props.modelValue)
    slots.sort((a, b) => toMinutes(a) - toMinutes(b))
  }
  return slots
})

const value = computed({
  get: () => props.modelValue || undefined,
  set: (v: string | undefined) => { if (v) emit('update:modelValue', v) }
})
</script>

<template>
  <USelectMenu
    v-model="value"
    :items="items"
    icon="i-lucide-clock"
    :size="size"
    :search-input="{ placeholder: t('common.searchTime', 'Search…') }"
    :placeholder="t('common.selectTime', 'Select time')"
    :color="invalid ? 'error' : 'neutral'"
    :highlight="invalid"
    :aria-invalid="invalid || undefined"
    class="w-full tnum"
    :ui="{ content: 'max-h-72' }"
  />
</template>
