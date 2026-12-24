<script setup lang="ts">
/**
 * OdontogramChart - Main dental chart component
 *
 * Features:
 * - Interactive tooth visualization with dual view (occlusal + lateral)
 * - Click-to-apply treatment mode with keyboard shortcuts
 * - Timeline slider for historical view
 * - Treatment management (add, edit, delete, perform)
 */

import type {
  Arch,
  ClinicalType,
  OdontogramHistoryEntry,
  Surface,
  ToothRecord,
  ToothTreatmentView,
  Treatment,
  TreatmentCreate,
  TreatmentUpdate,
  TreatmentStatus
} from '~~/app/types'
import { PERMANENT_TEETH, DECIDUOUS_TEETH, TREATMENT_SHORTCUTS } from '~~/app/constants/odontogram'
import { calculateToothRange, getMultiToothConfig, isSameArch } from '~~/app/config/odontogramConstants'
import { viewsForTooth } from '~~/app/utils/treatmentView'
import { isSurfaceTreatment } from './TreatmentIcons'
import { PERMISSIONS } from '~~/app/config/permissions'
import { correctableDiagnosis, diagnosesForTooth } from '../clinical/diagnosisReview'
import PlanDiagnosisStrip, { type PlanDiagnosis } from './PlanDiagnosisStrip.vue'

export type OdontogramMode = 'full' | 'view-only' | 'diagnosis' | 'planning'

const props = withDefaults(defineProps<{
  patientId: string
  mode?: OdontogramMode
  initialTooth?: number | null
  /** A read-only snapshot, supplied by the owning history screen. */
  snapshot?: { teeth: ToothRecord[], treatments: Treatment[] }
  /** Disable every chart mutation while keeping the current view visible. */
  readonly?: boolean
  statusFilter?: TreatmentStatus[]
  /** Teeth to highlight (for hover linking from parent) */
  highlightedTeethProp?: number[]
  /** Global treatment IDs to highlight in the globals strip (hover linking). */
  highlightedGlobalIds?: string[]
  /** Plan ID for filtering treatments in planning mode */
  planId?: string
  /** Plan title shown as context banner inside the TreatmentBar (planning mode). */
  planTitle?: string
}>(), {
  mode: 'full',
  readonly: false,
  highlightedTeethProp: () => [],
  highlightedGlobalIds: () => []
})

const emit = defineEmits<{
  treatmentAdd: [treatment: Treatment]
  treatmentPerform: [treatmentId: string]
  /** Fired after any treatment mutation (add/update/delete/perform) */
  treatmentsChanged: []
  /** Emitted when user hovers over a tooth (for hover linking) */
  toothHover: [toothNumber: number | null]
  toothSelected: [toothNumber: number | null]
  chartData: [rows: Treatment[] | null, failed: boolean]
  /** Emitted when user hovers a chip in the globals strip. */
  globalHover: [treatmentId: string | null]
  /** Arch currently under hover (for painting the arch halo). */
  archHover: [arch: 'upper' | 'lower' | null]
  treatmentRecommendation: [recommendation: { catalogItemId: string, diagnosisName: string, toothNumber: number }]
}>()

const { t, locale } = useI18n()
const toast = useToast()

// ============================================================================
// Composables
// ============================================================================

const {
  loading,
  error,
  fetchOdontogram,
  fetchPatientHistory,
  displayTeeth,
  treatments,
  treatmentsLoading,
  treatmentsError,
  fetchTreatments,
  createTreatment,
  performTreatment,
  deleteTreatment,
  updateTreatment,
  timelineDates,
  viewingDate,
  timelineLoading,
  isViewingHistory,
  displayTreatments,
  fetchTimeline,
  fetchOdontogramAtDate,
  returnToCurrentView,
  resetAll
} = useOdontogram()

const treatmentPlansApi = useTreatmentPlans()
const { treatments: catalogTreatments } = useTreatmentCatalog()

// ============================================================================
// State
// ============================================================================

const dentitionMode = ref<'permanent' | 'deciduous'>((props.initialTooth ?? 0) > 50 ? 'deciduous' : 'permanent')
const numberPicker = ref(false)
function selectByNumber(number: number) {
  numberPicker.value = false
  nextTick(() => handleToothClick(number))
}

watch(dentitionMode, () => {
  cancelClickToApplyMode()
  emit('toothSelected', null)
}, { flush: 'sync' })
const selectedTooth = ref<number | null>(null)
const showSurfaceSelector = ref(false)
const showProcedurePicker = ref(false)
const planDiagnosis = ref<PlanDiagnosis | null>(null)
const planSaveFailed = ref(false)
const selectedArch = ref<Arch | null>(null)
const focusedDiagnosis = ref<string | null>(null)
const hoveredTooth = ref<number | null>(null)
const internalHighlightedTeeth = ref<number[]>([])
/** Arch currently under hover from the globals strip — paints a subtle halo. */
const hoveredArch = ref<'upper' | 'lower' | null>(null)

function handleGlobalHover(id: string | null) {
  emit('globalHover', id)
}
function handleArchHover(arch: 'upper' | 'lower' | null) {
  hoveredArch.value = arch
  emit('archHover', arch)
}

// Merge internal highlighted teeth with prop (for hover linking).
// Multi-tooth selection has its own dedicated style via `multi-selected-teeth`.
const highlightedTeeth = computed(() => [
  ...internalHighlightedTeeth.value,
  ...props.highlightedTeethProp
])

// Click-to-apply mode. Stores the clinical_type (e.g. 'crown', 'bridge') and/or
// catalog item selected via the TreatmentBar. Catalog-item selection is tracked
// separately in `selectedCatalogItemId`.
const selectedTreatmentType = ref<string | null>(null)
const selectedCatalogItemId = ref<string | null>(null)
const selectedTreatmentStatus = ref<TreatmentStatus>('existing')
const isSavingTreatment = ref(false)

// Multi-tooth selection (bridges, splints, multiple veneers/crowns)
const multiToothSelection = ref<{ teeth: number[], anchor: number | null }>({ teeth: [], anchor: null })
const showMultiToothConfirm = ref(false)

// Undo stack (single entry per Treatment, whether single- or multi-tooth).
interface ChartAction {
  treatmentId: string
  itemId?: string
  planId?: string
}
const undoStack = ref<ChartAction[]>([])

// History section
const historyData = ref<OdontogramHistoryEntry[]>([])
const historyLoading = ref(false)
let historyRequestSequence = 0
let patientMutationSequence = 0

// Treatment editing (per-tooth view — edit modal operates on single-tooth context).
const showTreatmentEditModal = ref(false)
const editingTreatment = ref<ToothTreatmentView | null>(null)

// Always show dual view
const showLateral = true

// ============================================================================
// Computed
// ============================================================================

const chartTeeth = computed(() => props.snapshot?.teeth ?? displayTeeth.value)
const chartTreatments = computed(() => props.snapshot?.treatments ?? displayTreatments.value)
const isReadonly = computed(() => !!props.snapshot || props.readonly || props.mode === 'view-only' || isViewingHistory.value)
const loadError = computed(() => error.value || treatmentsError.value)
const isPlanningMode = computed(() => props.mode === 'planning')
const isDiagnosisMode = computed(() => props.mode === 'diagnosis')
const { can } = usePermissions()
const canCorrectDiagnosis = computed(() => !isReadonly.value && can(PERMISSIONS.odontogram.treatmentsWrite))
const selectedDiagnoses = computed(() => showSurfaceSelector.value && isDiagnosisMode.value
  ? diagnosesForTooth(treatments.value, selectedTooth.value, focusedDiagnosis.value)
  : []
)

