<script setup lang="ts">
/**
 * DatePickerField — single-date picker following the Untitled UI date
 * picker: a secondary trigger button with the formatted date, a popover
 * with month navigation, a Monday-first day grid (selected day = filled
 * primary circle, today = dot) and a Cancel / Apply footer.
 *
 * v-model is a wall-clock ``YYYY-MM-DD`` string (no timezone maths), the
 * same shape a native ``<input type="date">`` produces, so it drops in
 * where one was used.
 */

const props = withDefaults(defineProps<{
  modelValue: string
  invalid?: boolean
  size?: 'md' | 'lg'
  placeholder?: string
}>(), {
  invalid: false,
  size: 'md',
  placeholder: undefined
})

const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const { t, locale } = useI18n()
const { currentClinic } = useClinicState()
const today = () => clinicNow(currentClinic.value?.timezone)

const open = ref(false)
/** Day picked inside the popover; committed on Apply. */
const draft = ref(props.modelValue)
/** First day of the month the grid shows. */
const viewMonth = ref(monthStart(parseIso(props.modelValue) ?? today()))

function pad(n: number): string {
  return String(n).padStart(2, '0')
}

function toIso(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

function parseIso(value: string): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value ?? '')
  if (!m) return null
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
}

function monthStart(d: Date): Date {
  return new Date(d.getFullYear(), d.getMonth(), 1)
}

const todayIso = ref(toIso(today()))

watch(open, (isOpen) => {
  if (!isOpen) return
  todayIso.value = toIso(today())
  draft.value = props.modelValue
  viewMonth.value = monthStart(parseIso(props.modelValue) ?? today())
})

function formatDay(d: Date): string {
  return new Intl.DateTimeFormat(locale.value, { day: 'numeric', month: 'short', year: 'numeric' }).format(d)
}

const triggerLabel = computed(() => {
  const d = parseIso(props.modelValue)
  return d ? formatDay(d) : (props.placeholder ?? t('common.selectDate', 'Select date'))
})

const draftLabel = computed(() => {
  const d = parseIso(draft.value)
  return d ? formatDay(d) : '—'
})

const monthLabel = computed(() => {
  const label = new Intl.DateTimeFormat(locale.value, { month: 'long', year: 'numeric' }).format(viewMonth.value)
  return label.charAt(0).toUpperCase() + label.slice(1)
})

/** Mon..Sun short names in the current locale (2024-01-01 was a Monday). */
const weekdays = computed(() => {
  const fmt = new Intl.DateTimeFormat(locale.value, { weekday: 'short' })
  return Array.from({ length: 7 }, (_, i) => fmt.format(new Date(2024, 0, 1 + i)))
})

/** Only the weeks the month touches (4–6), Monday first, with spill-over days. */
const days = computed(() => {
  const first = viewMonth.value
  const offset = (first.getDay() + 6) % 7
  const daysInMonth = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate()
  const weeks = Math.ceil((offset + daysInMonth) / 7)
  const start = new Date(first.getFullYear(), first.getMonth(), 1 - offset)
  return Array.from({ length: weeks * 7 }, (_, i) => {
    const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i)
    return {
      iso: toIso(d),
      day: d.getDate(),
      inMonth: d.getMonth() === first.getMonth()
    }
  })
})

function shiftMonth(delta: number) {
  const v = viewMonth.value
  viewMonth.value = new Date(v.getFullYear(), v.getMonth() + delta, 1)
}

function pickToday() {
  const day = today()
  todayIso.value = toIso(day)
  draft.value = todayIso.value
  viewMonth.value = monthStart(day)
}

function apply() {
  if (draft.value) emit('update:modelValue', draft.value)
  open.value = false
}
</script>

