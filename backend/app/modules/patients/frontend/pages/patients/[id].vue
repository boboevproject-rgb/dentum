<script setup lang="ts">
import type { PatientExtended, ApiResponse, MedicalHistory } from '~~/app/types'
import { errorMessage } from '~~/app/utils/error'
import { PERMISSIONS } from '~~/app/config/permissions'
import { clinicNow, parseDateOnly } from '~~/app/utils/wallClock'

import { patientReturnPath, patientWorkspace } from '../../utils/patientWorkspace'

definePageMeta({ key: route => route.path })

const { t } = useI18n()
const { currentClinic } = useClinic()
const route = useRoute()
const router = useRouter()
const api = useApi()
const toast = useToast()
const { can } = usePermissions()
const { resolve } = useModuleSlots()

const patientId = route.params.id as string
const patientIdRef = computed(() =>
  route.query.tab === 'info' || route.query.edit === 'medical' ? patientId : undefined
)

const returnTo = computed(() => patientReturnPath(route.query.returnTo))
const access = computed(() => patientWorkspace(can))
const canReadEmergency = computed(() => can(PERMISSIONS.emergencyContact.read))
const canReadMedical = computed(() => can(PERMISSIONS.medicalHistory.read))

// Optional modules can fail independently. An unavailable record must not
// appear empty or be overwritten with a blank form.
async function optionalRecord<T>(url: string, allowed: boolean) {
  if (!allowed) return { data: undefined, failed: false }
  try {
    const { data } = await api.get<ApiResponse<T | null>>(url)
    return { data: data ?? undefined, failed: false }
  } catch {
    return { data: undefined, failed: true }
  }
}

const { data: patient, status, error, refresh, clear } = await useAsyncData(
  `patient:${patientId}`,
  async () => {
    const clinicalPath = `/api/v1/patients_clinical/patients/${patientId}`
    const [identity, emergency, guardian, alerts] = await Promise.all([
      api.get<ApiResponse<PatientExtended>>(`/api/v1/patients/${patientId}/extended`),
      optionalRecord<PatientExtended['emergency_contact']>(`${clinicalPath}/emergency-contact`, canReadEmergency.value),
      optionalRecord<PatientExtended['legal_guardian']>(`${clinicalPath}/legal-guardian`, canReadEmergency.value),
      optionalRecord<{ alerts: PatientExtended['active_alerts'] }>(`${clinicalPath}/alerts`, canReadMedical.value)
    ])
    return {
      ...identity.data,
      emergency_contact: emergency.data,
      legal_guardian: guardian.data,
      active_alerts: alerts.data?.alerts ?? [],
      emergencyFailed: emergency.failed || guardian.failed,
      alertsFailed: alerts.failed
    }
  }
)

// Permission changes should refresh optional records only while the patient
// is still readable. Logout also drops the permissions on the departing page.
const canReadPatient = computed(() => can(PERMISSIONS.patients.read))
function refreshIfAllowed() {
  if (canReadPatient.value) return refresh()
  clear()
}
watch([canReadPatient, canReadEmergency, canReadMedical], refreshIfAllowed)
useDataBus().on('patients_clinical', refreshIfAllowed)

const {
  medicalHistory, isLoading: loadingMedical, isSaving: isSavingMedical,
  loadError: medicalError, saveMedicalHistory, fetchMedicalHistory
} = useMedicalHistory(patientIdRef)
const defaultPatientTab = computed(() => access.value.defaultTab)