// Map OdontogramChart mode to TreatmentBar mode
const treatmentBarMode = computed(() => {
  if (props.mode === 'diagnosis') return 'diagnosis'
  if (props.mode === 'planning') return 'planning'
  return 'full'
})
const isClickToApplyMode = computed(() => selectedTreatmentType.value !== null)

const multiToothConfig = computed(() => {
  if (!selectedTreatmentType.value) return null
  return getMultiToothConfig(selectedTreatmentType.value as string)
})

const isMultiToothMode = computed(() => multiToothConfig.value !== null)
const selectedItem = computed(() => catalogTreatments.value.find(item => item.id === selectedCatalogItemId.value))
const globalScope = computed(() => {
  const scope = selectedItem.value?.treatment_scope
  return isPlanningMode.value && (scope === 'global_arch' || scope === 'global_mouth') ? scope : null
})
const requiresSurfaces = computed(() => !!selectedTreatmentType.value
  && (isSurfaceTreatment(selectedTreatmentType.value) || !!selectedItem.value?.requires_surfaces))
const selectedProcedureName = computed(() => {
  const item = selectedItem.value
  if (item) return item.names[locale.value] || item.names.en || item.names.es || item.internal_code
  if (multiToothConfig.value) return t(multiToothConfig.value.labelKey)
  return selectedTreatmentType.value ? t(`odontogram.treatments.types.${selectedTreatmentType.value}`, selectedTreatmentType.value) : ''
})
const procedureNeedsNextStep = computed(() => !globalScope.value
  && (selectedTooth.value === null || requiresSurfaces.value || isMultiToothMode.value))
const procedureContext = computed(() => {
  const target = globalScope.value
    ? t('odontogram.globals.category')
    : !planDiagnosis.value && selectedTooth.value ? `${t('odontogram.tooth')} ${selectedTooth.value}` : null
  return [props.planTitle, planDiagnosis.value?.label, target].filter(Boolean).join(' · ')
})
const selectionHint = computed(() => {
  const multi = multiToothConfig.value
  if (multi) return t(multi.selectionMode === 'range' ? 'odontogram.multiTooth.hints.range' : 'odontogram.multiTooth.hints.free')
  return t('odontogram.instructions.clickTooth')
})
watch(selectedCatalogItemId, () => {
  selectedArch.value = null
})
watch(() => props.mode, cancelClickToApplyMode)

const teethLayout = computed(() =>
  dentitionMode.value === 'permanent' ? PERMANENT_TEETH : DECIDUOUS_TEETH
)

const pendingTreatment = computed(() => {
  if (!selectedTreatmentType.value) return null
  // Multi-tooth keys (bridge, multiple_veneers...) are UI-only. Skip the single-tooth preview.
  if (isMultiToothMode.value) return null
  return {
    type: selectedTreatmentType.value as ClinicalType,
    status: selectedTreatmentStatus.value
  }
})

// ============================================================================
// Lifecycle
// ============================================================================

// The chart and sidebar share one result, including failures. A second
// independent query can arrive later and erase a just-recorded diagnosis.
watch([treatments, loadError, treatmentsLoading, loading], () => {
  if (!isDiagnosisMode.value) return
  const pending = treatmentsLoading.value || loading.value
  emit('chartData', pending || loadError.value ? null : treatments.value, !!loadError.value)
}, { deep: true })

async function loadAll(patientId: string) {
  if (props.snapshot) return
  await Promise.all([
    fetchOdontogram(patientId),
    fetchTreatments(patientId),
    props.mode === 'full' ? fetchTimeline(patientId) : undefined
  ])
}

onMounted(() => {
  window.addEventListener('keydown', handleKeydown)
  loadAll(props.patientId)
})

onUnmounted(() => {
  patientMutationSequence++
  undoStack.value = []
  window.removeEventListener('keydown', handleKeydown)
})

watch(() => props.patientId, async (newId) => {
  if (newId) {
    patientMutationSequence++
    isSavingTreatment.value = false
    resetAll()
    returnToCurrentView()
    cancelClickToApplyMode()
    undoStack.value = []
    showTreatmentEditModal.value = false
    editingTreatment.value = null
    showDeleteTreatmentConfirm.value = false
    pendingDeleteTreatmentId.value = null
    deletingTreatment.value = false
    historyData.value = []
    historyRequestSequence++
    historyLoading.value = false
    await loadAll(newId)
  }
})

watch(() => props.planId, () => {
  patientMutationSequence++
  undoStack.value = []
  isSavingTreatment.value = false
  cancelClickToApplyMode()
})

// Emit tooth hover for parent hover linking
watch(hoveredTooth, (toothNumber) => {
  emit('toothHover', toothNumber)
})

// ============================================================================
// Tooth Data Helpers
// ============================================================================

function getToothData(toothNumber: number) {
  const record = chartTeeth.value.find(tooth => tooth.tooth_number === toothNumber)
  return {
    generalCondition: record?.general_condition || 'healthy',
    isDisplaced: record?.is_displaced ?? false,
    isRotated: record?.is_rotated ?? false
  }
}

/** Return per-tooth views for a given tooth number, honoring statusFilter. */
function getFilteredTreatments(toothNumber: number): ToothTreatmentView[] {
  const views = viewsForTooth(chartTreatments.value, toothNumber)
  if (!props.statusFilter?.length) return views
  return views.filter(v => props.statusFilter?.includes(v.status))
}

/** Treatment id shared by all teeth of a multi-tooth treatment (used for connectors). */
function getToothGroupId(toothNumber: number): string | null {
  const list = getFilteredTreatments(toothNumber)
  const multi = list.find(v => v.is_multi)
  return multi?.treatment_id ?? null
}

function getToothGroupStatus(toothNumber: number): TreatmentStatus | null {
  const list = getFilteredTreatments(toothNumber)
  const multi = list.find(v => v.is_multi)
  return multi?.status ?? null
}

function getToothGroupType(toothNumber: number): string | null {
  const list = getFilteredTreatments(toothNumber)
  const multi = list.find(v => v.is_multi)
  return multi?.clinical_type ?? null
}

/** If the bridge crosses the midline (e.g. 12-11-21-22), both teeth belong
 *  to the same group and the connector sits in the quadrant divider slot. */
function midlineBridgeStatus(leftTooth: number, rightTooth: number): 'existing' | 'planned' | null {
  const leftId = getToothGroupId(leftTooth)
  const rightId = getToothGroupId(rightTooth)
  if (!leftId || leftId !== rightId) return null
  if (getToothGroupType(leftTooth) !== 'bridge') return null
  const status = getToothGroupStatus(leftTooth)
  if (status !== 'existing' && status !== 'planned') return null
  return status
}

const upperMidlineBridgeStatus = computed<'existing' | 'planned' | null>(() => {
  const right = teethLayout.value.upperRight
  const left = teethLayout.value.upperLeft
  const r = right[right.length - 1]
  const l = left[0]
  if (r === undefined || l === undefined) return null
  return midlineBridgeStatus(r, l)
})

const lowerMidlineBridgeStatus = computed<'existing' | 'planned' | null>(() => {
  const right = teethLayout.value.lowerRight
  const left = teethLayout.value.lowerLeft
  const r = right[right.length - 1]
  const l = left[0]
  if (r === undefined || l === undefined) return null
  return midlineBridgeStatus(r, l)
})

