<script setup lang="ts">
import type { ApiResponse } from '~~/app/types'
import { receptionPath } from '../../composables/useAiReception'

const incomingBreakdown = ['booked', 'handoff', 'closed', 'active'] as const
const outgoingBreakdown = ['confirmed', 'declined', 'handoff', 'opted_out', 'no_response', 'failed', 'pending', 'stale'] as const
type Direction = 'inbound' | 'outbound'
type Counts = Record<string, number>
interface Daily { date: string, inbound: number, booked: number, outbound: number, confirmed: number }
interface Analytics {
  days: number
  timezone: string
  daily: Daily[]
  inbound: Record<typeof incomingBreakdown[number], number> & {
    total: number
    booking_rate: number
    turns: number
    avg_turns: number
    by_language: Counts
    reasons: Counts
  }
  outbound: Record<typeof outgoingBreakdown[number], number> & {
    total: number
    answered: number
    confirmation_rate: number
    avg_duration_seconds: number | null
    by_language: Counts
  }
}

const { t, te, locale } = useI18n()
const api = useApi()
const report = shallowRef<Analytics>()
const direction = ref<Direction>('inbound')
const period = ref(7)
const pending = ref(false)
const incoming = computed(() => direction.value === 'inbound')
const totals = computed(() => report.value?.[direction.value])
const conversion = computed(() => incoming.value ? 'booked' : 'confirmed')
const decimal = computed(() => new Intl.NumberFormat(locale.value, { maximumFractionDigits: 1 }))
const percent = computed(() => new Intl.NumberFormat(locale.value, { style: 'percent', maximumFractionDigits: 1 }))
const date = computed(() => new Intl.DateTimeFormat(locale.value, { day: 'numeric', month: 'short', timeZone: 'UTC' }))
const languages: Record<string, string> = { 'ru-RU': 'Русский', 'en-US': 'English', 'tg-TJ': 'Тоҷикӣ' }
const formatDay = (iso: string) => date.value.format(new Date(iso + 'T00:00:00Z'))
const sorted = (counts?: Counts) => Object.entries(counts || {}).sort((a, b) => b[1] - a[1])
const summary = computed(() => {
  if (!report.value) return []
  const { inbound: i, outbound: o } = report.value
  const metrics = incoming.value
    ? { total: i.total, booked: i.booked, booking_rate: percent.value.format(i.booking_rate / 100), avg_turns: i.avg_turns }
    : {
        total: o.total, confirmed: o.confirmed, confirmation_rate: percent.value.format(o.confirmation_rate / 100),
        avg_duration: o.avg_duration_seconds === null ? '—' : t('aiReception.analytics.seconds', { seconds: decimal.value.format(o.avg_duration_seconds) })
      }
  return Object.entries(metrics).map(([key, value]) => ({
    key, value: typeof value === 'number' ? decimal.value.format(value) : value
  }))
})
const outcomes = computed(() => {
  const data = report.value
  if (!data) return []
  return incoming.value
    ? incomingBreakdown.map(key => ({ key, value: data.inbound[key] }))
    : outgoingBreakdown.map(key => ({ key, value: data.outbound[key] }))
})
const maxDaily = computed(() => Math.max(1, ...(report.value?.daily ?? []).map(day => day[direction.value])))
const caption = (row: Daily) => [
  formatDay(row.date),
  t('aiReception.analytics.total') + ' ' + row[direction.value],
  t('aiReception.analytics.' + conversion.value) + ' ' + row[conversion.value]
].join(' · ')

let revision = 0
async function refresh() {
  const request = ++revision
  pending.value = true
  try {
    const result = await api.get<ApiResponse<Analytics>>(receptionPath + '/analytics', {
      query: { days: period.value }, errorToast: false, transportErrorToast: false
    })
    if (request === revision) report.value = result.data
  } catch {
    if (request === revision) report.value = undefined
  } finally {
    if (request === revision) pending.value = false
  }
}
watch(period, refresh, { immediate: true })
onBeforeUnmount(() => {
  revision++
})
</script>

