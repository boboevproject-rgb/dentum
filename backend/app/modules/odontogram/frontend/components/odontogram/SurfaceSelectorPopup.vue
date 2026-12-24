<script setup lang="ts">
import type { Surface, Treatment, TreatmentStatus, TreatmentType, TreatmentUpdate } from '~~/app/types'
import { getTreatmentDisplayName } from '~~/app/utils/treatmentView'
import { correctableDiagnosis, diagnosisChanges } from '../clinical/diagnosisReview'
import { getOcclusalPath, getLateralPath, isUpperTooth, getToothTransform, TREATMENT_COLORS } from './ToothSVGPaths'
import { getCategoryForTreatment, getToothNameKey, getToothPositionKeys } from '~~/app/config/odontogramConstants'

const props = defineProps<{
  open: boolean
  toothNumber: number
  treatmentType: TreatmentType
  status: TreatmentStatus
  diagnosisMode?: boolean
  diagnoses?: Treatment[]
  initialSurfaces?: Surface[]
  focusDiagnosis?: boolean
  readonly?: boolean
  saving?: boolean
  saveFailed?: boolean
}>()

const selectedTreatment = defineModel<string | null>('selectedTreatment', { default: null })
const selectedCatalogItemId = defineModel<string | null>('selectedCatalogItemId', { default: null })

const emit = defineEmits<{
  'update:open': [value: boolean]
  'confirm': [surfaces: Surface[]]
  'cancel': []
  'update-diagnosis': [id: string, data: TreatmentUpdate]
  'delete-diagnosis': [id: string]
}>()

const { t, locale } = useI18n()
const { currentClinic } = useClinicState()
const { treatments: catalog } = useTreatmentCatalog()

// Selected surfaces
const selectedSurfaces = ref<Surface[]>([])
const diagnosisStep = ref(false)
const editing = ref<Treatment | null>(null)
const removing = ref<Treatment | null>(null)
const notes = ref('')
const detailsOnly = computed(() => props.diagnosisMode && !editing.value && (props.focusDiagnosis || props.readonly))
const toothLabel = computed(() => props.toothNumber
  ? t('odontogram.tooth') + ' ' + props.toothNumber
  : t('clinical.diagnosis.generalConditions'))
const diagnosisTitle = computed(() => {
  if (removing.value) return t('clinical.diagnosis.removeTitle')
  if (editing.value) return t('clinical.diagnosis.editTitle')
  if (detailsOnly.value || (!diagnosisStep.value && props.diagnoses?.length)) return t('clinical.diagnosis.registeredConditions')
  return diagnosisStep.value ? t('odontogram.selectSurfaces') : t('clinical.diagnosis.selectDiagnosis')
})
const recorded = computed(() => new Intl.DateTimeFormat(locale.value, {
  dateStyle: 'medium', timeStyle: 'short', timeZone: currentClinic.value?.timezone || undefined
}))

function diagnosisName(row: Treatment) {
  return getTreatmentDisplayName({ ...row, treatment_type: row.clinical_type }, locale.value, t)
}

function diagnosisDate(row: Treatment) {
  const when = Date.parse(row.recorded_at)
  return Number.isFinite(when) ? recorded.value.format(when) : ''
}

function diagnosisSurfaces(row: Treatment) {
  return row.teeth.find(member => member.tooth_number === props.toothNumber)?.surfaces || []
}

const selectedName = computed(() => {
  const item = catalog.value.find(entry => entry.id === selectedCatalogItemId.value)
  if (item) return item.names[locale.value] || item.names.ru || item.names.en || item.internal_code
  if (editing.value && editing.value.clinical_type === selectedTreatment.value) return diagnosisName(editing.value)
  return selectedTreatment.value ? t('odontogram.treatments.types.' + selectedTreatment.value, selectedTreatment.value) : ''
})

function matchesSelected(row: Treatment) {
  return selectedCatalogItemId.value && row.catalog_item_id
    ? row.catalog_item_id === selectedCatalogItemId.value
    : row.clinical_type === selectedTreatment.value
}

function matchesSelection(row: Treatment) {
  const surfaces = diagnosisSurfaces(row)
  return matchesSelected(row) && surfaces.length === selectedSurfaces.value.length
    && surfaces.every(s => selectedSurfaces.value.includes(s))
}

