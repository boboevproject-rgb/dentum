<script setup lang="ts">
import { groupNavigationItems } from '~/utils/navigation'
import { PERMISSIONS } from '~/config/permissions'

const { t, locale } = useI18n()
const { can } = usePermissions()
const auth = useAuth()
const clinic = useClinic()
const { navigationItems, ensureLoaded, error: moduleError, loading: moduleLoading } = useModules()
const api = useApi()
const { init: initDensity } = useDensity()
const { isTablet } = useBreakpoint()
const route = useRoute()

// Pull the backend-driven nav on mount + on every route change, so
// sidebar reflects module installs/upgrades without a full reload.
// ensureLoaded enforces a 60s freshness window internally.
// Await on server so modules:active lands in the SSR payload — otherwise
// the client hydrates with active=null, then flips branches once the
// fetch resolves, briefly filtering the sidebar down to just Inicio.
if (import.meta.server) {
  await ensureLoaded()
} else {
  ensureLoaded()
}

watch(
  () => auth.isAuthenticated.value,
  (authed) => {
    if (authed) ensureLoaded(true)
  }
)

watch(
  () => route.path,
  () => {
    ensureLoaded()
    // Close mobile drawer on any navigation
    mobileNavOpen.value = false
    revealActiveSection()
  }
)

// Sidebar state (desktop/tablet)
const isSidebarCollapsed = useState('sidebar:collapsed', () => false)

// Mobile drawer state (ephemeral — does not persist)
const mobileNavOpen = ref(false)

// Persist sidebar + init density on client
onMounted(() => {
  let savedState = null
  try {
    savedState = localStorage.getItem('sidebar:collapsed')
  } catch {
    // Storage is optional on shared workstations.
  }
  if (savedState !== null) {
    isSidebarCollapsed.value = savedState === 'true'
  } else if (isTablet.value) {
    // Tablet default: collapsed sidebar for more canvas space
    isSidebarCollapsed.value = true
  }
  initDensity()
  refreshDraftCounts()
})

function toggleSidebar() {
  isSidebarCollapsed.value = !isSidebarCollapsed.value
  if (import.meta.client) {
    try {
      localStorage.setItem('sidebar:collapsed', String(isSidebarCollapsed.value))
    } catch {
      // Storage is optional on shared workstations.
    }
  }
}

const userName = computed(() => [auth.user.value?.first_name, auth.user.value?.last_name].filter(Boolean).join(' '))
const roleLabel = computed(() => auth.role.value ? t(`settings.roles.${auth.role.value}`, auth.role.value) : '')
const searchingEnabled = computed(() => can(PERMISSIONS.patients.read) && navigationItems.value.some(item => item.to === '/patients'))
const loggingOut = ref(false)
async function handleLogout() {
  if (loggingOut.value) return
  loggingOut.value = true
  try {
    await auth.logout()
  } finally {
    loggingOut.value = false
  }
}

const mainNavItems = computed(() => navigationItems.value)
const draftCounts = reactive({ budgets: 0, plans: 0 })

async function refreshDraftCounts() {
  const hasBudgets = mainNavItems.value.some(item => item.to === '/budgets')
  const hasPlans = mainNavItems.value.some(item => item.to === '/treatment-plans')
  const requests: Promise<void>[] = []
  if (hasBudgets) {
    requests.push(api.get<{ data: unknown[], total: number }>('/api/v1/budget/budgets?page=1&page_size=1&status=draft', { errorToast: false })
      .then((response) => { draftCounts.budgets = response.total })
      .catch(() => { draftCounts.budgets = 0 }))
  }
  if (hasPlans) {
    requests.push(api.get<{ data: unknown[], total: number }>('/api/v1/treatment_plan/treatment-plans?page=1&page_size=1&status=draft', { errorToast: false })
      .then((response) => { draftCounts.plans = response.total })
      .catch(() => { draftCounts.plans = 0 }))
  }
  await Promise.all(requests)
}

watch(mainNavItems, () => {
  if (import.meta.client) refreshDraftCounts()
})
watch(() => route.path, () => {
  if (import.meta.client) refreshDraftCounts()
})