// ============================================================================
// Keyboard Shortcuts
// ============================================================================

function handleKeydown(e: KeyboardEvent) {
  if (isReadonly.value || isSavingTreatment.value || e.defaultPrevented || e.repeat) return
  if (e.target instanceof Element && e.target.closest('input, textarea, select, [contenteditable], [role="dialog"], [role="menu"], [role="combobox"]')) return
  if (document.querySelector('[role="dialog"][data-state="open"]')) return

  if (e.key === 'Escape') {
    if (!isPlanningMode.value && isMultiToothMode.value && multiToothSelection.value.teeth.length > 0) {
      resetMultiToothSelection()
      return
    }
    cancelClickToApplyMode()
    return
  }

  if (e.key === 'Enter' && isMultiToothMode.value) {
    // When the confirm popup is open it owns the confirm action (including
    // per-tooth role toggles for bridges); let it handle Enter natively.
    if (!showMultiToothConfirm.value) {
      requestMultiToothConfirm()
    }
    return
  }

  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key === 'z' && undoStack.value.length) {
    e.preventDefault()
    handleUndo()
    return
  }
  if (e.ctrlKey || e.metaKey || e.altKey || isDiagnosisMode.value) return
  if (isPlanningMode.value) {
    // Keep plan status fixed and route shortcuts through the catalog picker.
    if (TREATMENT_SHORTCUTS[e.key]) openProcedurePicker()
    return
  }

  if (e.key.toLowerCase() === 'p') {
    selectedTreatmentStatus.value = 'planned'
    return
  }

  if (e.key.toLowerCase() === 'e') {
    selectedTreatmentStatus.value = 'existing'
    return
  }

  const shortcut = TREATMENT_SHORTCUTS[e.key]
  if (shortcut && !isReadonly.value) {
    handleTreatmentSelected(shortcut)
  }
}

// ============================================================================
// Click-to-Apply Mode
// ============================================================================

function handleSurfaceClick(toothNumber: number, surface: Surface) {
  if (isReadonly.value || isSavingTreatment.value) return
  if (isDiagnosisMode.value || isPlanningMode.value) {
    handleToothClick(toothNumber)
    return
  }
  if (!isClickToApplyMode.value) {
    selectedTooth.value = toothNumber
    return
  }

  // In multi-tooth mode, surface clicks collapse to tooth-level selection.
  if (isMultiToothMode.value) {
    handleMultiToothClick(toothNumber)
    return
  }

  if (isSurfaceTreatment(selectedTreatmentType.value!)) {
    selectedTooth.value = toothNumber
    void applyTreatment(toothNumber, [surface])
  } else {
    selectedTooth.value = toothNumber
    void applyTreatment(toothNumber)
  }
}

function handleToothClick(toothNumber: number) {
  if (isReadonly.value || isSavingTreatment.value) return
  selectedTooth.value = toothNumber
  if (isDiagnosisMode.value) {
    emit('toothSelected', toothNumber)
    focusedDiagnosis.value = null
    selectedTreatmentType.value = null
    selectedCatalogItemId.value = null
    showSurfaceSelector.value = true
    return
  }
  if (!isClickToApplyMode.value) {
    if (isPlanningMode.value) openProcedurePicker(toothNumber)
    return
  }

  if (isMultiToothMode.value) {
    handleMultiToothClick(toothNumber)
    return
  }

  if (requiresSurfaces.value) {
    selectedTooth.value = toothNumber
    showSurfaceSelector.value = true
  } else {
    void applyTreatment(toothNumber)
  }
}

function clearSelectedTooth() {
  selectedTooth.value = null
}

function openProcedurePicker(tooth: number | null = null, diagnosis: PlanDiagnosis | null = null) {
  if (!isPlanningMode.value || !props.planId || isReadonly.value || isSavingTreatment.value
    || loading.value || treatmentsLoading.value || loadError.value) return
  cancelClickToApplyMode()
  // Switch dentition before setting the selection. A manual switch clears it.
  if (diagnosis && tooth !== null) dentitionMode.value = tooth > 50 ? 'deciduous' : 'permanent'
  planDiagnosis.value = diagnosis
  selectedTooth.value = tooth
  showProcedurePicker.value = true
}

function confirmProcedure() {
  if (!showProcedurePicker.value || !selectedTreatmentType.value || isReadonly.value || isSavingTreatment.value) return
  planSaveFailed.value = false
  if (globalScope.value) {
    if (globalScope.value === 'global_arch' && !selectedArch.value) return
    void applyTreatment(null)
    return
  }
  // Keep the chooser open on a failed single-tooth save. Other procedures
  // continue on the chart or in the surface selection dialog.
  if (procedureNeedsNextStep.value) showProcedurePicker.value = false
  handleTreatmentSelected(selectedTreatmentType.value)
}

function cancelSelectionStep() {
  if (isPlanningMode.value) cancelClickToApplyMode()
  else clearSelectedTooth()
}

function cancelMultiTooth() {
  if (isPlanningMode.value) cancelClickToApplyMode()
  else resetMultiToothSelection()
}

/** Selecting a treatment after a tooth starts the same flow as treatment-first. */
function handleTreatmentSelected(type: string) {
  selectedTreatmentType.value = type
  if (isReadonly.value || selectedTooth.value === null) return

  const toothNumber = selectedTooth.value
  if (isMultiToothMode.value) {
    multiToothSelection.value = { teeth: [toothNumber], anchor: toothNumber }
    selectedTooth.value = null
    return
  }
  if (requiresSurfaces.value) {
    showSurfaceSelector.value = true
    return
  }
  void applyTreatment(toothNumber)
}

// ============================================================================
// Multi-tooth Selection
// ============================================================================

function handleMultiToothClick(toothNumber: number) {
  const cfg = multiToothConfig.value
  if (!cfg) return

  if (cfg.selectionMode === 'range') {
    if (multiToothSelection.value.anchor === null) {
      multiToothSelection.value = { teeth: [toothNumber], anchor: toothNumber }
      return
    }

    try {
      const range = calculateToothRange(multiToothSelection.value.anchor, toothNumber)
      if (range.length < cfg.minTeeth) {
        toast.add({
          title: t('odontogram.multiTooth.errors.tooFew', { n: cfg.minTeeth }),
          color: 'warning'
        })
        return
      }
      if (range.length > cfg.maxTeeth) {
        toast.add({
          title: t('odontogram.multiTooth.errors.tooMany', { n: cfg.maxTeeth }),
          color: 'warning'
        })
        return
      }
      multiToothSelection.value.teeth = range
      showMultiToothConfirm.value = true
    } catch {
      toast.add({
        title: t('odontogram.multiTooth.errors.sameArchRequired'),
        color: 'warning'
      })
    }
    return
  }

  // free selection mode
  const existing = multiToothSelection.value.teeth
  const idx = existing.indexOf(toothNumber)
  if (idx === -1) {
    const candidate = [...existing, toothNumber]
    if (cfg.requiresSameArch && !isSameArch(candidate)) {
      toast.add({
        title: t('odontogram.multiTooth.errors.sameArchRequired'),
        color: 'warning'
      })
      return
    }
    if (candidate.length > cfg.maxTeeth) {
      toast.add({
        title: t('odontogram.multiTooth.errors.tooMany', { n: cfg.maxTeeth }),
        color: 'warning'
      })
      return
    }
    multiToothSelection.value = { ...multiToothSelection.value, teeth: candidate }
  } else {
    multiToothSelection.value = {
      ...multiToothSelection.value,
      teeth: existing.filter(t => t !== toothNumber)
    }
  }
}

