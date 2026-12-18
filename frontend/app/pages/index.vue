<script setup lang="ts">
definePageMeta({ layout: false })

const auth = useAuth()
const { resolve } = useModuleSlots()

const heroEntries = computed(() => resolve('dashboard.hero', {}))
const timelineEntries = computed(() => resolve('dashboard.timeline', {}))
const attentionEntries = computed(() => resolve('dashboard.attention', {}))
const activityEntries = computed(() => resolve('dashboard.activity', {}))
const widgetEntries = computed(() => resolve('dashboard.widgets', {}))

const hasAnyContent = computed(() =>
  heroEntries.value.length
  + timelineEntries.value.length
  + attentionEntries.value.length
  + activityEntries.value.length
  + widgetEntries.value.length > 0
)

const { t } = useI18n()
</script>

<template>
  <DentumLanding v-if="!auth.isAuthenticated.value" />
  <NuxtLayout
    v-else
    name="default"
  >
    <div class="space-y-5">
      <HomeGreeting />

      <!--
      Everything below the greeting comes from module slots, which are
      registered by ``*.client.ts`` plugins: the server resolves none and
      renders the welcome card, the client resolves all and renders the
      sections (#424). Rendering that pair on both sides is four
      hydration mismatches on every dashboard load, so the whole
      slot-driven region is client-only.
    -->
      <ClientOnly>
        <div class="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(300px,29%)]">
          <div
            v-if="timelineEntries.length || activityEntries.length"
            class="min-w-0 space-y-5"
            :class="{ 'xl:col-span-2': !attentionEntries.length && !heroEntries.length }"
          >
            <ModuleSlot
              name="dashboard.timeline"
              :ctx="{}"
            />
            <ModuleSlot
              name="dashboard.activity"
              :ctx="{}"
            />
          </div>
          <div
            v-if="attentionEntries.length || heroEntries.length"
            class="min-w-0 space-y-5"
            :class="{ 'xl:col-span-2': !timelineEntries.length && !activityEntries.length }"
          >
            <ModuleSlot
              name="dashboard.attention"
              :ctx="{}"
            />
            <ModuleSlot
              name="dashboard.hero"
              :ctx="{}"
            />
          </div>
        </div>

        <section v-if="widgetEntries.length > 0">
          <ModuleSlot
            name="dashboard.widgets"
            :ctx="{}"
          />
        </section>

        <UCard v-if="!hasAnyContent">
          <EmptyState
            icon="i-lucide-smile"
            :title="t('dashboard.welcome')"
            :description="t('dashboard.welcomeMessage')"
          />
        </UCard>
        <template #fallback>
          <USkeleton class="h-72 w-full rounded-xl" />
        </template>
      </ClientOnly>
    </div>
  </NuxtLayout>
</template>
