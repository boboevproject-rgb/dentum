<script setup lang="ts">
import type { Patient, PatientCreate, PaginatedResponse, ApiResponse } from '~~/app/types'
import { errorMessage } from '~~/app/utils/error'
import { PATIENT_STATUS_ROLE, type PatientStatus } from '~~/app/config/severity'
import { clinicToday, parseDateOnly } from '~~/app/utils/wallClock'
import { PERMISSIONS } from '~~/app/config/permissions'

/**
 * /patients — list page.
 *
 * Filter + enrichment design:
 *   - Native filters (status, city, do_not_contact, search, sort) hit
 *     ``GET /api/v1/patients`` directly.
 *   - Cross-module enrichment (debt, on-account credit) is rendered via
 *     the ``patients.list.row.financial`` slot. Payments registers the
 *     slot filler. The page fetches the payment summary in bulk after
 *     the patient page loads and passes it into each slot's ctx.
 *   - Cross-module filter "Con deuda" uses ``patients.list.filter``
 *     slot. The page translates the filter into a payments-side call
 *     (``/api/v1/payments/filters/patients-with-debt``) returning the
 *     patient_ids set, which is then intersected with /patients via
 *     ``?patient_ids=`` query params.
 *
 * Patients module never imports payments code — both calls go through
 * ``useApi()`` against the public HTTP surface.
 */

interface PatientDebtSummary {
  total_paid: string
  debt: string
  on_account_balance: string
}

const { t, locale } = useI18n()
const { currentClinic } = useClinic()
const api = useApi()
const toast = useToast()
const router = useRouter()
const route = useRoute()
const { can } = usePermissions()
const canCreate = computed(() => can(PERMISSIONS.patients.write))
const canBook = computed(() => can(PERMISSIONS.appointments.read) && can(PERMISSIONS.appointments.write))

// --- Filter shape (URL-synced) ------------------------------------------
interface PatientListFilters {
  q: string
  status: string[]
  city: string
  do_not_contact: boolean | null
  with_debt: boolean
}

const defaults: PatientListFilters = {
  q: '',
  status: ['active'],
  city: '',
  do_not_contact: null,
  with_debt: false
}

// Map of patient_id → payment summary; filled after each page load and
// passed into the slot via ctx.
const debtSummaries = ref<Record<string, PatientDebtSummary | null>>({})

let request = 0

async function fetcher(q: {
  filters: PatientListFilters
  page: number
  pageSize: number
  sort: string
}) {
  const id = ++request
  // Step 1: when "with_debt" is on, resolve the candidate ids through
  // the payments-side filter endpoint. Public HTTP — no code-level
  // dependency on the payments module.
  let patientIdsIntersect: string[] | undefined
  if (q.filters.with_debt && can(PERMISSIONS.payments.recordRead)) {
    const res = await api.get<ApiResponse<{ patient_ids: string[], truncated: boolean }>>(
      '/api/v1/payments/filters/patients-with-debt?min_debt=0.01'
    )
    patientIdsIntersect = res.data.patient_ids ?? []
    if (res.data.truncated) {
      toast.add({ title: t('lists.truncatedWarning'), color: 'warning' })
    }
    if (!patientIdsIntersect.length) {
      if (id === request) debtSummaries.value = {}
      return { data: [], total: 0 }
    }
  }

  // Step 2: query /patients with the optional intersect + native filters.
  const params = new URLSearchParams()
  params.set('page', String(q.page))
  params.set('page_size', String(q.pageSize))
  if (q.filters.q) params.set('search', q.filters.q)
  if (q.filters.city) params.set('city', q.filters.city)
  if (q.filters.do_not_contact !== null) {
    params.set('do_not_contact', q.filters.do_not_contact ? 'true' : 'false')
  }
  // The chips map straight onto the API's ``status`` filter, so picking
  // "Archived" alone returns archived patients alone (#473). An empty
  // selection means "no status restriction" and needs ``include_archived``,
  // because with no status list the API still hides archived rows.
  if (q.filters.status.length) {
    for (const value of q.filters.status) params.append('status', value)
  } else {
    params.set('include_archived', 'true')
  }
  if (patientIdsIntersect) {
    for (const id of patientIdsIntersect) params.append('patient_ids', id)
  }
  if (q.sort) params.set('sort', q.sort)

  const response = await api.get<PaginatedResponse<Patient>>(`/api/v1/patients?${params.toString()}`)

  // Step 3: bulk-fetch payment summaries for the page rows (when the
  // user has permission). The slot renders nothing for ids missing
  // from the map.
  if (can(PERMISSIONS.payments.recordRead) && response.data.length) {
    try {
      const summaryRes = await api.post<ApiResponse<{ summaries: Record<string, PatientDebtSummary> }>>(
        '/api/v1/payments/summary/by-patients',
        { patient_ids: response.data.map(x => x.id) }
      )
      if (id === request) debtSummaries.value = summaryRes.data.summaries
    } catch {
      if (id === request) debtSummaries.value = {}
    }
  } else if (id === request) {
    debtSummaries.value = {}
  }

  return { data: response.data, total: response.total }
}