function canConfirmFreeSelection(): boolean {
  const cfg = multiToothConfig.value
  if (!cfg || cfg.selectionMode !== 'free') return false
  return multiToothSelection.value.teeth.length >= cfg.minTeeth
}

function requestMultiToothConfirm() {
  if (canConfirmFreeSelection()) {
    showMultiToothConfirm.value = true
  }
}

// A bottom toast can cover the retry button on small screens. Keep an error
// inside the active confirmation dialog, or use the regular toast on the chart.
async function savePlannedProcedure(planId: string, payload: TreatmentCreate) {
  const revision = patientMutationSequence
  const inDialog = showProcedurePicker.value || showSurfaceSelector.value || showMultiToothConfirm.value
  planSaveFailed.value = false
  const item = await treatmentPlansApi.addItem(planId, { create_treatment: payload }, { errorToast: !inDialog })
  if (!item && inDialog && revision === patientMutationSequence && !isReadonly.value) {
    planSaveFailed.value = true
  }
  return item
}

async function confirmMultiToothSelection(
  teethRoles: Array<{ tooth_number: number, role: 'pillar' | 'pontic' }> | null = null
) {
  if (isReadonly.value || isSavingTreatment.value) return
  const operationSequence = patientMutationSequence
  const patientId = props.patientId
  const planId = props.planId
  const cfg = multiToothConfig.value
  if (!cfg) return
  const sortedTeeth = [...multiToothSelection.value.teeth].sort((a, b) => a - b)

  let status: TreatmentStatus = selectedTreatmentStatus.value
  if (isDiagnosisMode.value) status = 'existing'
  else if (isPlanningMode.value) status = 'planned'

  const payload: TreatmentCreate = {
    scope: 'multi_tooth',
    status
  }
  if (cfg.mode === 'bridge' && teethRoles && teethRoles.length > 0) {
    payload.teeth = teethRoles
  } else {
    payload.tooth_numbers = sortedTeeth
  }
  if (cfg.mode === 'uniform') {
    payload.clinical_type = cfg.key as ClinicalType
  } else {
    payload.clinical_type = 'bridge'
  }
  if (selectedCatalogItemId.value) {
    payload.catalog_item_id = selectedCatalogItemId.value
  }

  isSavingTreatment.value = true
  try {
    let created: Treatment | undefined
    let treatmentId: string
    let itemId: string | undefined
    if (isPlanningMode.value && planId) {
      const item = await savePlannedProcedure(planId, payload)
      if (!item) return
      if (operationSequence !== patientMutationSequence || patientId !== props.patientId || planId !== props.planId) return
      itemId = item.id
      treatmentId = item.treatment_id
      await fetchTreatments(patientId)
      if (operationSequence !== patientMutationSequence || patientId !== props.patientId || planId !== props.planId) return
      created = treatments.value.find(treatment => treatment.id === treatmentId)
    } else {
      const result = await createTreatment(patientId, payload)
      if (!result) return
      if (operationSequence !== patientMutationSequence || patientId !== props.patientId || planId !== props.planId) return
      created = result
      treatmentId = result.id
    }

    undoStack.value.push({ treatmentId, itemId, planId })
    resetMultiToothSelection()
    planDiagnosis.value = null
    if (created) emit('treatmentAdd', created)
    emit('treatmentsChanged')
    selectedTooth.value = null
    selectedTreatmentType.value = null
    selectedCatalogItemId.value = null
    toast.add({
      title: t('odontogram.treatments.treatmentAdded'),
      color: 'success',
      actions: [{ label: t('common.undo'), onClick: () => handleUndo(treatmentId) }]
    })
  } finally {
    if (operationSequence === patientMutationSequence) isSavingTreatment.value = false
  }
}

function resetMultiToothSelection() {
  multiToothSelection.value = { teeth: [], anchor: null }
  showMultiToothConfirm.value = false
}

function handleToothContextMenu(toothNumber: number, event: MouseEvent) {
  if (isReadonly.value) return
  event.preventDefault()
  // Context menu could be implemented here if needed
}

async function applyTreatment(toothNumber: number | null, surfaces?: Surface[]): Promise<boolean> {
  if (isReadonly.value || isSavingTreatment.value || (!selectedTreatmentType.value && !selectedCatalogItemId.value)) return false
  if (isPlanningMode.value && !props.planId) return false
  if (toothNumber === null && !globalScope.value) return false
  const operationSequence = patientMutationSequence
  const patientId = props.patientId
  const planId = props.planId

  let status: TreatmentStatus = selectedTreatmentStatus.value
  if (isDiagnosisMode.value) status = 'existing'
  else if (isPlanningMode.value) status = 'planned'

  const payload: TreatmentCreate = { status, scope: globalScope.value ?? 'tooth' }
  if (toothNumber !== null) payload.tooth_numbers = [toothNumber]
  if (globalScope.value === 'global_arch' && selectedArch.value) payload.arch = selectedArch.value
  if (selectedCatalogItemId.value) {
    payload.catalog_item_id = selectedCatalogItemId.value
  }
  if (selectedTreatmentType.value && !globalScope.value) {
    payload.clinical_type = selectedTreatmentType.value as ClinicalType
  }
  if (surfaces?.length) payload.surfaces = surfaces

  isSavingTreatment.value = true
  try {
    let treatment: Treatment | undefined
    let treatmentId: string
    let itemId: string | undefined
    let clinicalType = selectedTreatmentType.value || 'other'
    if (isPlanningMode.value && planId) {
      const item = await savePlannedProcedure(planId, payload)
      if (!item) return false
      if (operationSequence !== patientMutationSequence || patientId !== props.patientId || planId !== props.planId) return false
      itemId = item.id
      treatmentId = item.treatment_id
      await fetchTreatments(patientId)
      if (operationSequence !== patientMutationSequence || patientId !== props.patientId || planId !== props.planId) return false
      treatment = treatments.value.find(row => row.id === treatmentId)
      clinicalType = treatment?.clinical_type || clinicalType
    } else {
      const created = await createTreatment(patientId, payload)
      if (!created) return false
      if (operationSequence !== patientMutationSequence || patientId !== props.patientId || planId !== props.planId) return false
      treatment = created
      treatmentId = created.id
      clinicalType = created.clinical_type
    }

    undoStack.value.push({ treatmentId, itemId, planId })
    toast.add({
      title: toothNumber === null
        ? t('odontogram.globals.applied', { name: selectedProcedureName.value })
        : `${t(`odontogram.treatments.types.${clinicalType}`, clinicalType)} - ${t('odontogram.tooth')} ${toothNumber}`,
      description: t('odontogram.treatments.treatmentAdded'),
      color: 'success',
      actions: [{ label: t('common.undo'), onClick: () => handleUndo(treatmentId) }]
    })
    if (treatment) emit('treatmentAdd', treatment)
    emit('treatmentsChanged')
    if (isDiagnosisMode.value && toothNumber !== null && selectedCatalogItemId.value) {
      const diagnosis = catalogTreatments.value.find(item => item.id === selectedCatalogItemId.value)
      if (diagnosis?.recommended_treatment_id) {
        emit('treatmentRecommendation', {
          catalogItemId: diagnosis.recommended_treatment_id,
          diagnosisName: diagnosis.names[locale.value] || diagnosis.names.ru || diagnosis.names.en || diagnosis.internal_code,
          toothNumber
        })
      }
    }
    cancelClickToApplyMode()
    return true
  } finally {
    if (operationSequence === patientMutationSequence) isSavingTreatment.value = false
  }
}

