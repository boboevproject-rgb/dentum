import type { Treatment } from '~~/app/types'

type Dated = Pick<Treatment, 'recorded_at' | 'created_at'>

function timestamp(value: string): number {
  const time = Date.parse(value)
  return Number.isFinite(time) ? time : Number.NEGATIVE_INFINITY
}

export function newestDiagnosisFirst(a: Dated, b: Dated): number {
  return timestamp(b.recorded_at) - timestamp(a.recorded_at)
    || timestamp(b.created_at) - timestamp(a.created_at)
    || 0
}

// A tooth can occur several times with another diagnosis in between.
// Keep all members of a multi-tooth diagnosis together at its recorded time.
export function diagnosisRows(conditions: readonly Treatment[]) {
  return [...conditions].sort(newestDiagnosisFirst).flatMap((condition) => {
    const teeth = condition.teeth.length ? condition.teeth : [null]
    const date = Number.isFinite(timestamp(condition.recorded_at)) ? condition.recorded_at : null
    return teeth.map(tooth => ({
      key: condition.id + ':' + (tooth?.id ?? 'general'),
      toothNumber: tooth?.tooth_number ?? null,
      surfaces: tooth?.surfaces ?? [],
      condition,
      date
    }))
  })
}