const {
  filters,
  page,
  pageSize,
  sort,
  rows: patients,
  total,
  totalPages,
  isLoading,
  error,
  setFilter,
  resetFilters,
  refresh
} = useListQuery<PatientListFilters, Patient>({
  defaults,
  pageSize: 20,
  sortable: ['last_visit', 'last_name', 'first_name', 'created_at', 'updated_at'],
  defaultSort: 'last_visit:desc',
  searchKey: 'q',
  nullableBooleans: ['do_not_contact'],
  fetcher
})

const statusItems = computed(() => [
  { label: t('patients.status.active'), value: 'active' },
  { label: t('patients.status.archived'), value: 'archived' },
  { label: t('common.all'), value: '' }
])

const sortOptions = computed(() => [
  { field: 'last_visit', label: t('patients.sort.lastVisit'), defaultDir: 'desc' as const },
  { field: 'last_name', label: t('patients.sort.lastName'), defaultDir: 'asc' as const },
  { field: 'first_name', label: t('patients.sort.firstName'), defaultDir: 'asc' as const },
  { field: 'created_at', label: t('patients.sort.createdAt'), defaultDir: 'desc' as const },
  { field: 'updated_at', label: t('patients.sort.updatedAt'), defaultDir: 'desc' as const }
])

const activeFilterCount = computed(() => {
  let n = 0
  // Any selection other than the default changes the result set —
  // including the empty one, which now widens it to archived patients
  // too, so it has to count as a filter rather than read as "none".
  if (filters.value.status.join(',') !== 'active') n++
  if (filters.value.city) n++
  if (filters.value.do_not_contact !== null) n++
  if (filters.value.with_debt) n++
  return n
})

function debtFilterCtx() {
  return {
    value: filters.value.with_debt,
    onChange: (v: boolean | null) => setFilter('with_debt', Boolean(v))
  }
}

// --- Create modal (preserved) -------------------------------------------
const isCreateModalOpen = ref(false)
const isSubmitting = ref(false)
const newPatient = reactive<PatientCreate>({
  first_name: '',
  last_name: '',
  phone: '',
  email: '',
  national_id: '',
  date_of_birth: '',
  notes: ''
})

watch(() => route.query.new, (flag) => {
  if (flag === '1' && canCreate.value && import.meta.client) {
    isCreateModalOpen.value = true
    router.replace({ query: { ...route.query, new: undefined } })
  }
}, { immediate: true })

watch(isCreateModalOpen, (open) => {
  if (!open) resetForm()
})

function resetForm() {
  Object.assign(newPatient, {
    first_name: '',
    last_name: '',
    phone: '',
    email: '',
    national_id: '',
    date_of_birth: '',
    notes: ''
  })
}