const tabs = computed(() => {
  const items: Array<{ value: string, label: string, icon: string, slot: string }> = [
    {
      value: 'summary',
      label: t('patientDetail.tabs.summary'),
      icon: 'i-lucide-layout-dashboard',
      slot: 'summary'
    }
  ]

  if (access.value.modes.length) {
    items.push({
      value: 'clinical',
      label: t('patientDetail.tabs.clinical'),
      icon: 'i-lucide-stethoscope',
      slot: 'clinical'
    })
  }

  items.push({
    value: 'info',
    label: t('patientDetail.tabs.info'),
    icon: 'i-lucide-user',
    slot: 'info'
  })

  if (can(PERMISSIONS.budget.read) || can(PERMISSIONS.billing.read) || can(PERMISSIONS.payments.recordRead) || can(PERMISSIONS.documents.read)) {
    items.push({
      value: 'administration',
      label: t('patientDetail.tabs.administration'),
      icon: 'i-lucide-briefcase',
      slot: 'administration'
    })
  }

  if (can(PERMISSIONS.documents.read)) {
    items.push({
      value: 'gallery',
      label: t('patientDetail.tabs.gallery', 'Galería'),
      icon: 'i-lucide-images',
      slot: 'gallery'
    })
  }

  items.push({
    value: 'timeline',
    label: t('patientDetail.tabs.timeline'),
    icon: 'i-lucide-history',
    slot: 'timeline'
  })

  return items
})

// Derive the tab from the URL so switching tabs, reloading, and following
// links into the same patient's chart all select the same workspace.
const activeTab = computed<string>({
  get() {
    const requested = route.query.tab ?? (route.query.clinicalMode || route.query.planId ? 'clinical' : undefined)
    return tabs.value.find(item => item.value === requested)?.value ?? defaultPatientTab.value
  },
  set(tab: string) {
    if (tab === route.query.tab) return
    router.replace({ query: { ...route.query, tab, edit: undefined, action: undefined } })
  }
})

// Permissions used by Datos tab + edit modals.
const canEditMedicalHistory = computed(() =>
  canReadMedical.value && can(PERMISSIONS.medicalHistory.write) && !loadingMedical.value && !medicalError.value
)
const canEditEmergency = computed(() =>
  canReadEmergency.value && can(PERMISSIONS.emergencyContact.write) && !patient.value?.emergencyFailed
)
const canEditPatient = computed(() => can(PERMISSIONS.patients.write))

// Section edit modals state
type SectionType = 'demographics' | 'emergency' | 'guardian' | 'billing' | 'medical'
const editModalOpen = ref(false)
const editModalSection = ref<SectionType>('demographics')
const isSubmitting = ref(false)

function openSectionModal(section: SectionType) {
  if (section === 'medical' && !canEditMedicalHistory.value) return
  if ((section === 'billing' || section === 'demographics') && !canEditPatient.value) return
  if ((section === 'emergency' || section === 'guardian') && !canEditEmergency.value) return
  editModalSection.value = section
  editModalOpen.value = true
}

// Deep-link to a section modal: ?tab=info&edit=medical (medical-history
// card) or ?tab=info&edit=billing (invoice pages, with returnTo).
watch(
  [() => route.query.edit, patient, canEditMedicalHistory, canEditPatient],
  ([edit]) => {
    if (import.meta.client && (edit === 'medical' || edit === 'billing') && patient.value && !editModalOpen.value) {
      openSectionModal(edit)
      if (editModalOpen.value) router.replace({ query: { ...route.query, tab: 'info', edit: undefined } })
    }
  },
  { immediate: true }
)

async function handleSectionSave(_section: SectionType, _data: Record<string, unknown>) {
  await refresh()
}

async function handleMedicalSave(draft: MedicalHistory) {
  if (!canEditMedicalHistory.value) return
  const success = await saveMedicalHistory(draft)
  if (success) editModalOpen.value = false
}

// Resumen smart-cards come from the slot registry. We read the live
// entries so we can show a sensible empty state when no module has
// registered cards yet (e.g. fresh install).
const summaryCards = computed(() =>
  patient.value ? resolve('patient.summary.cards', { patient: patient.value }) : []
)

// Module actions (recalls "Set recall", prescriptions "New prescription")
// shown as a row above the cards since the Quick-actions card was removed.
const summaryActions = computed(() =>
  patient.value ? resolve('patient.summary.actions', { patient: patient.value }) : []
)

// Archive patient
const isArchiveModalOpen = ref(false)

