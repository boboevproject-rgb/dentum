import type { OverdueInvoice } from '~~/app/types'

/** Keep the account summary and its itemized list on the same response. */
export function useHomeReports() {
  const { fetchOverdueInvoices } = useReports()

  const overdue = useState<OverdueInvoice[]>('reports.home:overdue', () => [])
  const overdueLoaded = useState<boolean>('reports.home:overdue-loaded', () => false)

  async function loadOverdue(): Promise<OverdueInvoice[]> {
    overdue.value = await fetchOverdueInvoices()
    overdueLoaded.value = true
    return overdue.value
  }

  return {
    overdue: readonly(overdue),
    overdueLoaded: readonly(overdueLoaded),
    loadOverdue
  }
}
