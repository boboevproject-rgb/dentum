import { PERMISSIONS } from '~~/app/config/permissions'
import type {
  AllergyEntry,
  ApiResponse,
  MedicationEntry,
  MedicalHistory,
  SurgicalHistoryEntry,
  SystemicDiseaseEntry
} from '~~/app/types'

function newMedicalHistory(): MedicalHistory {
  return {
    allergies: [],
    medications: [],
    systemic_diseases: [],
    surgical_history: [],
    is_pregnant: false,
    pregnancy_week: undefined,
    is_lactating: false,
    is_on_anticoagulants: false,
    anticoagulant_medication: undefined,
    inr_value: undefined,
    last_inr_date: undefined,
    is_smoker: false,
    smoking_frequency: undefined,
    alcohol_consumption: undefined,
    bruxism: false,
    adverse_reactions_to_anesthesia: false,
    anesthesia_reaction_details: undefined,
    last_updated_at: undefined,
    last_updated_by: undefined
  }
}

export function useMedicalHistory(patientId: Ref<string | undefined>) {
  const api = useApi()
  const { t } = useI18n()
  const toast = useToast()
  const { can } = usePermissions()

  const medicalHistory = ref<MedicalHistory>(newMedicalHistory())
  const isLoading = ref(false)
  const isSaving = ref(false)
  const error = ref<string | null>(null)
  const loadError = ref<string | null>(null)
  const bus = useDataBus()
  let generation = 0

  async function fetchMedicalHistory() {
    const revision = ++generation
    if (!patientId.value) return
    // Reception sees emergency contacts only, not the medical history.
    if (!can(PERMISSIONS.medicalHistory.read)) return

    isLoading.value = true
    loadError.value = null
    error.value = null

    try {
      const response = await api.get<ApiResponse<MedicalHistory>>(
        `/api/v1/patients_clinical/patients/${patientId.value}/medical-history`
      )
      if (revision === generation) medicalHistory.value = response.data || newMedicalHistory()
    } catch (e) {
      if (revision !== generation) return
      error.value = loadError.value = t('patients.medicalHistory.fetchError')
      console.error('Failed to fetch medical history:', e)
    } finally {
      if (revision === generation) isLoading.value = false
    }
  }

  async function saveMedicalHistory(draft = medicalHistory.value): Promise<boolean> {
    if (!patientId.value || isSaving.value || isLoading.value || loadError.value
      || !can(PERMISSIONS.medicalHistory.read) || !can(PERMISSIONS.medicalHistory.write)) return false
    const revision = generation

    isSaving.value = true
    error.value = null

    try {
      const response = await api.put<ApiResponse<MedicalHistory>>(
        `/api/v1/patients_clinical/patients/${patientId.value}/medical-history`,
        draft,
        // The catch below toasts its own save-error message.
        { errorToast: false }
      )
      if (revision !== generation) return false
      medicalHistory.value = response.data
      // Cross-module refresh signal (#274): announce on the host data bus
      // that this module's data changed, so anonymous subscribers (e.g.
      // medical_reference's patient warning chips) can refetch. No
      // payload, no consumer coupling — see ADR 0021.
      bus.publish('patients_clinical')
      toast.add({
        title: t('common.success'),
        description: t('patients.medicalHistory.saveSuccess'),
        color: 'success'
      })
      return true
    } catch (e) {
      error.value = t('patients.medicalHistory.saveError')
      toast.add({
        title: t('common.error'),
        description: t('patients.medicalHistory.saveError'),
        color: 'error'
      })
      console.error('Failed to save medical history:', e)
      return false
    } finally {
      isSaving.value = false
    }
  }

  // Allergy helpers
  function addAllergy(allergy: AllergyEntry) {
    medicalHistory.value.allergies.push(allergy)
  }

  function removeAllergy(index: number) {
    medicalHistory.value.allergies.splice(index, 1)
  }

  function updateAllergy(index: number, allergy: AllergyEntry) {
    medicalHistory.value.allergies[index] = allergy
  }

  // Medication helpers
  function addMedication(medication: MedicationEntry) {
    medicalHistory.value.medications.push(medication)
  }

  function removeMedication(index: number) {
    medicalHistory.value.medications.splice(index, 1)
  }

  function updateMedication(index: number, medication: MedicationEntry) {
    medicalHistory.value.medications[index] = medication
  }

  // Systemic disease helpers
  function addSystemicDisease(disease: SystemicDiseaseEntry) {
    medicalHistory.value.systemic_diseases.push(disease)
  }

  function removeSystemicDisease(index: number) {
    medicalHistory.value.systemic_diseases.splice(index, 1)
  }

  function updateSystemicDisease(index: number, disease: SystemicDiseaseEntry) {
    medicalHistory.value.systemic_diseases[index] = disease
  }

  // Surgical history helpers
  function addSurgicalHistory(entry: SurgicalHistoryEntry) {
    medicalHistory.value.surgical_history.push(entry)
  }

  function removeSurgicalHistory(index: number) {
    medicalHistory.value.surgical_history.splice(index, 1)
  }

  function updateSurgicalHistory(index: number, entry: SurgicalHistoryEntry) {
    medicalHistory.value.surgical_history[index] = entry
  }

  watch([patientId, () => can(PERMISSIONS.medicalHistory.read)], ([newId, allowed]) => {
    generation++
    medicalHistory.value = newMedicalHistory()
    loadError.value = null
    isLoading.value = false
    if (newId && allowed) fetchMedicalHistory()
  }, { immediate: true })

  return {
    medicalHistory,
    isLoading,
    isSaving,
    error,
    loadError,
    fetchMedicalHistory,
    saveMedicalHistory,
    // Allergy helpers
    addAllergy,
    removeAllergy,
    updateAllergy,
    // Medication helpers
    addMedication,
    removeMedication,
    updateMedication,
    // Systemic disease helpers
    addSystemicDisease,
    removeSystemicDisease,
    updateSystemicDisease,
    // Surgical history helpers
    addSurgicalHistory,
    removeSurgicalHistory,
    updateSurgicalHistory
  }
}