async function handleSurfaceConfirm(surfaces: Surface[]) {
  if (selectedTooth.value && (surfaces.length || isDiagnosisMode.value)) {
    const applied = await applyTreatment(selectedTooth.value, surfaces)
    if (applied) selectedTooth.value = null
  }
}

async function handleUndo(treatmentId?: string) {
  if (isReadonly.value || isSavingTreatment.value) return
  const index = treatmentId
    ? undoStack.value.findIndex(action => action.treatmentId === treatmentId)
    : undoStack.value.length - 1
  const action = undoStack.value[index]
  if (!action) return
  const revision = patientMutationSequence
  isSavingTreatment.value = true
  try {
    // Plan items have their own lifecycle. Removing the orphaned treatment
    // is the plan service's responsibility.
    const deleted = action.planId && action.itemId
      ? await treatmentPlansApi.removeItem(action.planId, action.itemId)
      : await deleteTreatment(action.treatmentId)
    if (!deleted || revision !== patientMutationSequence) return
    undoStack.value.splice(index, 1)
    if (action.itemId) await fetchTreatments(props.patientId)
    if (revision !== patientMutationSequence) return
    emit('treatmentsChanged')
    toast.add({ title: t('common.undone'), color: 'neutral' })
  } finally {
    if (revision === patientMutationSequence) isSavingTreatment.value = false
  }
}

function cancelClickToApplyMode() {
  showProcedurePicker.value = false
  planDiagnosis.value = null
  planSaveFailed.value = false
  selectedArch.value = null
  selectedTreatmentType.value = null
  selectedCatalogItemId.value = null
  selectedTooth.value = null
  showSurfaceSelector.value = false
  hoveredTooth.value = null
  resetMultiToothSelection()
}

// Global treatments are created inside TreatmentBar using its own useTreatments()
// instance, so the chart's local treatments[] doesn't see them — refetch so the
// globals strip and any parent listeners stay in sync.
async function handleGlobalTreatmentApplied(treatmentId: string) {
  const patientId = props.patientId
  await fetchTreatments(patientId)
  if (patientId !== props.patientId) return
  const treatment = treatments.value.find(row => row.id === treatmentId)
  if (treatment) emit('treatmentAdd', treatment)
  selectedTooth.value = null
  selectedTreatmentType.value = null
  selectedCatalogItemId.value = null
  emit('treatmentsChanged')
}

// ============================================================================
// Treatment Editing
// ============================================================================

function openDiagnosis(row: Treatment, tooth: number | null) {
  if (!isDiagnosisMode.value || isSavingTreatment.value || !diagnosesForTooth(treatments.value, tooth, row.id).length) return
  focusedDiagnosis.value = row.id
  selectedTooth.value = tooth
  selectedTreatmentType.value = null
  selectedCatalogItemId.value = null
  emit('toothSelected', tooth)
  showSurfaceSelector.value = true
}

async function correctDiagnosis(id: string, changes?: TreatmentUpdate) {
  if (!canCorrectDiagnosis.value || isSavingTreatment.value || !showSurfaceSelector.value) return
  const row = selectedDiagnoses.value.find(item => item.id === id)
  if (!row || !correctableDiagnosis(row)) return
  const revision = patientMutationSequence
  isSavingTreatment.value = true
  try {
    const ok = changes ? await updateTreatment(id, changes) : await deleteTreatment(id)
    if (!ok || revision !== patientMutationSequence) return
    undoStack.value = undoStack.value.filter(item => item.treatmentId !== id)
    selectedTooth.value = null
    selectedTreatmentType.value = null
    selectedCatalogItemId.value = null
    focusedDiagnosis.value = null
    showSurfaceSelector.value = false
    historyData.value = []
    emit('treatmentsChanged')
    // Changing an anatomical condition can alter the underlying tooth record.
    await fetchOdontogram(props.patientId)
  } finally {
    if (revision === patientMutationSequence) isSavingTreatment.value = false
  }
}

function handleEditTreatment(treatment: ToothTreatmentView) {
  editingTreatment.value = treatment
  showTreatmentEditModal.value = true
}

async function handleTreatmentUpdate(
  treatmentId: string,
  data: { status?: TreatmentStatus, notes?: string, surfaces?: Surface[] }
) {
  // useTreatments toasts on failure and returns null — keep the modal
  // open with the user's edits so nothing is lost and a retry works.
  const updated = await updateTreatment(treatmentId, data)
  if (!updated) return
  emit('treatmentsChanged')
  showTreatmentEditModal.value = false
  editingTreatment.value = null
}

// Deleting a treatment is destructive and has no undo endpoint — the
// edit modal's delete button opens a confirmation first (issue #101).
const showDeleteTreatmentConfirm = ref(false)
const suspendToothTooltips = computed(() =>
  showSurfaceSelector.value
  || showProcedurePicker.value
  || showTreatmentEditModal.value
  || showDeleteTreatmentConfirm.value
  || showMultiToothConfirm.value
)
const deletingTreatment = ref(false)
const pendingDeleteTreatmentId = ref<string | null>(null)

const deleteTreatmentLabel = computed(() => {
  const tr = editingTreatment.value
  if (!tr) return ''
  return t(`odontogram.treatments.types.${tr.clinical_type}`, tr.clinical_type)
})

function handleTreatmentDelete(treatmentId: string) {
  pendingDeleteTreatmentId.value = treatmentId
  showDeleteTreatmentConfirm.value = true
}

async function confirmTreatmentDelete() {
  if (!pendingDeleteTreatmentId.value || deletingTreatment.value || isReadonly.value) return
  deletingTreatment.value = true
  try {
    // deleteTreatment toasts on failure and returns false — keep the edit
    // modal open so a retry works; only tear down on success.
    const id = pendingDeleteTreatmentId.value
    const ok = await deleteTreatment(id)
    if (ok) undoStack.value = undoStack.value.filter(action => action.treatmentId !== id)
    showDeleteTreatmentConfirm.value = false
    pendingDeleteTreatmentId.value = null
    if (!ok) return
    emit('treatmentsChanged')
    showTreatmentEditModal.value = false
    editingTreatment.value = null
  } finally {
    deletingTreatment.value = false
  }
}

async function handleTreatmentPerform(treatmentId: string) {
  // Same contract: performTreatment toasts on failure and returns null —
  // keep the modal open instead of closing over a failed mutation.
  const updated = await performTreatment(treatmentId)
  if (!updated) return
  emit('treatmentPerform', treatmentId)
  emit('treatmentsChanged')
  showTreatmentEditModal.value = false
  editingTreatment.value = null
}

// ============================================================================
// Timeline & History
// ============================================================================

async function handleTimelineDateChange(date: string | null) {
  if (date === null) {
    returnToCurrentView()
  } else {
    await fetchOdontogramAtDate(props.patientId, date)
  }
}

async function onHistoryExpanded(expanded: boolean) {
  if (expanded && !historyData.value.length) {
    const requestId = ++historyRequestSequence
    const patientId = props.patientId
    historyLoading.value = true
    try {
      const response = await fetchPatientHistory(patientId)
      if (requestId === historyRequestSequence && patientId === props.patientId && response) {
        historyData.value = response.data
      }
    } finally {
      if (requestId === historyRequestSequence) historyLoading.value = false
    }
  }
}

