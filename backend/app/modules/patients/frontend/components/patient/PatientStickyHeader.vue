<script setup lang="ts">
import type { PatientExtended } from '~~/app/types'
import { parseDateOnly } from '~~/app/utils/wallClock'
import { PERMISSIONS } from '~~/app/config/permissions'
import { genderLabelKey } from '../../utils/genderLabelKey'
import { patientWorkspace } from '../../utils/patientWorkspace'

const props = defineProps<{ patient: PatientExtended }>()

const emit = defineEmits<{
  edit: []
  back: []
  archive: []
  newAppointment: []
  newNote: []
  collect: []
}>()

const { t, locale } = useI18n()
const { can } = usePermissions()
const access = computed(() => patientWorkspace(can))
const fullName = computed(() => [props.patient.last_name, props.patient.first_name].join(' '))
const initials = computed(() => [props.patient.first_name, props.patient.last_name].map(n => n?.[0]).join('').toUpperCase())
const genderLabel = computed(() => {
  const key = genderLabelKey(props.patient.gender)
  return key ? t(key) : null
})
const isArchived = computed(() => props.patient.status === 'archived')

const actionItems = computed(() => [
  ...(can(PERMISSIONS.patients.write)
    ? [{
        label: t('patientDetail.editPatient'),
        icon: 'i-lucide-pencil',
        onSelect: () => emit('edit')
      }]
    : []),
  ...(access.value.note
    ? [{
        label: t('clinicalNotes.feed.addAdministrative'),
        icon: 'i-lucide-notebook-pen',
        onSelect: () => emit('newNote')
      }]
    : []),
  ...(access.value.collect
    ? [{
        label: t('patientDetail.collect'),
        icon: 'i-lucide-wallet',
        onSelect: () => emit('collect')
      }]
    : []),
  ...(can(PERMISSIONS.patients.write) && !isArchived.value
    ? [{
        label: t('patients.archive'),
        icon: 'i-lucide-archive',
        color: 'error' as const,
        onSelect: () => emit('archive')
      }]
    : [])
])
</script>

<template>
  <header
    class="patient-sticky-header sticky top-0 z-20 rounded-xl border border-default bg-surface px-2 py-2 shadow-sm sm:px-4 sm:py-3"
    :aria-label="t('patients.header.ariaLabel')"
  >
    <div class="flex items-center gap-1 sm:gap-3">
      <UButton
        variant="ghost"
        color="neutral"
        icon="i-lucide-arrow-left"
        :aria-label="t('common.back')"
        class="size-11 shrink-0 justify-center"
        @click="emit('back')"
      />
      <UAvatar
        :src="patient.photo_url || undefined"
        :alt="fullName"
        :text="initials"
        size="xl"
        class="hidden shrink-0 bg-primary/10 text-primary sm:inline-flex"
      />
      <div class="min-w-0 flex-1">
        <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
          <h1 class="text-lg leading-snug font-semibold tracking-tight text-default [overflow-wrap:anywhere] sm:text-xl">
            {{ fullName }}
          </h1>
          <UBadge
            v-if="isArchived"
            color="neutral"
            variant="subtle"
          >
            {{ t('patients.status.archived') }}
          </UBadge>
          <UTooltip
            v-if="patient.do_not_contact"
            :text="t('patients.doNotContact.hint')"
          >
            <UBadge
              color="warning"
              variant="subtle"
              icon="i-lucide-bell-off"
              size="sm"
            >
              {{ t('patients.doNotContact.label') }}
            </UBadge>
          </UTooltip>
        </div>
        <div class="mt-0.5 flex flex-wrap gap-x-3 text-caption text-muted">
          <span
            v-if="patient.date_of_birth"
            class="inline-flex items-center gap-1 tabular-nums"
            :title="t('patients.dateOfBirth')"
          >
            <UIcon name="i-lucide-cake" />
            {{ parseDateOnly(patient.date_of_birth).toLocaleDateString(locale) }}
          </span>
          <span v-if="genderLabel">{{ genderLabel }}</span>
          <span
            v-if="patient.national_id"
            class="hidden xl:inline-flex items-center gap-1 [overflow-wrap:anywhere]"
          >
            <UIcon name="i-lucide-id-card" />
            {{ patient.national_id_type?.toUpperCase() }} {{ patient.national_id }}
          </span>
        </div>
      </div>
      <div class="hidden items-center lg:flex">
        <UButton
          v-if="patient.phone"
          icon="i-lucide-phone"
          color="neutral"
          variant="ghost"
          :href="`tel:${patient.phone}`"
          :aria-label="t('patients.phone') + ' ' + patient.phone"
          :title="patient.phone"
          class="min-h-11"
        >
          <span
            class="hidden xl:inline"
            dir="ltr"
          >{{ patient.phone }}</span>
        </UButton>
        <UButton
          v-if="patient.email"
          icon="i-lucide-mail"
          color="neutral"
          variant="ghost"
          :href="`mailto:${patient.email}`"
          :aria-label="t('patients.email') + ' ' + patient.email"
          :title="patient.email"
          class="size-11 justify-center"
        />
      </div>
      <UButton
        v-if="access.book && !isArchived"
        icon="i-lucide-calendar-plus"
        :aria-label="t('patientDetail.scheduleAppointment')"
        class="hidden min-h-11 lg:inline-flex"
        @click="emit('newAppointment')"
      >
        {{ t('patientDetail.scheduleAppointment') }}
      </UButton>
      <UDropdownMenu
        v-if="actionItems.length"
        :items="actionItems"
        :content="{ align: 'end' }"
      >
        <UButton
          color="neutral"
          variant="outline"
          icon="i-lucide-ellipsis"
          :aria-label="t('patientDetail.actions.label')"
          class="size-11 shrink-0 justify-center"
        />
      </UDropdownMenu>
    </div>
    <ClientOnly>
      <div class="mt-2 flex flex-wrap items-center gap-1.5 empty:hidden">
        <ModuleSlot
          name="patient.header.alerts"
          :ctx="{ patient }"
        />
      </div>
    </ClientOnly>
  </header>
</template>
