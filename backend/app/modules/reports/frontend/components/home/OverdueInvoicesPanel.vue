<script setup lang="ts">
defineProps<{ ctx?: unknown }>()

const { t } = useI18n()
const { overdue, overdueLoaded, loadOverdue } = useHomeReports()

const pending = computed(() => !overdueLoaded.value)

onMounted(() => {
  if (!overdueLoaded.value) loadOverdue()
})
onActivated(() => {
  loadOverdue()
})

const topFive = computed(() => overdue.value.slice(0, 5))

const balance = computed(() => overdue.value.reduce((sum, inv) => sum + Number(inv.balance_due ?? 0), 0))
const { format: formatMoney } = useCurrency()
</script>

<template>
  <SectionCard
    icon="i-lucide-alert-triangle"
    icon-role="danger"
    :title="t('dashboard.overdue.title')"
  >
    <template
      v-if="!pending && overdue.length"
      #subtitle
    >
      {{ formatMoney(balance) }}
    </template>
    <template
      v-if="!pending && overdue.length > 0"
      #actions
    >
      <UButton
        to="/invoices?overdue=1"
        variant="ghost"
        color="neutral"
        size="xs"
        trailing-icon="i-lucide-arrow-right"
      >
        {{ t('dashboard.overdue.viewAll') }}
      </UButton>
    </template>

    <div
      v-if="pending"
      class="space-y-2"
    >
      <USkeleton
        v-for="i in 3"
        :key="i"
        class="h-10 w-full"
      />
    </div>

    <EmptyState
      v-else-if="overdue.length === 0"
      icon="i-lucide-check-check"
      :title="t('dashboard.overdue.empty')"
    />

    <ul
      v-else
      class="divide-y divide-[var(--color-border-subtle)]"
    >
      <li
        v-for="inv in topFive"
        :key="inv.id"
      >
        <NuxtLink
          :to="`/invoices/${inv.id}`"
          class="block rounded-lg py-3 hover:bg-surface-muted"
        >
          <span class="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1 text-ui">
            <span class="min-w-0 break-words">{{ inv.patient_name }}</span>
            <span class="tnum font-semibold">{{ formatMoney(inv.balance_due) }}</span>
          </span>
          <span class="mt-1 flex flex-wrap justify-between gap-x-2 text-caption text-subtle">
            <span class="tnum">{{ inv.invoice_number }}</span>
            <span class="text-danger-accent">{{ t('dashboard.overdue.daysOverdue', { n: inv.days_overdue }) }}</span>
          </span>
        </NuxtLink>
      </li>
    </ul>
  </SectionCard>
</template>