// Exposed so parents (PlanDetailView) can refresh the local treatments cache
// after mutations they own (remove item, complete item).
defineExpose({
  openDiagnosis,
  refetchTreatments: () => fetchTreatments(props.patientId)
})
</script>

<template>
  <div class="odontogram-chart">
    <!-- Header -->
    <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
      <div class="flex min-w-0 flex-wrap items-center gap-2">
        <h3 class="text-base font-semibold text-default">
          {{ t('odontogram.title') }}
        </h3>
        <UBadge
          v-if="isReadonly"
          color="neutral"
          variant="subtle"
          icon="i-lucide-eye"
        >
          {{ t('odontogram.readOnly') }}
        </UBadge>
        <UPopover
          v-else
          v-model:open="numberPicker"
          :content="{ align: 'start' }"
        >
          <UButton
            color="primary"
            variant="soft"
            icon="i-lucide-hash"
            trailing-icon="i-lucide-chevron-down"
            :disabled="loading || treatmentsLoading || !!loadError || isSavingTreatment"
            class="min-h-11"
          >
            {{ t('odontogram.tooth') }}
          </UButton>
          <template #content>
            <div
              class="max-h-[65vh] w-96 max-w-[94vw] overflow-y-auto p-3"
              dir="ltr"
            >
              <div
                v-for="row in ['upper', 'lower'] as const"
                :key="row"
                class="space-y-1 py-1"
              >
                <p class="text-caption font-medium text-muted">
                  {{ t('odontogram.quadrants.' + row) }}
                </p>
                <div
                  v-for="group in [teethLayout[row === 'upper' ? 'upperRight' : 'lowerRight'], teethLayout[row === 'upper' ? 'upperLeft' : 'lowerLeft']]"
                  :key="group[0]"
                  class="grid gap-1"
                  :class="group.length === 8 ? 'grid-cols-8' : 'grid-cols-5'"
                >
                  <button
                    v-for="n in group"
                    :key="n"
                    type="button"
                    class="min-h-11 rounded-lg bg-surface-muted text-sm font-semibold tabular-nums hover:bg-primary/15 focus-visible:outline-2 focus-visible:outline-primary"
                    :aria-label="t('odontogram.tooth') + ' ' + n"
                    @click="selectByNumber(n)"
                  >
                    {{ n }}
                  </button>
                </div>
              </div>
            </div>
          </template>
        </UPopover>
        <UButton
          v-if="isPlanningMode && !isReadonly && planId"
          icon="i-lucide-plus"
          class="min-h-11"
          :disabled="loading || treatmentsLoading || !!loadError || isSavingTreatment"
          data-testid="open-plan-procedures"
          @click="openProcedurePicker()"
        >
          {{ t('odontogram.treatments.addTreatment') }}
        </UButton>
      </div>

      <!-- Dentition toggle -->
      <SegmentedControl
        :model-value="dentitionMode"
        :options="[
          { value: 'permanent', label: t('odontogram.dentition.permanent') },
          { value: 'deciduous', label: t('odontogram.dentition.deciduous') }
        ]"
        @update:model-value="(v) => (dentitionMode = v as 'permanent' | 'deciduous')"
      />
    </div>

    <!-- Timeline Slider (only in standalone 'full' mode; HistoryMode renders its own) -->
    <TimelineSlider
      v-if="mode === 'full' && timelineDates.length > 1"
      :dates="timelineDates"
      :current-date="viewingDate"
      :disabled="timelineLoading"
      class="mb-4"
      @update:current-date="handleTimelineDateChange"
    />

    <!-- Loading -->
    <div
      v-if="loading || treatmentsLoading || timelineLoading"
      class="flex items-center justify-center py-16"
    >
      <UIcon
        name="i-lucide-loader-2"
        class="w-8 h-8 animate-spin text-subtle"
      />
    </div>

    <!-- Load error — never fall through to a fabricated healthy mouth. -->
    <UAlert
      v-else-if="loadError"
      icon="i-lucide-triangle-alert"
      color="error"
      variant="subtle"
      :title="t('odontogram.messages.loadError')"
      :actions="[{
        label: t('common.retry'),
        color: 'error',
        variant: 'soft',
        onClick: () => loadAll(props.patientId)
      }]"
    />

    <!-- Chart -->
    <div
      v-else
      class="flex flex-col gap-4"
    >
      <UAlert
        v-if="isPlanningMode && isClickToApplyMode && !suspendToothTooltips && !isSavingTreatment"
        icon="i-lucide-mouse-pointer-click"
        color="primary"
        variant="subtle"
        :title="selectedProcedureName"
        :description="selectionHint"
        :actions="[{
          label: t('common.cancel'),
          color: 'neutral',
          variant: 'outline',
          onClick: cancelClickToApplyMode
        }]"
        data-testid="plan-select-teeth"
        role="status"
      />
      <UAlert
        v-else-if="selectedTooth !== null && !isClickToApplyMode && mode === 'full'"
        icon="i-lucide-scan"
        color="primary"
        variant="subtle"
        :title="`${t('odontogram.tooth')} ${selectedTooth}`"
        :description="t('odontogram.instructions.selectTreatment')"
        :actions="[{
          label: t('common.cancel'),
          color: 'neutral',
          variant: 'ghost',
          onClick: clearSelectedTooth
        }]"
        role="status"
      />

      <div
        class="odontogram-wrapper"
        dir="ltr"
      >
        <div
          class="odontogram-grid bg-surface rounded-lg border border-default p-4 pb-10"
          :class="{ 'cursor-crosshair': isClickToApplyMode }"
        >
          <!-- Upper arch -->
          <div
            class="mb-6 arch-container"
            :class="{ 'arch-halo': hoveredArch === 'upper' }"
          >
            <div class="text-caption text-subtle text-center mb-2">
              {{ t('odontogram.quadrants.upper') }}
            </div>
            <div class="flex justify-center gap-1 relative">
              <div
                v-if="upperMidlineBridgeStatus"
                class="midline-bridge upper"
                :class="'status-' + upperMidlineBridgeStatus"
              />
              <ToothQuadrant
                :teeth="teethLayout.upperRight"
                :get-tooth-data="getToothData"
                :get-treatments="getFilteredTreatments"
                :readonly="isReadonly || isSavingTreatment"
                :selected-tooth="selectedTooth"
                :show-lateral="showLateral"
                :hovered-tooth="hoveredTooth"
                :highlighted-teeth="highlightedTeeth"
                :pending-treatment="pendingTreatment"
                :get-group-id="getToothGroupId"
                :get-group-status="getToothGroupStatus"
                :get-group-type="getToothGroupType"
                :multi-selected-teeth="multiToothSelection.teeth"
                :suspend-tooltips="suspendToothTooltips"
                @surface-click="handleSurfaceClick"
                @tooth-click="handleToothClick"
                @tooth-context-menu="handleToothContextMenu"
                @tooth-hover="hoveredTooth = $event"
                @edit-treatment="handleEditTreatment"
              />

              <div class="w-px bg-surface-sunken  mx-2" />

              <ToothQuadrant
                :teeth="teethLayout.upperLeft"
                :get-tooth-data="getToothData"
                :get-treatments="getFilteredTreatments"
                :readonly="isReadonly || isSavingTreatment"
                :selected-tooth="selectedTooth"
                :show-lateral="showLateral"
                :hovered-tooth="hoveredTooth"
                :highlighted-teeth="highlightedTeeth"
                :pending-treatment="pendingTreatment"
                :get-group-id="getToothGroupId"
                :get-group-status="getToothGroupStatus"
                :get-group-type="getToothGroupType"
                :multi-selected-teeth="multiToothSelection.teeth"
                :suspend-tooltips="suspendToothTooltips"
                @surface-click="handleSurfaceClick"
                @tooth-click="handleToothClick"
                @tooth-context-menu="handleToothContextMenu"
                @tooth-hover="hoveredTooth = $event"
                @edit-treatment="handleEditTreatment"
              />
            </div>
          </div>

          <div class="h-px bg-surface-sunken my-4" />

          <!-- Lower arch -->
          <div
            class="arch-container"
            :class="{ 'arch-halo': hoveredArch === 'lower' }"
          >
            <div class="flex justify-center gap-1 relative">
              <div
                v-if="lowerMidlineBridgeStatus"
                class="midline-bridge lower"
                :class="'status-' + lowerMidlineBridgeStatus"
              />
              <ToothQuadrant
                :teeth="teethLayout.lowerRight"
                :get-tooth-data="getToothData"
                :get-treatments="getFilteredTreatments"
                :readonly="isReadonly || isSavingTreatment"
                :selected-tooth="selectedTooth"
                :show-lateral="showLateral"
                :hovered-tooth="hoveredTooth"
                :highlighted-teeth="highlightedTeeth"
                :pending-treatment="pendingTreatment"
                :get-group-id="getToothGroupId"
                :get-group-status="getToothGroupStatus"
                :get-group-type="getToothGroupType"
                :multi-selected-teeth="multiToothSelection.teeth"
                :suspend-tooltips="suspendToothTooltips"
                @surface-click="handleSurfaceClick"
                @tooth-click="handleToothClick"
                @tooth-context-menu="handleToothContextMenu"
                @tooth-hover="hoveredTooth = $event"
                @edit-treatment="handleEditTreatment"
              />

              <div class="w-px bg-surface-sunken  mx-2" />

              <ToothQuadrant
                :teeth="teethLayout.lowerLeft"
                :get-tooth-data="getToothData"
                :get-treatments="getFilteredTreatments"
                :readonly="isReadonly || isSavingTreatment"
                :selected-tooth="selectedTooth"
                :show-lateral="showLateral"
                :hovered-tooth="hoveredTooth"
                :highlighted-teeth="highlightedTeeth"
                :pending-treatment="pendingTreatment"
                :get-group-id="getToothGroupId"
                :get-group-status="getToothGroupStatus"
                :get-group-type="getToothGroupType"
                :multi-selected-teeth="multiToothSelection.teeth"
                :suspend-tooltips="suspendToothTooltips"
                @surface-click="handleSurfaceClick"
                @tooth-click="handleToothClick"
                @tooth-context-menu="handleToothContextMenu"
                @tooth-hover="hoveredTooth = $event"
                @edit-treatment="handleEditTreatment"
              />
            </div>
            <div class="arch-label text-caption text-subtle text-center">
              {{ t('odontogram.quadrants.lower') }}
            </div>
          </div>
        </div>
      </div>

      <!-- Globals strip (boca completa / arcada) — sits between the chart and the
           treatment bar so the dentist sees active global treatments without
           scrolling. -->
      <GlobalTreatmentsStrip
        v-if="mode !== 'diagnosis'"
        :treatments="chartTreatments"
        :highlighted-ids="highlightedGlobalIds"
        @treatment-hover="handleGlobalHover"
        @arch-hover="handleArchHover"
      />

      <!-- Only the standalone chart has an inline procedure bar. -->
      <TreatmentBar
        v-if="!isReadonly && mode === 'full'"
        v-model:selected-treatment="selectedTreatmentType"
        v-model:selected-catalog-item-id="selectedCatalogItemId"
        :selected-status="selectedTreatmentStatus"
        :selected-plan-id="planId"
        :plan-context-title="planTitle"
        :patient-id="patientId"
        :mode="treatmentBarMode"
        :disabled="isReadonly || isSavingTreatment"
        @update:selected-status="selectedTreatmentStatus = $event"
        @treatment-select="handleTreatmentSelected"
        @treatment-applied="handleGlobalTreatmentApplied"
        @cancel="cancelClickToApplyMode"
      />

      <PlanDiagnosisStrip
        v-if="isPlanningMode && planId && !isReadonly"
        :treatments="treatments"
        :disabled="isSavingTreatment"
        @add="diagnosis => openProcedurePicker(diagnosis.toothNumber, diagnosis)"
      />

      <!-- Legend -->
      <OdontogramLegend />

      <!-- Treatment List (only in standalone 'full' mode; other modes' parents render their own) -->
      <TreatmentListSection
        v-if="mode === 'full'"
        :treatments="chartTreatments"
      />

      <!-- History (only in standalone 'full' mode) -->
      <ChangeHistorySection
        v-if="mode === 'full'"
        :history="historyData"
        :treatments="treatments"
        :loading="historyLoading"
        @update:expanded="onHistoryExpanded"
      />
    </div>

    <UModal
      v-if="isPlanningMode && !isReadonly"
      :open="showProcedurePicker"
      :dismissible="!isSavingTreatment"
      :close="!isSavingTreatment"
      :title="t('odontogram.instructions.selectTreatment')"
      :description="procedureContext"
      :ui="{ content: 'sm:max-w-2xl', footer: 'flex-col items-stretch p-3 sm:p-4' }"
      @update:open="open => { if (!open && !isSavingTreatment) cancelClickToApplyMode() }"
    >
      <template #body>
        <TreatmentBar
          v-model:selected-treatment="selectedTreatmentType"
          v-model:selected-catalog-item-id="selectedCatalogItemId"
          mode="planning"
          selected-status="planned"
          plan-picker
          :diagnosis-catalog-item-id="planDiagnosis?.catalogItemId"
          :disabled="isSavingTreatment"
        />
      </template>
      <template #footer>
        <p
          v-if="planSaveFailed"
          class="text-sm text-error"
          role="alert"
        >
          {{ t('errors.createFailed') }}
        </p>
        <div
          v-if="globalScope === 'global_arch'"
          class="flex flex-wrap gap-2"
        >
          <p class="basis-full text-sm font-medium">
            {{ t('odontogram.globals.archPickerTitle', { name: selectedProcedureName }) }}
          </p>
          <UButton
            v-for="arch in ['upper', 'lower'] as const"
            :key="arch"
            :variant="selectedArch === arch ? 'solid' : 'outline'"
            :aria-pressed="selectedArch === arch"
            :disabled="isSavingTreatment"
            @click="selectedArch = arch"
          >
            {{ t(arch === 'upper' ? 'odontogram.globals.upperArch' : 'odontogram.globals.lowerArch') }}
          </UButton>
        </div>
        <div class="flex flex-wrap gap-2 items-center justify-end">
          <span
            v-if="selectedTreatmentType && globalScope !== 'global_arch'"
            class="min-w-0 flex-1 basis-40 text-sm font-medium [overflow-wrap:anywhere]"
            role="status"
          >
            {{ selectedProcedureName }}
          </span>
          <UButton
            color="neutral"
            variant="ghost"
            :disabled="isSavingTreatment"
            data-testid="plan-procedure-cancel"
            @click="cancelClickToApplyMode"
          >
            {{ t('common.cancel') }}
          </UButton>
          <UButton
            :disabled="!selectedTreatmentType || (globalScope === 'global_arch' && !selectedArch)"
            :loading="isSavingTreatment"
            :trailing-icon="procedureNeedsNextStep ? 'i-lucide-arrow-right' : 'i-lucide-plus'"
            data-testid="plan-procedure-next"
            @click="confirmProcedure"
          >
            {{ t(procedureNeedsNextStep ? 'common.next' : 'odontogram.addToPlan') }}
          </UButton>
        </div>
      </template>
    </UModal>

    <!-- Surface selector popup -->
    <SurfaceSelectorPopup
      v-model:open="showSurfaceSelector"
      v-model:selected-treatment="selectedTreatmentType"
      v-model:selected-catalog-item-id="selectedCatalogItemId"
      :tooth-number="selectedTooth || 0"
      :treatment-type="(selectedTreatmentType as ClinicalType) || 'filling_composite'"
      :status="isPlanningMode ? 'planned' : selectedTreatmentStatus"
      :diagnosis-mode="isDiagnosisMode"
      :diagnoses="selectedDiagnoses"
      :save-failed="planSaveFailed"
      :initial-surfaces="planDiagnosis?.toothNumber === selectedTooth ? planDiagnosis?.surfaces : undefined"
      :focus-diagnosis="!!focusedDiagnosis"
      :readonly="!canCorrectDiagnosis"
      :saving="isSavingTreatment"
      @update-diagnosis="correctDiagnosis"
      @delete-diagnosis="id => correctDiagnosis(id)"
      @confirm="handleSurfaceConfirm"
      @cancel="cancelSelectionStep"
    />

    <!-- Treatment edit modal -->
    <TreatmentEditModal
      v-model:open="showTreatmentEditModal"
      :treatment="editingTreatment"
      @update="handleTreatmentUpdate"
      @delete="handleTreatmentDelete"
      @perform="handleTreatmentPerform"
    />

    <!-- Delete-treatment confirmation (no undo endpoint exists) -->
    <UModal v-model:open="showDeleteTreatmentConfirm">
      <template #content>
        <div class="p-4 space-y-4">
          <h2 class="text-h3 text-default">
            {{ t('common.delete') }}
          </h2>
          <p class="text-caption text-subtle">
            {{ t('odontogram.treatments.deleteConfirm', {
              name: deleteTreatmentLabel,
              tooth: editingTreatment?.tooth_number ?? ''
            }) }}
          </p>
          <div class="flex justify-end gap-2">
            <UButton
              variant="ghost"
              @click="showDeleteTreatmentConfirm = false"
            >
              {{ t('actions.cancel') }}
            </UButton>
            <UButton
              color="error"
              :loading="deletingTreatment"
              @click="confirmTreatmentDelete"
            >
              {{ t('common.delete') }}
            </UButton>
          </div>
        </div>
      </template>
    </UModal>

    <!-- Multi-tooth confirmation popup -->
    <MultiToothConfirmPopup
      v-if="multiToothConfig"
      v-model:open="showMultiToothConfirm"
      :saving="isSavingTreatment"
      :save-failed="planSaveFailed"
      :config="multiToothConfig"
      :teeth="multiToothSelection.teeth"
      :status="isDiagnosisMode ? 'existing' : isPlanningMode ? 'planned' : selectedTreatmentStatus"
      @confirm="confirmMultiToothSelection"
      @cancel="cancelMultiTooth"
    />

    <!-- Free-mode selection summary bar (prompts user to confirm) -->
    <div
      v-if="multiToothConfig && multiToothConfig.selectionMode === 'free' && multiToothSelection.teeth.length > 0 && !showMultiToothConfirm"
      class="fixed bottom-[calc(5.5rem+env(safe-area-inset-bottom))] lg:bottom-4 left-1/2 -translate-x-1/2 z-40 flex max-w-[calc(100vw-1rem)] flex-wrap items-center justify-center gap-2 rounded-lg border border-default bg-surface px-4 py-2 shadow-lg"
    >
      <UIcon
        name="i-lucide-link"
        class="w-4 h-4 text-primary"
      />
      <span class="text-sm font-medium">
        {{ t(multiToothConfig.labelKey) }}
      </span>
      <UBadge
        color="primary"
        variant="subtle"
      >
        {{ multiToothSelection.teeth.length }}
      </UBadge>
      <UButton
        size="xs"
        variant="ghost"
        @click="cancelMultiTooth"
      >
        {{ t('common.cancel') }}
      </UButton>
      <UButton
        size="xs"
        color="primary"
        :disabled="!canConfirmFreeSelection()"
        @click="requestMultiToothConfirm"
      >
        {{ t('common.confirm') }}
      </UButton>
    </div>
  </div>
</template>

<style scoped>
.odontogram-chart {
  width: 100%;
  min-width: 0;
}

.odontogram-wrapper {
  container-type: inline-size;
  width: 100%;
  min-width: 0;
  overflow: hidden;
}

/* Arch halo: highlights the upper or lower arch when the user hovers a global_arch
   chip in the globals strip. Paints a subtle blue outline around the full arch. */
.arch-container {
  position: relative;
  border-radius: 12px;
  transition: background 0.2s ease, box-shadow 0.2s ease;
}

.arch-label {
  position: relative;
  z-index: 2;
  display: block;
  margin-top: 0.75rem;
  padding-block: 0.125rem;
  line-height: 1.4;
}

.arch-container.arch-halo {
  background: rgba(59, 130, 246, 0.08);
  box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.35), 0 4px 12px rgba(59, 130, 246, 0.15);
}