async function restorePatient() {
  if (isSubmitting.value || !canEditPatient.value) return
  isSubmitting.value = true
  try {
    await api.post(`/api/v1/patients/${patientId}/restore`, undefined, { errorToast: false })
    await refresh()
    toast.add({ title: t('patients.updated'), color: 'success' })
  } catch (error: unknown) {
    toast.add({ title: errorMessage(error, t('common.serverError')), color: 'error' })
  } finally {
    isSubmitting.value = false
  }
}

async function archivePatient() {
  if (isSubmitting.value || !canEditPatient.value || patient.value?.status !== 'active') return
  isSubmitting.value = true

  try {
    // Failures are toasted by the catch below — keep single-toast.
    await api.del(`/api/v1/patients/${patientId}`, { errorToast: false })

    toast.add({
      title: t('common.success'),
      description: t('patients.archived'),
      color: 'success'
    })

    await router.push('/patients')
  } catch (error: unknown) {
    toast.add({
      title: t('common.error'),
      description: errorMessage(error, t('common.serverError')),
      color: 'error'
    })
  } finally {
    isSubmitting.value = false
    isArchiveModalOpen.value = false
  }
}

// Check if patient is a minor (under 18)
const isMinor = computed(() => {
  if (!patient.value?.date_of_birth) return false
  const today = clinicNow(currentClinic.value?.timezone)
  const birth = parseDateOnly(patient.value.date_of_birth)
  let years = today.getFullYear() - birth.getFullYear()
  const m = today.getMonth() - birth.getMonth()
  if (m < 0 || (m === 0 && today.getDate() < birth.getDate())) years--
  return years < 18
})

// Header action handlers — delegate to existing flows. New-appointment
// and new-note land on dedicated pages we already have.
function goBack() {
  if (returnTo.value) {
    router.push(returnTo.value)
  } else {
    router.push('/patients')
  }
}

function openEditPatient() {
  openSectionModal('demographics')
}

function newAppointment() {
  if (!access.value.book || patient.value?.status === 'archived') return
  router.push({ path: '/appointments', query: { patient_id: patientId, new: '1' } })
}

function newNote() {
  if (!access.value.note) return
  router.replace({ query: { ...route.query, tab: 'summary', action: 'newNote' }, hash: '#new-note' })
}

function collect() {
  if (!access.value.collect) return
  router.replace({ query: { ...route.query, tab: 'administration', adminMode: 'payments' } })
}
</script>