const duplicate = computed(() => {
  // Older records may already repeat. Allow correcting their notes in place.
  if (editing.value && matchesSelection(editing.value)) return undefined
  return props.diagnoses?.find(matchesSelection)
})

function editDiagnosis(row: Treatment) {
  if (props.saving || props.readonly || !correctableDiagnosis(row)) return
  editing.value = row
  selectedTreatment.value = row.clinical_type
  selectedCatalogItemId.value = row.catalog_item_id ?? null
  selectedSurfaces.value = [...diagnosisSurfaces(row)]
  notes.value = row.notes ?? ''
  diagnosisStep.value = true
}

function confirmDeletion() {
  if (!removing.value || props.saving || props.readonly) return
  emit('delete-diagnosis', removing.value.id)
}

const invalidReplacement = computed(() => !!editing.value && !selectedCatalogItemId.value
  && selectedTreatment.value !== editing.value.clinical_type
  && getCategoryForTreatment(selectedTreatment.value ?? '') !== 'diagnostico')

// All surfaces
const allSurfaces: Surface[] = ['M', 'D', 'O', 'V', 'L']

// Get paths for the tooth
const occlusalPaths = computed(() => getOcclusalPath(props.toothNumber))
const lateralPaths = computed(() => getLateralPath(props.toothNumber))
const _isUpper = computed(() => isUpperTooth(props.toothNumber))
const toothTransform = computed(() => getToothTransform(props.toothNumber))

// Determine quadrant for symmetry
const quadrant = computed(() => Math.floor(props.toothNumber / 10))

// Check if the tooth is on the left side (quadrants 2, 3, 6, 7)
// For left side teeth, the tooth shape should be mirrored horizontally
// so that M (mesial) appears on the correct side relative to midline
const isLeftSide = computed(() => [2, 3, 6, 7].includes(quadrant.value))

// Check if the tooth is on the lower arch (quadrants 3, 4, 7, 8)
// For lower teeth, the tooth shape should be mirrored vertically
// so that V (vestibular) appears at the bottom and L (lingual) at the top
const isLower = computed(() => [3, 4, 7, 8].includes(quadrant.value))

// Build the transform string for the occlusal view based on quadrant
const occlusalGroupTransform = computed(() => {
  const transforms: string[] = []

  // Apply horizontal flip for left-side teeth
  if (isLeftSide.value) {
    transforms.push('translate(50, 0) scale(-1, 1)')
  }

  // Apply vertical flip for lower teeth
  if (isLower.value) {
    // If already horizontally flipped, we need to adjust
    if (isLeftSide.value) {
      // Reset and apply both flips: scale(-1, -1) centered
      return 'translate(50, 50) scale(-1, -1)'
    } else {
      transforms.push('translate(0, 50) scale(1, -1)')
    }
  }

  return transforms.join(' ')
})

// Get correct X position for M label based on quadrant
// M (mesial) is always toward midline: left side of view for right teeth, right side for left teeth
// M/D/V/L/O labels sit at their surface centers, which stay inside the anatomical
// outline. The labels render outside the mirror group, so apply the same quadrant
// mirror the group transform applies.
const labelAnchors = computed(() => {
  const centers = occlusalPaths.value.surfaceCenters
  const mirror = (point: { x: number, y: number }) => ({
    x: isLeftSide.value ? 50 - point.x : point.x,
    y: isLower.value ? 50 - point.y : point.y
  })
  const anchor = (surface: string, fallback: { x: number, y: number }) =>
    mirror(centers[surface] ?? fallback)
  return {
    M: anchor('M', { x: 12, y: 25 }),
    D: anchor('D', { x: 38, y: 25 }),
    V: anchor('V', { x: 25, y: 12 }),
    L: anchor('L', { x: 25, y: 38 }),
    O: anchor('O', { x: 25, y: 25 })
  }
})
const toothName = computed(() => {
  const nameKey = getToothNameKey(props.toothNumber)
  const positionKeys = getToothPositionKeys(props.toothNumber)
  return `${t(nameKey)} ${t(positionKeys.vertical)} ${t(positionKeys.horizontal)}`
})