// Collapsible sidebar sections (issue #232): headers are expandable,
// never links. Collapsed map persists in localStorage like the sidebar
// itself (`sidebar:collapsed`); every section starts expanded. When the
// sidebar itself is collapsed, labels are hidden anyway so items render
// flat as before. Loaded in onMounted: the useState initializer runs on
// the server during SSR and hydrates without re-running, so reading
// localStorage there would forget the state on every reload.
const collapsedSections = useState<Record<string, boolean>>('sidebar:nav:collapsed', () => ({}))
onMounted(() => {
  try {
    const saved = JSON.parse(localStorage.getItem('sidebar:nav:collapsed') || '{}')
    if (saved && typeof saved === 'object') collapsedSections.value = saved
  } catch {
    collapsedSections.value = {}
  }
  revealActiveSection()
})
const mainNavGroups = computed(() => groupNavigationItems(mainNavItems.value))
// Flat entries (no section) for the drawer and the expanded sidebar;
// the collapsed icon-only sidebar renders everything flat.
const mainNavFlat = computed(() => mainNavGroups.value.flat)
const sidebarItems = computed(
  () => isSidebarCollapsed.value ? mainNavItems.value : mainNavFlat.value
)
function toggleSection(key: string) {
  collapsedSections.value = { ...collapsedSections.value, [key]: !collapsedSections.value[key] }
  if (import.meta.client) {
    try {
      localStorage.setItem('sidebar:nav:collapsed', JSON.stringify(collapsedSections.value))
    } catch {
      // Storage is optional on shared workstations.
    }
  }
}
function revealActiveSection() {
  const current = mainNavGroups.value.groups.find(group => group.items.some(item => isActive(item.to)))
  if (current) collapsedSections.value[current.key] = false
}
function sectionLabel(key: string): string {
  return t(`nav.sections.${key}`, key)
}

// Check if nav item is active
function isActive(to: string): boolean {
  if (to === '/') {
    return route.path === '/'
  }
  if (route.path === to) {
    return true
  }
  if (route.path.startsWith(to + '/')) {
    const moreSpecificNavItem = navigationItems.value.find(item =>
      item.to !== to
      && item.to.length > to.length
      && route.path.startsWith(item.to)
    )
    return !moreSpecificNavItem
  }
  return false
}
</script>

