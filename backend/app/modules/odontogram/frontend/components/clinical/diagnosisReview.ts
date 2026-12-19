import type { Surface, Treatment, TreatmentUpdate } from '~~/app/types'
import { newestDiagnosisFirst } from './diagnosisOrder'

export function diagnosesForTooth(rows: readonly Treatment[], tooth: number | null, recordId: string | null) {
  return rows.filter(row =>
    row.status === 'existing' && row.source_module !== 'migration_import'
    && (!recordId || row.id === recordId)
    && (tooth == null ? !!recordId && !row.teeth.length : row.teeth.some(member => member.tooth_number === tooth))
  ).sort(newestDiagnosisFirst)
}

// A completed procedure can also be present in the chart as an existing
// condition. Corrections here belong only to records made at diagnosis.
export function correctableDiagnosis(row: Treatment) {
  return row.status === 'existing' && row.scope === 'tooth' && row.teeth.length === 1
    && row.source_module === 'odontogram' && !row.budget_item_id && !!row.performed_at
    && Date.parse(row.performed_at) === Date.parse(row.recorded_at)
}

export function diagnosisChanges(
  row: Treatment, notes: string, surfaces: Surface[], catalogItemId: string | null,
  clinicalType: Treatment['clinical_type']
): TreatmentUpdate {
  const changes: TreatmentUpdate = { notes: notes.trim(), surfaces: [...surfaces] }
  if (catalogItemId && catalogItemId !== row.catalog_item_id) changes.catalog_item_id = catalogItemId
  if (!catalogItemId && clinicalType !== row.clinical_type) changes.clinical_type = clinicalType
  return changes
}