// Lateral view dimensions from viewBox
// Crop viewBox to crown + gum area only (hide root and root canal)
// to keep the popup compact.
const CROWN_TOP_PADDING = 6
const CROWN_BOTTOM_PADDING = 4
const lateralViewBox = computed(() => {
  const vb = lateralPaths.value.viewBox.split(' ').map(Number)
  const vbWidth = vb[2] || 60
  const vbHeight = vb[3] || 100

  // gumLine format: "M 0,<y> Q ..." — y marks top of the crown
  const match = lateralPaths.value.gumLine.match(/M\s*\d+(?:\.\d+)?\s*,\s*(\d+(?:\.\d+)?)/)
  const gumY = match && match[1] ? parseFloat(match[1]) : vbHeight * 0.65

  const cropY = Math.max(0, gumY - CROWN_TOP_PADDING)
  const cropH = vbHeight - cropY + CROWN_BOTTOM_PADDING
  return `0 ${cropY} ${vbWidth} ${cropH}`
})
const lateralDimensions = computed(() => {
  const vb = lateralViewBox.value.split(' ').map(Number)
  const vbWidth = vb[2] || 60
  const vbHeight = vb[3] || 100
  const aspectRatio = vbWidth / vbHeight

  // Keep display width at 160px for the popup
  const displayWidth = 160
  const displayHeight = Math.round(displayWidth / aspectRatio)

  return { displayWidth, displayHeight }
})

// Treatment color
const treatmentColor = computed(() => TREATMENT_COLORS[props.treatmentType] || '#3B82F6')

// Toggle surface selection
function toggleSurface(surface: Surface) {
  if (props.saving) return
  const index = selectedSurfaces.value.indexOf(surface)
  if (index >= 0) {
    selectedSurfaces.value.splice(index, 1)
  } else {
    selectedSurfaces.value.push(surface)
  }
}

// Check if surface is selected
function isSurfaceSelected(surface: Surface): boolean {
  return selectedSurfaces.value.includes(surface)
}

// Get surface fill color
function getSurfaceFill(surface: Surface): string {
  if (isSurfaceSelected(surface)) {
    if (props.status === 'planned') {
      return 'url(#surface-pattern)'
    }
    return treatmentColor.value
  }
  return 'var(--odontogram-fill, #FFFFFF)'
}

// Get surface opacity
function getSurfaceOpacity(surface: Surface): number {
  return isSurfaceSelected(surface) ? 0.8 : 1
}

// Confirm selection
function handleConfirm() {
  if (props.saving) return
  if (props.diagnosisMode) {
    if (props.readonly || !selectedTreatment.value || duplicate.value || invalidReplacement.value) return
    if (editing.value) {
      emit('update-diagnosis', editing.value.id,
        diagnosisChanges(editing.value, notes.value, selectedSurfaces.value,
          selectedCatalogItemId.value, selectedTreatment.value as TreatmentType))
    } else {
      emit('confirm', [...selectedSurfaces.value])
    }
  } else if (selectedSurfaces.value.length > 0) {
    emit('confirm', [...selectedSurfaces.value])
  }
  // The chart closes the dialog only after the server accepts the record.
}

// Cancel selection
function handleCancel() {
  if (props.saving) return
  selectedSurfaces.value = []
  if (props.diagnosisMode) {
    // A cancelled diagnosis must not remain armed in the chart toolbar,
    // where a later tooth click could apply it without a fresh review.
    selectedTreatment.value = null
    selectedCatalogItemId.value = null
  }
  emit('cancel')
  emit('update:open', false)
}

function continueToSurfaceSelection() {
  if (selectedTreatment.value) diagnosisStep.value = true
}

// Reset when opening
watch(() => props.open, (isOpen) => {
  if (isOpen) {
    editing.value = null
    removing.value = null
    notes.value = ''
    selectedSurfaces.value = [...(props.initialSurfaces ?? [])]
    diagnosisStep.value = false
    if (props.diagnosisMode) {
      selectedTreatment.value = null
      selectedCatalogItemId.value = null
    }
  }
})
</script>