<template>
  <section
    class="reception-panel metrics"
    data-testid="call-report"
    :aria-busy="pending"
  >
    <header class="reception-section">
      <div class="flex items-center justify-between gap-2">
        <h2 class="text-h2">
          {{ t('aiReception.analytics.title') }}
        </h2>
        <UButton
          variant="outline"
          icon="i-lucide-refresh-cw"
          :aria-label="t('aiReception.refresh')"
          :loading="pending"
          @click="refresh"
        />
      </div>
      <p class="reception-help">
        {{ t('aiReception.analytics.description') }}
      </p>
      <div class="filters">
        <div
          role="group"
          :aria-label="t('aiReception.analytics.direction')"
        >
          <button
            v-for="side in ['inbound', 'outbound'] as const"
            :key="side"
            type="button"
            :aria-pressed="direction === side"
            :data-testid="'report-' + side"
            @click="direction = side"
          >
            {{ t('aiReception.analytics.' + side) }}
          </button>
        </div>
        <div
          role="group"
          :aria-label="t('aiReception.analytics.period')"
        >
          <button
            v-for="days in [7, 30, 90]"
            :key="days"
            type="button"
            :aria-pressed="period === days"
            :data-testid="'report-' + days"
            @click="period = days"
          >
            {{ t('aiReception.analytics.days', { days }) }}
          </button>
        </div>
      </div>
    </header>
    <USkeleton
      v-if="pending"
      class="m-4 h-64"
    />
    <UAlert
      v-else-if="!report"
      color="warning"
      :title="t('errors.loadFailed')"
      :actions="[{ label: t('common.retry'), onClick: refresh }]"
    />
    <div
      v-else-if="!totals?.total"
      class="reception-section"
      role="status"
    >
      <h3 class="text-h3">
        {{ t('aiReception.analytics.empty') }}
      </h3>
      <p class="reception-help">
        {{ t('aiReception.analytics.timezone', { zone: report.timezone }) }}
      </p>
    </div>
    <template v-else>
      <div class="reception-section">
        <dl class="totals">
          <div
            v-for="metric in summary"
            :key="metric.key"
          >
            <dt>{{ t('aiReception.analytics.' + metric.key) }}</dt>
            <dd :data-testid="'report-metric-' + metric.key">
              {{ metric.value }}
            </dd>
          </div>
        </dl>
        <p class="reception-help">
          {{ t(incoming ? 'aiReception.analytics.rateHelp' : 'aiReception.analytics.durationHelp') }}
        </p>
      </div>
      <div class="reception-section">
        <h3 class="text-h3">
          {{ t('aiReception.analytics.trend') }}
        </h3>
        <p class="reception-help">
          {{ t('aiReception.analytics.timezone', { zone: report.timezone }) }}
        </p>
        <div class="legend">
          <span>{{ t('aiReception.analytics.total') }}</span>
          <span>{{ t('aiReception.analytics.' + conversion) }}</span>
        </div>
        <div
          v-if="report.daily.length"
          class="bars"
          aria-hidden="true"
        >
          <div
            v-for="row in report.daily"
            :key="row.date"
            class="bar"
            :title="caption(row)"
          >
            <span
              v-show="row[direction] > 0"
              :style="{ height: (100 * row[direction] / maxDaily) + '%' }"
            />
            <span :style="{ height: (100 * row[conversion] / maxDaily) + '%' }" />
          </div>
        </div>
        <div
          v-if="report.daily.length"
          class="flex justify-between text-caption text-muted"
        >
          <time :datetime="report.daily[0]!.date">{{ formatDay(report.daily[0]!.date) }}</time>
          <time :datetime="report.daily.at(-1)!.date">{{ formatDay(report.daily.at(-1)!.date) }}</time>
        </div>
        <details class="mt-2">
          <summary class="text-primary text-sm font-medium cursor-pointer py-3">
            {{ t('aiReception.analytics.table') }}
          </summary>
          <div class="max-h-64 overflow-auto">
            <table class="w-full text-sm">
              <thead>
                <tr>
                  <th>{{ t('aiReception.analytics.date') }}</th>
                  <th>{{ t('aiReception.analytics.total') }}</th>
                  <th>{{ t('aiReception.analytics.' + conversion) }}</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in report.daily"
                  :key="row.date"
                >
                  <td>{{ formatDay(row.date) }}</td>
                  <td>{{ row[direction] }}</td>
                  <td>{{ row[conversion] }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
      </div>
      <div class="reception-section breakdown">
        <div>
          <h3 class="text-h3">
            {{ t('aiReception.analytics.outcomes') }}
          </h3>
          <dl>
            <div
              v-for="{ key, value } in outcomes"
              :key="key"
            >
              <dt>{{ t('aiReception.analytics.' + key) }}</dt>
              <dd>{{ value }}</dd>
            </div>
          </dl>
        </div>
        <div>
          <h3 class="text-h3">
            {{ t('aiReception.analytics.languages') }}
          </h3>
          <dl>
            <div
              v-for="[code, count] in sorted(totals.by_language)"
              :key="code"
            >
              <dt>{{ languages[code] || code }}</dt>
              <dd>{{ count }}</dd>
            </div>
          </dl>
          <template v-if="incoming && report.inbound.handoff">
            <h3 class="text-h3 mt-5">
              {{ t('aiReception.analytics.reasons') }}
            </h3>
            <dl>
              <div
                v-for="[reason, count] in sorted(report.inbound.reasons)"
                :key="reason"
              >
                <dt>{{ te('aiReception.reason.' + reason) ? t('aiReception.reason.' + reason) : t('aiReception.review') }}</dt>
                <dd>{{ count }}</dd>
              </div>
            </dl>
          </template>
          <p
            v-if="!incoming"
            class="reception-note mt-4"
          >
            {{ t('aiReception.analytics.answered', { count: report.outbound.answered }) }}
          </p>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.metrics { font-variant-numeric: tabular-nums; }
.filters, .legend { display: flex; flex-wrap: wrap; gap: .75rem; margin-top: 1rem; justify-content: space-between; }
.filters > div { display: flex; gap: .2rem; border-radius: 10px; padding: .2rem; background: var(--color-surface-sunken); }
.filters button { min-height: 40px; padding: .45rem .75rem; border-radius: 8px; font-weight: 560; font-size: .85rem; color: var(--color-text-muted); }
.filters button[aria-pressed=true] { background: var(--color-surface); color: var(--color-primary); box-shadow: var(--shadow-xs); }
.totals, .breakdown { display: grid; gap: 1.2rem; grid-template-columns: repeat(2, minmax(0,1fr)); }
.totals { margin-bottom: .85rem; }
dt, .legend { font-size: .86rem; color: var(--color-text-muted); }
dd { font-weight: 625; }
.totals dd { font-size: clamp(1.4rem, 2.6vw, 2rem); letter-spacing: -.04em; }
.legend { justify-content: start; align-items: center; }
.legend span::before { content: ""; display: inline-block; width: .75rem; height: .75rem; border-radius: .2rem; margin-inline-end: .45rem; }
.legend span::before, .bar span { background: var(--color-primary-soft); border: 1px solid color-mix(in srgb, var(--color-primary) 30%, transparent); }
.legend span:last-child::before, .bar span:last-child { background: var(--color-primary); border: none; }
.bars { height: 9rem; margin: 1rem 0 .5rem; display: flex; gap: 2px; border-bottom: 1px solid var(--color-border-strong); }
.bar { flex: 1; position: relative; }
.bar span { position: absolute; bottom: 0; width: min(100%, 2rem); inset-inline-start: 50%; transform: translateX(-50%); border-radius: .25rem .25rem 0 0; overflow: hidden; }
th, td { padding: .5rem .25rem; text-align: end; border-bottom: 1px solid var(--color-border-subtle); }
th { position: sticky; top: 0; background: var(--color-surface); }
th:first-child, td:first-child { text-align: start; }
.breakdown dl > div { display: flex; justify-content: space-between; align-items: baseline; gap: .75rem; padding-block: .6rem; border-bottom: 1px solid var(--color-border-subtle); }
@media (min-width: 740px) { .totals { grid-template-columns: repeat(4, minmax(0,1fr)); } }
@media (max-width: 620px) {
  .filters > div { width: 100%; }
  .filters button { padding-inline: .15rem; flex: 1; }
  .breakdown { grid-template-columns: minmax(0,1fr); }
  th { overflow-wrap: anywhere; }
  table { table-layout: fixed; }
  .bars { gap: 0; }
}
</style>