:root.dark .arch-container.arch-halo {
  background: rgba(59, 130, 246, 0.18);
}

.odontogram-grid {
  zoom: 1;
}

/* Container queries - respond to actual container width, not viewport */
@container (max-width: 1200px) {
  .odontogram-grid {
    zoom: 0.9;
  }
}

@container (max-width: 1030px) {
  .odontogram-grid {
    zoom: 0.7;
  }
}

@container (max-width: 805px) {
  .odontogram-grid {
    zoom: 0.6;
  }
}

@container (max-width: 690px) {
  .odontogram-grid {
    zoom: 0.5;
  }
}

@container (max-width: 575px) {
  .odontogram-grid {
    zoom: 0.4;
  }
}

@container (max-width: 460px) {
  .odontogram-grid {
    zoom: 0.35;
  }
}

@container (max-width: 400px) {
  .odontogram-grid {
    zoom: 0.3;
  }
}

@container (max-width: 345px) {
  .odontogram-grid {
    zoom: 0.25;
  }
}

@container (max-width: 285px) {
  .odontogram-grid {
    zoom: 0.2;
  }
}

@container (max-width: 230px) {
  .odontogram-grid {
    zoom: 0.15;
  }
}

/* Midline bridge connector: absolute overlay so the vertical divider keeps
   its original 17px footprint and teeth columns stay aligned across arches. */
.midline-bridge {
  position: absolute;
  left: 50%;
  transform: translateX(-50%);
  width: 56px;
  height: 12px;
  border-radius: 2px;
  background: #F59E0B;
  pointer-events: none;
  z-index: 1;
}

.midline-bridge.upper {
  top: 88px;
}

.midline-bridge.lower {
  top: 78px;
}

.midline-bridge.status-planned {
  background: repeating-linear-gradient(
    90deg,
    #F59E0B 0,
    #F59E0B 4px,
    transparent 4px,
    transparent 8px
  );
}

.midline-bridge.status-existing {
  background: #F59E0B;
}
</style>