<template>
  <UModal
    :open="open"
    :dismissible="!saving"
    :title="toothLabel"
    :ui="{ content: 'sm:max-w-2xl', footer: 'p-3 sm:p-4' }"
    @update:open="handleCancel"
  >
    <template #header>
      <div class="flex items-center gap-3">
        <div
          class="w-8 h-8 rounded-lg flex items-center justify-center"
          :style="{ backgroundColor: treatmentColor + '20' }"
        >
          <div
            class="w-3 h-3 rounded-full"
            :style="{ backgroundColor: treatmentColor }"
          />
        </div>
        <div>
          <h3 class="text-base font-semibold">
            {{ diagnosisMode ? diagnosisTitle : t('odontogram.selectSurfaces') }}
          </h3>
          <p class="text-caption text-subtle">
            <!-- Before a diagnosis is picked treatmentType is only the chart's
                 placeholder default, so name just the tooth. -->
            <template v-if="!diagnosisMode || selectedTreatment">
              {{ diagnosisMode ? selectedName : t(`odontogram.treatments.types.${treatmentType}`) }} ·
            </template>
            {{ toothLabel }}
          </p>
        </div>
      </div>
    </template>

    <template #body>
      <div class="surface-selector">
        <div
          v-if="diagnosisMode && diagnoses?.length && !editing"
          role="status"
          data-testid="existing-diagnoses"
          class="min-w-0 space-y-2"
        >
          <article
            v-for="row in removing ? [removing] : diagnoses"
            :key="row.id"
            class="rounded-xl border p-3 min-w-0"
            :class="removing ? 'border-error' : matchesSelected(row) ? 'border-primary bg-primary/5' : 'border-default bg-elevated/50'"
            data-testid="recorded-diagnosis"
          >
            <div class="flex flex-wrap items-start gap-2 justify-between">
              <div class="min-w-0 flex-1 basis-40 [overflow-wrap:anywhere]">
                <p class="text-sm font-semibold text-default">
                  {{ diagnosisName(row) }}
                </p>
                <p class="mt-1 text-caption text-muted">
                  {{ diagnosisDate(row) }}
                  <template v-if="row.performed_by_name">
                    · {{ row.performed_by_name }}
                  </template>
                </p>
              </div>
              <div
                v-if="!readonly && !removing && correctableDiagnosis(row)"
                class="flex flex-wrap gap-2"
              >
                <UButton
                  icon="i-lucide-pencil"
                  variant="outline"
                  data-testid="edit-diagnosis"
                  :disabled="saving"
                  @click="editDiagnosis(row)"
                >
                  {{ t('actions.edit') }}
                </UButton>
                <UButton
                  icon="i-lucide-trash-2"
                  color="error"
                  variant="ghost"
                  data-testid="remove-diagnosis"
                  :disabled="saving"
                  @click="removing = row"
                >
                  {{ t('actions.delete') }}
                </UButton>
              </div>
              <UBadge
                v-else-if="!removing"
                color="neutral"
                variant="subtle"
              >
                {{ t('odontogram.readOnly') }}
              </UBadge>
            </div>
            <div
              v-if="diagnosisSurfaces(row).length"
              class="mt-2 flex flex-wrap gap-1"
            >
              <UBadge
                v-for="surface in diagnosisSurfaces(row)"
                :key="surface"
                variant="subtle"
              >
                {{ surface }} · {{ t('odontogram.surfaces.' + surface) }}
              </UBadge>
            </div>
            <p
              v-if="row.notes"
              class="mt-2 text-sm text-default whitespace-pre-wrap [overflow-wrap:anywhere]"
            >
              {{ row.notes }}
            </p>
            <p
              v-if="removing"
              class="mt-3 text-sm text-error"
              role="alert"
            >
              {{ t('clinical.diagnosis.confirmRemoval') }}
            </p>
          </article>
        </div>
        <p
          v-if="diagnosisMode && diagnoses?.length && !editing && !removing && !detailsOnly"
          class="font-medium text-sm text-default"
        >
          {{ t('clinical.diagnosis.addAnother') }}
        </p>
        <TreatmentBar
          v-if="diagnosisMode && !diagnosisStep && !removing && !detailsOnly"
          v-model:selected-treatment="selectedTreatment"
          v-model:selected-catalog-item-id="selectedCatalogItemId"
          selected-status="existing"
          mode="diagnosis"
          hide-diagnosis-indicator
        />
        <p
          v-if="diagnosisMode && !diagnosisStep && !removing && !detailsOnly"
          class="text-caption text-subtle"
        >
          {{ t('clinical.diagnosis.chooseDiagnosisAndSurfaces', 'Выберите диагноз и при необходимости отметьте поверхности') }}
        </p>
        <!-- Tooth visualization -->
        <div
          v-if="!diagnosisMode || (diagnosisStep && !removing)"
          class="surface-selection-step"
          data-testid="surface-selection-step"
        >
          <label
            v-if="editing"
            class="block mb-4 text-sm font-medium"
          >
            {{ t('clinical.diagnosis.description') }}
            <textarea
              v-model="notes"
              rows="2"
              :disabled="saving"
              data-testid="diagnosis-description"
              class="block w-full rounded-lg border border-default bg-default text-default text-sm p-2 mt-1"
            />
          </label>
          <div class="tooth-views">
            <!-- Occlusal View -->
            <div class="view-container">
              <div class="view-label">
                {{ t('odontogram.views.occlusal') }}
              </div>
              <svg
                width="160"
                height="160"
                viewBox="0 0 50 50"
                class="tooth-svg"
              >
                <!-- Pattern definition -->
                <defs>
                  <clipPath :id="`occlusal-surface-clip-${toothNumber}`">
                    <path :d="occlusalPaths.outline" />
                  </clipPath>
                  <pattern
                    id="surface-pattern"
                    patternUnits="userSpaceOnUse"
                    width="4"
                    height="4"
                    patternTransform="rotate(45)"
                  >
                    <line
                      x1="0"
                      y1="0"
                      x2="0"
                      y2="4"
                      :stroke="treatmentColor"
                      stroke-width="2"
                    />
                  </pattern>
                </defs>

                <!-- Tooth paths group with transform for quadrant symmetry -->
                <g :transform="occlusalGroupTransform">
                  <!-- Outline (fill under, stroke redrawn after surfaces) -->
                  <path
                    :d="occlusalPaths.outline"
                    fill="var(--odontogram-fill-shade)"
                    stroke="none"
                  />

                  <!-- Surfaces (clickable), clipped so silhouette stays anatomical -->
                  <g :clip-path="`url(#occlusal-surface-clip-${toothNumber})`">
                    <path
                      v-for="(path, surface) in occlusalPaths.surfaces"
                      :key="surface"
                      :d="path"
                      :fill="getSurfaceFill(surface as Surface)"
                      :opacity="getSurfaceOpacity(surface as Surface)"
                      :stroke="isSurfaceSelected(surface as Surface) ? treatmentColor : 'var(--odontogram-outline-light)'"
                      :stroke-width="isSurfaceSelected(surface as Surface) ? 2 : 0.5"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      class="surface-path"
                      @click="toggleSurface(surface as Surface)"
                    />
                  </g>

                  <!-- Highlight details (fissures) — drawn after fills so they remain visible -->
                  <g
                    :clip-path="`url(#occlusal-surface-clip-${toothNumber})`"
                    pointer-events="none"
                  >
                    <path
                      v-for="(highlightPath, idx) in occlusalPaths.highlight"
                      :key="`occlusal-highlight-${idx}`"
                      :d="highlightPath"
                      fill="none"
                      stroke="var(--odontogram-detail)"
                      stroke-width="0.75"
                      stroke-linecap="round"
                    />
                  </g>

                  <!-- Crisp outline on top so the anatomical edge is never covered -->
                  <path
                    :d="occlusalPaths.outline"
                    fill="none"
                    stroke="var(--odontogram-outline)"
                    stroke-width="1.25"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    pointer-events="none"
                  />
                </g>

                <!-- Surface labels (outside transform to remain readable) -->
                <text
                  :x="labelAnchors.M.x"
                  :y="labelAnchors.M.y"
                  class="surface-label"
                  @click="toggleSurface('M')"
                >M</text>
                <text
                  :x="labelAnchors.D.x"
                  :y="labelAnchors.D.y"
                  class="surface-label"
                  @click="toggleSurface('D')"
                >D</text>
                <text
                  :x="labelAnchors.V.x"
                  :y="labelAnchors.V.y"
                  class="surface-label"
                  @click="toggleSurface('V')"
                >V</text>
                <text
                  :x="labelAnchors.L.x"
                  :y="labelAnchors.L.y"
                  class="surface-label"
                  @click="toggleSurface('L')"
                >L</text>
                <text
                  :x="labelAnchors.O.x"
                  :y="labelAnchors.O.y"
                  class="surface-label-center"
                  @click="toggleSurface('O')"
                >O</text>
              </svg>
            </div>

            <!-- Lateral View -->
            <div class="view-container">
              <div class="view-label">
                {{ t('odontogram.views.lateral') }}
              </div>
              <svg
                :width="lateralDimensions.displayWidth"
                :height="lateralDimensions.displayHeight"
                :viewBox="lateralViewBox"
                class="tooth-svg lateral"
                :style="{ transform: toothTransform, transformOrigin: 'center center' }"
              >
                <!-- Gum line -->
                <path
                  :d="lateralPaths.gumLine"
                  fill="none"
                  stroke="var(--odontogram-gum)"
                  stroke-width="1.5"
                />

                <!-- Crown -->
                <path
                  :d="lateralPaths.crown"
                  fill="var(--odontogram-fill)"
                  stroke="var(--odontogram-outline)"
                  stroke-width="1.25"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                />

                <!-- Highlight details -->
                <path
                  v-for="(highlightPath, idx) in lateralPaths.highlight"
                  :key="`highlight-${idx}`"
                  :d="highlightPath"
                  fill="none"
                  stroke="var(--odontogram-detail)"
                  stroke-width="0.75"
                  stroke-linecap="round"
                />

                <!-- The lateral aspect is the vestibular face. Making the
                   crown itself a keyboard-accessible hit target lets a
                   clinician select it directly from the side view. -->
                <path
                  :d="lateralPaths.crown"
                  fill="transparent"
                  stroke="transparent"
                  class="lateral-surface-target"
                  role="button"
                  tabindex="0"
                  data-testid="lateral-surface-v"
                  :aria-label="t('odontogram.surfaces.V')"
                  :aria-pressed="isSurfaceSelected('V')"
                  @click="toggleSurface('V')"
                  @keydown.enter.prevent="toggleSurface('V')"
                  @keydown.space.prevent="toggleSurface('V')"
                />
              </svg>
            </div>
          </div>

          <!-- Surface buttons -->
          <div class="surface-buttons">
            <button
              v-for="surface in allSurfaces"
              :key="surface"
              type="button"
              class="surface-btn"
              :aria-pressed="isSurfaceSelected(surface)"
              :disabled="saving"
              :class="{ selected: isSurfaceSelected(surface) }"
              :style="isSurfaceSelected(surface) ? { borderColor: treatmentColor, backgroundColor: treatmentColor + '15' } : {}"
              @click="toggleSurface(surface)"
            >
              <span class="surface-letter">{{ surface }}</span>
              <span class="surface-name">{{ t(`odontogram.surfaces.${surface}`) }}</span>
            </button>
          </div>

          <!-- Selected surfaces summary -->
          <div
            v-if="selectedSurfaces.length > 0"
            class="selected-summary"
          >
            <span class="summary-label">{{ t('odontogram.selectedSurfaces') }}:</span>
            <div class="summary-badges">
              <span
                v-for="surface in selectedSurfaces"
                :key="surface"
                class="summary-badge"
                :style="{ backgroundColor: treatmentColor + '20', color: treatmentColor }"
              >
                {{ surface }} - {{ t(`odontogram.surfaces.${surface}`) }}
              </span>
            </div>
          </div>

          <!-- Tooth info -->
          <div class="tooth-info">
            <UIcon
              name="i-lucide-info"
              class="w-4 h-4"
            />
            <span>{{ toothName }}</span>
          </div>
        </div>
      </div>
    </template>

    <template #footer>
      <div
        v-if="removing"
        class="flex flex-wrap justify-end w-full gap-2"
      >
        <UButton
          color="neutral"
          variant="outline"
          :disabled="saving"
          data-testid="cancel-diagnosis-removal"
          @click="removing = null"
        >
          {{ t('actions.cancel') }}
        </UButton>
        <UButton
          color="error"
          :loading="saving"
          data-testid="confirm-diagnosis-removal"
          @click="confirmDeletion"
        >
          {{ t('actions.delete') }}
        </UButton>
      </div>
      <UButton
        v-else-if="detailsOnly"
        color="neutral"
        variant="outline"
        @click="handleCancel"
      >
        {{ t('actions.close') }}
      </UButton>
      <div
        v-else
        class="flex flex-wrap gap-2 justify-between items-center w-full"
      >
        <div
          v-if="diagnosisMode && diagnosisStep && duplicate"
          class="flex w-full flex-wrap items-center gap-2 rounded-lg bg-elevated p-2 text-sm"
          role="alert"
        >
          {{ t('clinical.diagnosis.duplicate') }}
          <UButton
            v-if="!editing && correctableDiagnosis(duplicate)"
            variant="outline"
            :disabled="saving"
            @click="editDiagnosis(duplicate)"
          >
            {{ t('actions.edit') }}
          </UButton>
        </div>
        <p
          v-if="invalidReplacement"
          class="text-caption text-error w-full"
          role="alert"
        >
          {{ t('clinical.diagnosis.chooseCatalogItem') }}
        </p>
        <p
          v-if="saveFailed"
          class="w-full text-sm text-error"
          role="alert"
        >
          {{ t('errors.createFailed') }}
        </p>
        <span class="text-caption text-subtle">
          <template v-if="diagnosisMode">{{ diagnosisStep ? '2 / 2' : '1 / 2' }} · </template>
          {{ selectedSurfaces.length }} {{ t('odontogram.surfacesSelected') }}
        </span>
        <div class="flex flex-wrap gap-2">
          <UButton
            color="neutral"
            variant="ghost"
            :disabled="saving"
            @click="handleCancel"
          >
            {{ t('common.cancel') }}
          </UButton>
          <UButton
            v-if="diagnosisMode && diagnosisStep"
            color="neutral"
            variant="outline"
            icon="i-lucide-arrow-left"
            :disabled="saving"
            @click="diagnosisStep = false"
          >
            {{ editing ? t('clinical.diagnosis.changeType') : t('common.back') }}
          </UButton>
          <UButton
            v-if="diagnosisMode && !diagnosisStep"
            color="primary"
            variant="solid"
            trailing-icon="i-lucide-arrow-right"
            :disabled="!selectedTreatment || invalidReplacement"
            data-testid="diagnosis-next"
            @click="continueToSurfaceSelection"
          >
            {{ t('common.next') }}
          </UButton>
          <UButton
            v-else
            color="primary"
            variant="solid"
            :disabled="diagnosisMode ? !selectedTreatment || !!duplicate || invalidReplacement : selectedSurfaces.length === 0"
            :loading="saving"
            @click="handleConfirm"
          >
            {{ editing ? t('actions.save') : t('common.confirm') }}
          </UButton>
        </div>
      </div>
    </template>
  </UModal>