<template>
  <div class="min-h-[100dvh] flex bg-canvas">
    <!-- Desktop/tablet sidebar (hidden on mobile) -->
    <aside
      class="hidden md:flex fixed inset-y-0 start-0 z-50 flex-col border-e border-default bg-surface transition-[width] duration-150 ease-out"
      :class="isSidebarCollapsed ? 'w-[72px]' : 'w-60'"
    >
      <!-- Logo -->
      <div class="flex h-16 items-center px-5">
        <NuxtLink
          to="/"
          class="flex items-center gap-2 overflow-hidden"
          aria-label="Dentum"
        >
          <img
            src="/logo-icon.svg"
            alt=""
            width="32"
            height="32"
            class="shrink-0"
          >
          <span
            v-if="!isSidebarCollapsed"
            class="truncate text-[22px] font-bold tracking-[-0.045em] text-default"
          >
            Dentum
          </span>
        </NuxtLink>
      </div>

      <!-- Navigation -->
      <nav
        :aria-label="t('nav.menu')"
        class="workspace-nav flex-1 space-y-1 overflow-y-auto px-3 py-3"
      >
        <NavRow
          v-for="item in sidebarItems"
          :key="item.to"
          :to="item.to"
          :label="item.label"
          :icon="item.icon"
          :active="isActive(item.to)"
          :hide-label="isSidebarCollapsed"
          :count="item.to === '/budgets' ? draftCounts.budgets : item.to === '/treatment-plans' ? draftCounts.plans : undefined"
        />
        <div
          v-for="group in mainNavGroups.groups"
          v-show="!isSidebarCollapsed"
          :key="group.key"
          class="contents"
        >
          <button
            type="button"
            :aria-expanded="!collapsedSections[group.key]"
            :aria-controls="`nav-section-${group.key}`"
            class="flex w-full items-center justify-between gap-2 px-3 pb-2 pt-4 text-caption text-subtle hover:text-default"
            @click="toggleSection(group.key)"
          >
            <span
              :id="`nav-section-${group.key}-label`"
              class="truncate"
            >{{ sectionLabel(group.key) }}</span>
            <UIcon
              name="i-lucide-chevron-down"
              class="w-4 h-4 shrink-0 transition-transform"
              :class="{ 'rotate-180': !collapsedSections[group.key] }"
            />
          </button>
          <div
            v-show="!collapsedSections[group.key]"
            :id="`nav-section-${group.key}`"
            role="region"
            :aria-labelledby="`nav-section-${group.key}-label`"
            class="space-y-1"
          >
            <NavRow
              v-for="item in group.items"
              :key="item.to"
              :to="item.to"
              :label="item.label"
              :icon="item.icon"
              :active="isActive(item.to)"
              :count="item.to === '/budgets' ? draftCounts.budgets : item.to === '/treatment-plans' ? draftCounts.plans : undefined"
            />
          </div>
        </div>
      </nav>

      <!-- User section -->
      <div
        class="border-t border-default py-4"
        :class="isSidebarCollapsed ? 'px-2' : 'px-3'"
      >
        <div
          v-if="auth.user.value"
          class="flex items-center gap-3"
          :class="isSidebarCollapsed ? 'flex-col' : ''"
        >
          <UAvatar
            :alt="userName"
            size="md"
            class="shrink-0"
          />
          <div
            v-if="!isSidebarCollapsed"
            class="flex-1 min-w-0"
          >
            <p class="text-ui text-default truncate">
              {{ auth.user.value.first_name }} {{ auth.user.value.last_name }}
            </p>
            <p class="text-caption text-subtle truncate">
              {{ roleLabel || auth.user.value.email }}
            </p>
          </div>
        </div>
      </div>
    </aside>

    <!-- Mobile drawer nav -->
    <USlideover
      v-model:open="mobileNavOpen"
      :side="locale === 'ar' ? 'right' : 'left'"
      :title="t('nav.menu', 'Menú')"
      :ui="{ content: 'w-72 max-w-[80vw] bg-surface-muted' }"
    >
      <template #content>
        <div class="flex h-full flex-col bg-surface">
          <!-- Logo -->
          <div class="flex items-center justify-between h-14 px-4">
            <NuxtLink
              to="/"
              class="flex items-center gap-2 overflow-hidden"
              aria-label="Dentum"
              @click="mobileNavOpen = false"
            >
              <img
                src="/logo-icon.svg"
                alt=""
                width="32"
                height="32"
                class="shrink-0"
              >
              <span class="truncate text-[22px] font-bold tracking-[-0.045em] text-default">Dentum</span>
            </NuxtLink>
            <UButton
              variant="ghost"
              color="neutral"
              size="sm"
              icon="i-lucide-x"
              :aria-label="t('nav.close', 'Cerrar')"
              @click="mobileNavOpen = false"
            />
          </div>

          <!-- Navigation -->
          <nav
            :aria-label="t('nav.menu')"
            class="workspace-nav flex-1 space-y-1 overflow-y-auto px-3 py-3"
          >
            <NavRow
              v-for="item in mainNavFlat"
              :key="item.to"
              :to="item.to"
              :label="item.label"
              :icon="item.icon"
              :active="isActive(item.to)"
              :count="item.to === '/budgets' ? draftCounts.budgets : item.to === '/treatment-plans' ? draftCounts.plans : undefined"
            />
            <div
              v-for="group in mainNavGroups.groups"
              :key="group.key"
              class="contents"
            >
              <button
                type="button"
                :aria-expanded="!collapsedSections[group.key]"
                :aria-controls="`nav-section-m-${group.key}`"
                class="flex w-full items-center justify-between gap-2 px-3 pb-2 pt-4 text-caption text-subtle"
                @click="toggleSection(group.key)"
              >
                <span
                  :id="`nav-section-m-${group.key}-label`"
                  class="truncate"
                >{{ sectionLabel(group.key) }}</span>
                <UIcon
                  name="i-lucide-chevron-down"
                  class="w-4 h-4 shrink-0 transition-transform"
                  :class="{ 'rotate-180': !collapsedSections[group.key] }"
                />
              </button>
              <div
                v-show="!collapsedSections[group.key]"
                :id="`nav-section-m-${group.key}`"
                role="region"
                :aria-labelledby="`nav-section-m-${group.key}-label`"
                class="space-y-1"
              >
                <NavRow
                  v-for="item in group.items"
                  :key="item.to"
                  :to="item.to"
                  :label="item.label"
                  :icon="item.icon"
                  :active="isActive(item.to)"
                  :count="item.to === '/budgets' ? draftCounts.budgets : item.to === '/treatment-plans' ? draftCounts.plans : undefined"
                />
              </div>
            </div>
          </nav>

          <!-- User section -->
          <div class="px-3 py-3 border-t border-subtle">
            <div
              v-if="auth.user.value"
              class="flex items-center gap-3"
            >
              <UAvatar
                :alt="auth.user.value.first_name"
                size="sm"
                class="shrink-0"
              />
              <div class="flex-1 min-w-0">
                <p class="text-ui text-default truncate">
                  {{ auth.user.value.first_name }} {{ auth.user.value.last_name }}
                </p>
                <p class="text-caption text-subtle truncate">
                  {{ roleLabel || auth.user.value.email }}
                </p>
              </div>
            </div>
          </div>
        </div>
      </template>
    </USlideover>

    <!-- Main column -->
    <div
      class="flex-1 flex flex-col min-w-0 transition-[margin] duration-150 ease-out"
      :class="isSidebarCollapsed ? 'md:ms-[72px]' : 'md:ms-60'"
    >
      <DemoBanner />

      <!-- Header -->
      <header class="workspace-header sticky top-0 z-40 flex min-h-16 items-center gap-1 border-b border-default bg-surface px-2 sm:gap-3 sm:px-4 lg:px-6">
        <!-- Mobile hamburger -->
        <UButton
          class="md:hidden"
          variant="ghost"
          color="neutral"
          size="sm"
          icon="i-lucide-menu"
          :aria-label="t('nav.openMenu', 'Abrir menú')"
          @click="mobileNavOpen = true"
        />

        <!-- Desktop sidebar toggle -->
        <UButton
          class="hidden md:inline-flex"
          variant="ghost"
          color="neutral"
          size="sm"
          :icon="isSidebarCollapsed ? 'i-lucide-panel-left-open' : 'i-lucide-panel-left-close'"
          :aria-label="t('nav.toggleSidebar', 'Alternar barra lateral')"
          @click="toggleSidebar"
        />

        <div class="flex min-w-0 flex-1 items-center gap-2 xl:max-w-[28vw]">
          <UIcon
            name="i-lucide-building-2"
            class="hidden size-[18px] shrink-0 text-primary-accent lg:block"
          />
          <span class="truncate text-ui text-default">{{ clinic.clinicName.value || t('nav.defaultClinicName') }}</span>
        </div>
        <WorkspaceSearch v-if="searchingEnabled" />

        <div class="ms-auto flex shrink-0 items-center gap-0.5">
          <div class="hidden items-center gap-1 lg:flex">
            <HelpButton />
            <DensityToggle />
            <ThemePicker />
          </div>
          <UColorModeButton />
          <UPopover :content="{ align: 'end' }">
            <button
              class="flex min-h-11 items-center gap-2 rounded-lg px-1 hover:bg-surface-muted"
              type="button"
              :aria-label="t('workspace.profile')"
            >
              <UAvatar
                :alt="userName"
                size="md"
              />
              <UIcon
                name="i-lucide-chevron-down"
                class="hidden size-4 text-subtle sm:block"
              />
            </button>
            <template #content>
              <div class="w-64 max-w-[90vw] space-y-2 p-3">
                <div class="px-2 py-1">
                  <p class="break-words font-semibold">
                    {{ userName }}
                  </p>
                  <p class="break-words text-xs text-muted">
                    {{ auth.user.value?.email }}
                  </p>
                  <p class="mt-1 text-sm text-primary-accent">
                    {{ roleLabel }}
                  </p>
                </div>
                <div class="flex items-center justify-around border-y border-default py-1 lg:hidden">
                  <HelpButton />
                  <ThemePicker />
                </div>
                <UButton
                  block
                  icon="i-lucide-settings"
                  variant="ghost"
                  to="/settings"
                >
                  {{ t('nav.settings') }}
                </UButton>
                <UButton
                  block
                  icon="i-lucide-log-out"
                  variant="soft"
                  :loading="loggingOut"
                  @click="handleLogout"
                >
                  {{ t('auth.logout') }}
                </UButton>
              </div>
            </template>
          </UPopover>
        </div>
      </header>

      <!-- Page content -->
      <main class="workspace-main mx-auto min-w-0 w-full max-w-[1800px] flex-1 p-3 sm:p-5 lg:p-6 xl:p-8">
        <!--
          Global banner slot for compliance modules (Verifactu rejected
          alerts, certificate expiry warnings, etc.). Modules register
          their banners via `useModuleSlots`; the layout knows nothing
          about them.
        -->
        <UAlert
          v-if="moduleError"
          class="mb-4"
          color="warning"
          variant="subtle"
          :title="t('workspace.modulesError')"
          :actions="[{ label: t('common.retry'), loading: moduleLoading, onClick: () => ensureLoaded(true) }]"
        />
        <OnboardingGuideBar />
        <!--
          ClientOnly is load-bearing: slot registrations happen in
          `plugins/slots.client.ts` files, so during SSR this slot is
          empty while the client renders one wrapper per registered
          banner — a layout-level hydration mismatch that blows away
          the page content in <main> (surfaced by india_gst, #210).
          Banners self-reveal after an onMounted fetch anyway, so
          client-only rendering loses nothing.
        -->
        <ClientOnly>
          <ModuleSlot
            name="app.banners"
            :ctx="{}"
          />
        </ClientOnly>
        <slot />
      </main>

      <!--
        Global overlay slot for agent surfaces (the copilot drawer, and
        future voice). Registered components teleport to <body>; nothing
        renders inline here. The layout knows nothing about them.
        ClientOnly for the same reason as app.banners above: overlay
        registrations happen in `plugins/*.client.ts`, so the slot is
        empty during SSR while the client renders the registered
        components — a per-page hydration mismatch otherwise (#258).
      -->
      <ClientOnly>
        <ModuleSlot
          name="app.overlays"
          :ctx="{}"
        />
      </ClientOnly>
    </div>
  </div>
</template>