async function createPatient() {
  if (!canCreate.value || isSubmitting.value || !newPatient.first_name.trim() || !newPatient.last_name.trim()) return
  isSubmitting.value = true
  try {
    const response = await api.post<ApiResponse<Patient>>('/api/v1/patients', {
      first_name: newPatient.first_name.trim(),
      last_name: newPatient.last_name.trim(),
      phone: newPatient.phone?.trim() || null,
      email: newPatient.email?.trim() || null,
      national_id: newPatient.national_id?.trim() || null,
      date_of_birth: newPatient.date_of_birth || null,
      notes: newPatient.notes?.trim() || null
    }, { errorToast: false })
    toast.add({
      title: t('common.success'),
      description: t('patients.created'),
      color: 'success'
    })
    isCreateModalOpen.value = false
    await router.push(`/patients/${response.data.id}`)
  } catch (e: unknown) {
    toast.add({
      title: t('common.error'),
      description: errorMessage(e, t('common.serverError')),
      color: 'error'
    })
  } finally {
    isSubmitting.value = false
  }
}

function recordLink(id: string) {
  return { path: `/patients/${id}`, query: { returnTo: route.fullPath } }
}
</script>

<template>
  <div>
    <DataListLayout
      :title="t('patients.title')"
      :loading="isLoading"
      :empty="!patients.length"
      :error="error"
      :page="page"
      :page-size="pageSize"
      :total="total"
      :total-pages="totalPages"
      @update:page="(v) => (page = v)"
    >
      <template #actions>
        <UButton
          v-if="canCreate"
          color="primary"
          size="lg"
          icon="i-lucide-user-plus"
          @click="isCreateModalOpen = true"
        >
          {{ t('patients.create') }}
        </UButton>
      </template>

      <template #toolbar>
        <div class="flex flex-wrap items-center gap-2 rounded-xl border border-default bg-surface p-3 sm:gap-3">
          <div class="min-w-0 basis-full sm:flex-1 sm:min-w-64">
            <UInput
              :model-value="filters.q"
              size="lg"
              :aria-label="t('patients.search')"
              :placeholder="t('patients.searchPlaceholder')"
              icon="i-lucide-search"
              class="w-full"
              @update:model-value="v => setFilter('q', String(v))"
            >
              <template
                v-if="filters.q"
                #trailing
              >
                <UButton
                  icon="i-lucide-x"
                  color="neutral"
                  variant="ghost"
                  :aria-label="t('common.clear')"
                  @click="setFilter('q', '')"
                />
              </template>
            </UInput>
          </div>
          <div
            role="group"
            :aria-label="t('patients.filters.status')"
            class="flex flex-wrap gap-1 rounded-lg bg-surface-muted p-1"
          >
            <button
              v-for="option in statusItems"
              :key="option.value"
              type="button"
              class="min-h-9 rounded-md px-2.5 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-primary"
              :class="(filters.status.length === 1 ? filters.status[0] : '') === option.value
                ? 'bg-surface text-primary-accent shadow-sm' : 'text-muted hover:text-default'"
              :aria-pressed="(filters.status.length === 1 ? filters.status[0] : '') === option.value"
              @click="setFilter('status', option.value ? [option.value] : [])"
            >
              {{ option.label }}
            </button>
          </div>
          <UPopover :content="{ align: 'end' }">
            <UButton
              icon="i-lucide-sliders-horizontal"
              color="neutral"
              variant="outline"
              size="lg"
            >
              {{ t('lists.filter.title') }}
              <UBadge
                v-if="activeFilterCount"
                size="sm"
                variant="soft"
              >
                {{ activeFilterCount }}
              </UBadge>
            </UButton>
            <template #content>
              <div class="flex w-72 max-w-[90vw] flex-col items-start gap-3 p-4">
                <UFormField
                  :label="t('patients.filters.city')"
                  class="w-full"
                >
                  <UInput
                    :model-value="filters.city"
                    class="w-full"
                    @update:model-value="v => setFilter('city', String(v))"
                  />
                </UFormField>
                <FilterToggle
                  :model-value="filters.do_not_contact"
                  :label="t('patients.filters.doNotContactOnly')"
                  :label-false="t('patients.filters.doNotContactOnlyContactable')"
                  icon="i-lucide-bell-off"
                  tristate
                  @update:model-value="v => setFilter('do_not_contact', v)"
                />
                <ModuleSlot
                  name="patients.list.filter"
                  :ctx="debtFilterCtx()"
                />
                <UButton
                  v-if="activeFilterCount"
                  variant="link"
                  icon="i-lucide-rotate-ccw"
                  @click="resetFilters"
                >
                  {{ t('lists.filter.clear') }}
                </UButton>
              </div>
            </template>
          </UPopover>
          <SortMenu
            v-model="sort"
            :options="sortOptions"
          />
        </div>
      </template>
      <template #empty>
        <UButton
          v-if="error"
          icon="i-lucide-refresh-cw"
          variant="soft"
          @click="refresh()"
        >
          {{ t('common.retry') }}
        </UButton>
        <EmptyState
          v-else
          icon="i-lucide-users"
          :title="activeFilterCount || filters.q ? t('patients.noResults') : t('patients.empty')"
        >
          <template #actions>
            <UButton
              v-if="activeFilterCount || filters.q"
              variant="soft"
              icon="i-lucide-rotate-ccw"
              @click="resetFilters"
            >
              {{ t('lists.filter.clear') }}
            </UButton>
            <UButton
              v-else-if="canCreate"
              icon="i-lucide-user-plus"
              @click="isCreateModalOpen = true"
            >
              {{ t('patients.emptyAction') }}
            </UButton>
          </template>
        </EmptyState>
      </template>

      <template #rows>
        <div class="patient-columns hidden items-center gap-3 px-2 pb-3 text-caption font-medium text-muted lg:grid">
          <span>{{ t('patients.title') }} · {{ total }}</span>
          <span>{{ t('patients.dateOfBirth') }}</span>
          <span>{{ t('patients.columns.contact') }}</span>
          <span>{{ t('patients.filters.status') }}</span>
        </div>
        <div
          v-for="patient in patients"
          :key="patient.id"
          class="patient-columns relative grid items-center gap-x-3 gap-y-1 rounded-lg px-2 py-3 transition-colors hover:bg-surface-muted focus-within:bg-surface-muted"
        >
          <NuxtLink
            :to="recordLink(patient.id)"
            class="flex min-w-0 items-center gap-2 font-semibold text-default after:absolute after:inset-0 after:rounded-lg focus-visible:after:outline-2 focus-visible:after:outline-primary"
          >
            <UAvatar
              :text="(patient.first_name[0] || '') + (patient.last_name[0] || '')"
              size="lg"
              class="hidden shrink-0 bg-primary/10 text-primary sm:inline-flex"
            />
            <span class="min-w-0 text-sm [overflow-wrap:anywhere]">{{ patient.last_name }} {{ patient.first_name }}</span>
            <UIcon
              v-if="patient.do_not_contact"
              name="i-lucide-bell-off"
              class="size-4 shrink-0 text-warning-accent"
              :title="t('patients.doNotContact.label')"
            />
          </NuxtLink>
          <span class="text-caption text-muted tabular-nums">
            {{ patient.date_of_birth ? parseDateOnly(patient.date_of_birth).toLocaleDateString(locale) : '—' }}
          </span>
          <div class="min-w-0 text-sm">
            <div
              v-if="patient.phone"
              class="truncate text-default tabular-nums"
              dir="ltr"
            >
              {{ patient.phone }}
            </div>
            <div
              v-if="patient.email"
              class="truncate text-caption text-muted"
              dir="ltr"
            >
              {{ patient.email }}
            </div>
            <span
              v-if="!patient.email && !patient.phone"
              class="text-muted"
            >—</span>
          </div>
          <div class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            <StatusBadge
              :role="PATIENT_STATUS_ROLE[patient.status as PatientStatus] || 'neutral'"
              :label="t(`patients.status.${patient.status}`)"
              dot
            />
            <ModuleSlot
              name="patients.list.row.financial"
              :ctx="{ patient_id: patient.id, summary: debtSummaries[patient.id] ?? null }"
            />
          </div>
          <UButton
            v-if="canBook && patient.status === 'active'"
            icon="i-lucide-calendar-plus"
            variant="soft"
            class="relative col-start-2 row-start-1 row-span-4 size-11 justify-center lg:col-start-auto lg:row-auto"
            :to="{ path: '/appointments', query: { patient_id: patient.id, new: '1' } }"
            :title="t('patientDetail.scheduleAppointment')"
            :aria-label="t('patientDetail.scheduleAppointment') + ' · ' + patient.first_name + ' ' + patient.last_name"
          />
          <UIcon
            v-else
            name="i-lucide-chevron-right"
            class="col-start-2 row-start-1 row-span-4 justify-self-center text-subtle lg:col-start-auto lg:row-auto"
          />
        </div>
      </template>
    </DataListLayout>

    <UModal
      v-model:open="isCreateModalOpen"
      :title="t('patients.create')"
      :dismissible="!isSubmitting"
      :ui="{ content: 'sm:max-w-xl' }"
    >
      <template #content>
        <UCard>
          <template #header>
            <div class="flex items-center justify-between">
              <h2 class="text-h1 text-default">
                {{ t('patients.create') }}
              </h2>
              <UButton
                variant="ghost"
                color="neutral"
                icon="i-lucide-x"
                :aria-label="t('common.close', 'Cerrar')"
                :disabled="isSubmitting"
                @click="isCreateModalOpen = false"
              />
            </div>
          </template>

          <form
            id="patient-create"
            autocomplete="off"
            class="space-y-4"
            @submit.prevent="createPatient"
          >
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <UFormField
                :label="t('patients.firstName')"
                required
              >
                <UInput
                  v-model="newPatient.first_name"
                  class="w-full"
                  maxlength="100"
                  :placeholder="t('patients.firstName')"
                  required
                />
              </UFormField>
              <UFormField
                :label="t('patients.lastName')"
                required
              >
                <UInput
                  v-model="newPatient.last_name"
                  class="w-full"
                  maxlength="100"
                  :placeholder="t('patients.lastName')"
                  required
                />
              </UFormField>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <UFormField :label="t('patients.phone')">
                <UInput
                  v-model="newPatient.phone"
                  class="w-full"
                  maxlength="20"
                  :placeholder="t('patients.phone')"
                  type="tel"
                />
              </UFormField>
              <UFormField :label="t('patients.email')">
                <UInput
                  v-model="newPatient.email"
                  class="w-full"
                  maxlength="254"
                  :placeholder="t('patients.email')"
                  type="email"
                />
              </UFormField>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <UFormField :label="t('patients.nationalId')">
                <UInput
                  v-model="newPatient.national_id"
                  class="w-full"
                  maxlength="50"
                />
              </UFormField>
              <UFormField :label="t('patients.dateOfBirth')">
                <UInput
                  v-model="newPatient.date_of_birth"
                  class="w-full"
                  type="date"
                  :max="clinicToday(currentClinic?.timezone)"
                />
              </UFormField>
            </div>

            <UFormField :label="t('patients.notes')">
              <UTextarea
                v-model="newPatient.notes"
                class="w-full"
                :placeholder="t('patients.notes')"
                :rows="3"
              />
            </UFormField>
          </form>

          <template #footer>
            <div class="flex justify-end gap-3">
              <UButton
                variant="outline"
                color="neutral"
                :disabled="isSubmitting"
                @click="isCreateModalOpen = false"
              >
                {{ t('common.cancel') }}
              </UButton>
              <UButton
                color="primary"
                variant="solid"
                :loading="isSubmitting"
                :disabled="!newPatient.first_name.trim() || !newPatient.last_name.trim()"
                type="submit"
                form="patient-create"
              >
                {{ t('common.save') }}
              </UButton>
            </div>
          </template>
        </UCard>
      </template>
    </UModal>
  </div>
</template>

<style scoped>
.patient-columns {
  grid-template-columns: minmax(0, 1fr) 2.75rem;
}

@media (min-width: 64rem) {
  .patient-columns {
    grid-template-columns: minmax(0, 1.4fr) minmax(6rem, 0.7fr) minmax(0, 1fr) minmax(6rem, 0.8fr) 2.75rem;
  }
}
</style>