<template>
  <div class="patient-detail min-w-0 space-y-3 pb-24 lg:pb-6">
    <!-- Loading state -->
    <div
      v-if="status === 'pending' && !patient"
      class="space-y-4"
    >
      <USkeleton class="h-12 w-full" />
      <USkeleton class="h-96 w-full" />
    </div>

    <UAlert
      v-else-if="error || !patient"
      color="error"
      icon="i-lucide-triangle-alert"
      :title="error?.statusCode === 404 ? t('patients.notFound') : t('errors.loadFailed')"
      :actions="[
        { label: t('common.retry'), onClick: () => refresh() },
        { label: t('common.back'), onClick: goBack }
      ]"
    />

    <!-- Patient content -->
    <template v-else-if="patient">
      <!-- Return to invoice banner -->
      <div
        v-if="returnTo?.startsWith('/invoices/')"
        class="alert-surface-info rounded-token-md px-3 py-2 flex flex-wrap items-center justify-between gap-3"
        role="status"
      >
        <span class="text-body">
          {{ t('patients.editingBillingForInvoice') }}
        </span>
        <UButton
          variant="soft"
          color="primary"
          size="sm"
          icon="i-lucide-arrow-left"
          :to="returnTo"
        >
          {{ t('patients.returnToInvoice') }}
        </UButton>
      </div>

      <!-- Persistent header — stays visible across all tabs. -->
      <PatientStickyHeader
        :patient="patient"
        @back="goBack"
        @edit="openEditPatient"
        @new-appointment="newAppointment"
        @new-note="newNote"
        @collect="collect"
        @archive="isArchiveModalOpen = true"
      />

      <UAlert
        v-if="patient.alertsFailed"
        icon="i-lucide-triangle-alert"
        color="warning"
        :title="t('patients.alerts.label') + ' · ' + t('errors.loadFailed')"
        :actions="[{ label: t('common.retry'), onClick: () => refresh() }]"
      />

      <div class="w-full min-w-0">
        <UTabs
          v-model="activeTab"
          :items="tabs"
          :default-value="defaultPatientTab"
          variant="link"
          class="w-full min-w-0"
          :ui="{
            list: 'w-full justify-start overflow-x-auto border-b border-default p-0 gap-1',
            trigger: 'min-h-11 grow-0 shrink-0 px-3 font-medium',
            indicator: 'pointer-events-none',
            content: 'min-w-0 overflow-visible'
          }"
        >
          <!-- Resumen — smart-card grid + clinical-notes feed.
               The whole Resumen body is slot-driven; modules register
               their cards via `.client.ts` plugins that only run after
               hydration. Wrapping in <ClientOnly> keeps the SSR tree
               aligned with the client tree (an identically-shaped
               skeleton grid) so Vue doesn't hit hydration mismatches
               that re-layout the page after refresh. -->
          <template #summary>
            <ClientOnly>
              <div class="mt-4 space-y-4 overflow-visible">
                <div
                  v-if="summaryActions.length"
                  class="flex flex-wrap items-start gap-2"
                >
                  <component
                    :is="entry.component"
                    v-for="entry in summaryActions"
                    :key="entry.id"
                    :ctx="{ patient }"
                  />
                </div>
                <div
                  v-if="summaryCards.length === 0"
                  class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3 lg:gap-4"
                >
                  <div
                    class="md:col-span-2 xl:col-span-3 rounded-token-md border border-dashed border-default px-4 py-8 text-center text-muted"
                  >
                    {{ t('patientDetail.noSummaryCards', 'No hay módulos registrados en el resumen.') }}
                  </div>
                </div>
                <div
                  v-else
                  class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3 lg:gap-4"
                >
                  <component
                    :is="entry.component"
                    v-for="entry in summaryCards"
                    :key="entry.id"
                    :ctx="{ patient }"
                  />
                </div>

                <section
                  id="new-note"
                  class="scroll-mt-40"
                >
                  <ModuleSlot
                    name="patient.summary.feed"
                    :ctx="{ patient }"
                  />
                </section>

                <ModuleSlot
                  name="patient.detail.sidebar"
                  :ctx="{ patient }"
                />
              </div>

              <template #fallback>
                <div class="mt-4 space-y-4">
                  <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3 lg:gap-4">
                    <USkeleton
                      v-for="i in 6"
                      :key="i"
                      class="h-36 w-full rounded-token-lg"
                    />
                  </div>
                  <USkeleton class="h-40 w-full rounded-token-lg" />
                </div>
              </template>
            </ClientOnly>
          </template>

          <!-- Datos tab content -->
          <template #info>
            <div class="mt-4 space-y-3 lg:space-y-4 overflow-visible">
              <USkeleton
                v-if="loadingMedical"
                class="h-40"
              />
              <UAlert
                v-else-if="medicalError"
                color="warning"
                icon="i-lucide-triangle-alert"
                :title="medicalError"
                :actions="[{ label: t('common.retry'), onClick: fetchMedicalHistory }]"
              />
              <MedicalSnapshotCard
                v-else-if="canReadMedical"
                :medical-history="medicalHistory"
                :active-alerts="patient.active_alerts"
                :can-edit="canEditMedicalHistory"
                @edit="openSectionModal('medical')"
                @complete-history="openSectionModal('medical')"
              />

              <UAlert
                v-if="patient.emergencyFailed"
                icon="i-lucide-triangle-alert"
                color="warning"
                :title="t('patients.emergencyContact.title') + ' · ' + t('errors.loadFailed')"
                :actions="[{ label: t('common.retry'), onClick: () => refresh() }]"
              />
              <PersonalInfoCard
                :patient="patient"
                :can-edit="canEditPatient"
                @edit="openSectionModal('demographics')"
              />

              <ContactInfoCard
                :patient="patient"
                :is-minor="isMinor"
                :show-emergency="canReadEmergency && !patient.emergencyFailed"
                :can-edit-emergency="canEditEmergency"
                :can-edit="canEditPatient"
                @edit-contact="openSectionModal('demographics')"
                @edit-emergency="openSectionModal('emergency')"
                @edit-guardian="openSectionModal('guardian')"
              />

              <AdministrativeCard
                :patient="patient"
                :can-edit="canEditPatient"
                @edit="openSectionModal('billing')"
              />

              <ModuleSlot
                name="patient.info.cards"
                :ctx="{ patient }"
              />

              <!-- Danger zone -->
              <UButton
                v-if="canEditPatient && patient.status === 'archived'"
                icon="i-lucide-archive-restore"
                variant="outline"
                :loading="isSubmitting"
                @click="restorePatient"
              >
                {{ t('patients.restore') }}
              </UButton>
              <div
                v-else-if="canEditPatient"
                class="alert-surface-danger rounded-token-lg px-4 py-3 flex flex-wrap items-center justify-between gap-4"
              >
                <div class="min-w-0">
                  <div class="text-ui">
                    {{ t('patients.dangerZone.title') }}
                  </div>
                  <div class="text-caption">
                    {{ t('patients.dangerZone.archiveHelp') }}
                  </div>
                </div>
                <UButton
                  variant="outline"
                  color="error"
                  icon="i-lucide-archive"
                  size="sm"
                  @click="isArchiveModalOpen = true"
                >
                  {{ t('patients.archive') }}
                </UButton>
              </div>
            </div>
          </template>

          <!-- Clinical tab content (Odontogram + Treatment Plans) -->
          <template #clinical>
            <ClinicalTab
              class="mt-2"
              :patient-id="patientId"
              :readonly="!access.editChart"
            />
          </template>

          <!-- Administration tab content (Budgets + Billing + Payments) -->
          <template #administration>
            <div class="mt-4">
              <AdministrationTab
                :patient-id="patientId"
                :patient="patient"
              />
            </div>
          </template>

          <!-- Gallery tab content -->
          <template #gallery>
            <UCard class="mt-4">
              <PhotoGallery :patient-id="patientId" />
            </UCard>
          </template>

          <!-- Timeline tab content -->
          <template #timeline>
            <UCard class="mt-4">
              <PatientTimeline :patient-id="patientId" />
            </UCard>
          </template>
        </UTabs>
      </div>

      <!-- Mobile bottom action bar -->
      <PatientBottomActionBar
        :patient="patient"
        @new-appointment="newAppointment"
        @collect="collect"
        @new-note="newNote"
      />
    </template>

    <!-- Section Edit Modal -->
    <PatientSectionEditModal
      v-if="patient"
      v-model:open="editModalOpen"
      :section="editModalSection"
      :patient="patient"
      :medical-history="medicalHistory"
      :is-saving-medical="isSavingMedical"
      @save="handleSectionSave"
      @save-medical="handleMedicalSave"
    />

    <!-- Archive confirmation modal -->
    <UModal v-model:open="isArchiveModalOpen">
      <template #content>
        <UCard>
          <template #header>
            <h2 class="text-h1 text-default">
              {{ t('patients.archiveConfirm', { name: `${patient?.first_name} ${patient?.last_name}` }) }}
            </h2>
          </template>
          <p class="text-body text-muted">
            {{ t('patients.archiveDescription') }}
          </p>
          <template #footer>
            <div class="flex justify-end gap-3">
              <UButton
                variant="outline"
                color="neutral"
                @click="isArchiveModalOpen = false"
              >
                {{ t('patients.cancel') }}
              </UButton>
              <UButton
                color="error"
                :loading="isSubmitting"
                @click="archivePatient"
              >
                {{ t('patients.archive') }}
              </UButton>
            </div>
          </template>
        </UCard>
      </template>
    </UModal>
  </div>
</template>