<template>
  <UPopover
    v-model:open="open"
    :content="{ align: 'start', sideOffset: 6 }"
  >
    <button
      type="button"
      class="date-trigger"
      :class="[size === 'lg' ? 'h-11 text-base' : 'h-9 text-sm', invalid ? 'is-invalid' : '']"
      :aria-invalid="invalid || undefined"
      aria-haspopup="dialog"
    >
      <UIcon
        name="i-lucide-calendar"
        class="size-4 shrink-0 text-muted"
      />
      <span :class="modelValue ? 'text-default' : 'text-subtle'">{{ triggerLabel }}</span>
    </button>

    <template #content>
      <div
        class="w-[20.5rem] select-none"
        role="dialog"
        :aria-label="t('common.selectDate', 'Select date')"
      >
        <div class="px-5 pt-5 pb-4 space-y-3">
          <div class="flex items-center justify-between">
            <UButton
              icon="i-lucide-chevron-left"
              color="neutral"
              variant="ghost"
              size="sm"
              :aria-label="t('common.previousMonth', 'Previous month')"
              @click="shiftMonth(-1)"
            />
            <span class="text-sm font-semibold text-default">{{ monthLabel }}</span>
            <UButton
              icon="i-lucide-chevron-right"
              color="neutral"
              variant="ghost"
              size="sm"
              :aria-label="t('common.nextMonth', 'Next month')"
              @click="shiftMonth(1)"
            />
          </div>

          <div class="flex gap-3">
            <div class="flex-1 h-10 px-3.5 flex items-center rounded-[var(--radius-md)] border border-default text-sm text-default tnum">
              {{ draftLabel }}
            </div>
            <UButton
              color="neutral"
              variant="outline"
              size="md"
              class="h-10"
              @click="pickToday"
            >
              {{ t('common.today', 'Today') }}
            </UButton>
          </div>

          <div class="grid grid-cols-7 gap-y-1">
            <span
              v-for="w in weekdays"
              :key="w"
              class="h-10 flex items-center justify-center text-xs font-medium text-muted"
            >{{ w }}</span>
            <button
              v-for="d in days"
              :key="d.iso"
              type="button"
              class="day-cell"
              :class="{
                'is-outside': !d.inMonth,
                'is-selected': d.iso === draft,
                'is-today': d.iso === todayIso
              }"
              :aria-pressed="d.iso === draft"
              :aria-current="d.iso === todayIso ? 'date' : undefined"
              @click="draft = d.iso"
              @dblclick="draft = d.iso; apply()"
            >
              {{ d.day }}
            </button>
          </div>
        </div>

        <div class="flex gap-3 px-5 py-4 border-t border-default">
          <UButton
            color="neutral"
            variant="outline"
            size="md"
            block
            @click="open = false"
          >
            {{ t('common.cancel') }}
          </UButton>
          <UButton
            color="primary"
            variant="solid"
            size="md"
            block
            :disabled="!draft"
            @click="apply"
          >
            {{ t('common.apply', 'Apply') }}
          </UButton>
        </div>
      </div>
    </template>
  </UPopover>
</template>

<style scoped>
.date-trigger {
  display: inline-flex;
  width: 100%;
  align-items: center;
  gap: 0.5rem;
  padding: 0 0.75rem;
  border-radius: var(--radius-md);
  background: var(--color-surface);
  box-shadow: inset 0 0 0 1px var(--color-border), var(--shadow-xs);
  transition: box-shadow 0.15s;
}
.date-trigger:hover {
  box-shadow: inset 0 0 0 1px var(--color-border-strong), var(--shadow-xs);
}
.date-trigger:focus-visible,
.date-trigger[aria-expanded='true'] {
  outline: none;
  box-shadow: inset 0 0 0 1px var(--color-primary), 0 0 0 4px color-mix(in oklab, var(--color-primary) 24%, transparent);
}
.date-trigger.is-invalid {
  box-shadow: inset 0 0 0 1px var(--ui-error), 0 0 0 4px color-mix(in oklab, var(--ui-error) 18%, transparent);
}

.day-cell {
  position: relative;
  height: 2.5rem;
  width: 2.5rem;
  justify-self: center;
  border-radius: 9999px;
  font-size: 0.875rem;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
  transition: background-color 0.1s;
}
.day-cell:hover {
  background: var(--color-surface-muted);
}
.day-cell:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 1px;
}
.day-cell.is-outside {
  color: var(--color-text-disabled);
}
.day-cell.is-today::after {
  content: '';
  position: absolute;
  bottom: 0.3rem;
  left: 50%;
  width: 0.3125rem;
  height: 0.3125rem;
  margin-left: -0.15625rem;
  border-radius: 9999px;
  background: var(--color-primary);
}
.day-cell.is-selected {
  background: var(--color-primary);
  color: #fff;
  font-weight: 500;
}
.day-cell.is-selected::after {
  background: #fff;
}
</style>