</template>

<style scoped>
.surface-selector {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.tooth-views {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: clamp(12px, 4vw, 32px);
}

.view-container {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}

.view-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--color-gray-500);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.tooth-svg {
  background: var(--odontogram-bg);
  border-radius: 12px;
  padding: 8px;
  max-width: min(160px, calc((100vw - 5rem) / 2));
  height: auto;
}

.tooth-svg.lateral {
  transform-origin: center;
}

.lateral-surface-target {
  cursor: pointer;
  pointer-events: all;
}

.lateral-surface-target:focus-visible {
  stroke: var(--color-primary) !important;
  stroke-width: 3px;
  outline: none;
}

.surface-path {
  cursor: pointer;
  transition: all 0.15s ease;
}

.surface-path:hover {
  filter: brightness(0.95);
}

.surface-label,
.surface-label-center {
  font-size: 6px;
  font-weight: 600;
  fill: #6B7280;
  text-anchor: middle;
  cursor: pointer;
  user-select: none;
}

.surface-label-center {
  fill: #9CA3AF;
}

/* Surface buttons */
.surface-buttons {
  display: flex;
  justify-content: center;
  gap: 8px;
  flex-wrap: wrap;
}

.surface-btn {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 12px 16px;
  border: 2px solid #E5E7EB;
  border-radius: 10px;
  background: white;
  transition: all 0.15s ease;
  min-width: 80px;
}

:root.dark .surface-btn {
  background: #27272A;
  border-color: #3F3F46;
}

.surface-btn:hover {
  border-color: #93C5FD;
  transform: translateY(-1px);
}

.surface-btn.selected {
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.15);
}

.surface-letter {
  font-size: 18px;
  font-weight: 700;
  color: #374151;
}

:root.dark .surface-letter {
  color: #E5E7EB;
}

.surface-name {
  font-size: 11px;
  color: #6B7280;
}

/* Selected summary */
.selected-summary {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  background: #F9FAFB;
  border-radius: 8px;
}

:root.dark .selected-summary {
  background: #27272A;
}

.summary-label {
  font-size: 12px;
  font-weight: 500;
  color: #6B7280;
}

.summary-badges {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.summary-badge {
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 500;
}

/* Tooth info */
.tooth-info {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-size: 13px;
  color: #6B7280;
  padding: 8px;
  background: #F4F4F5;
  border-radius: 6px;
}

:root.dark .tooth-info {
  background: #27272A;
  color: #A1A1AA;
}
</style>
