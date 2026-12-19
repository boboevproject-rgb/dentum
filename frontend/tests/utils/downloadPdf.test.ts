import { afterEach, describe, expect, it, vi } from 'vitest'
import { pdfBlob, pdfFilename, previewPdf, savePdfResponse } from '~/utils/downloadPdf'

const pdf = '%PDF-1.7\n%document\n%%EOF\n'
const response = (body = pdf, type = 'application/pdf') => new Response(body, {
  headers: { 'Content-Type': type, 'Content-Disposition': 'attachment; filename="PRES-2026-0001.pdf"' }
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('budget and invoice PDFs', () => {
  it('keeps the .pdf extension without quotes or extra header parameters', () => {
    const fallback = 'budget.pdf'
    expect(pdfFilename('attachment; filename="Смета 1.pdf"', fallback)).toBe('Смета 1.pdf')
    expect(pdfFilename('attachment; filename=a.pdf; size=132', fallback)).toBe('a.pdf')
    expect(pdfFilename('attachment; filename="a.pdf_"', fallback)).toBe(fallback)
    expect(pdfFilename('attachment; filename="../a.pdf"', fallback)).toBe(fallback)
    expect(pdfFilename(null, fallback)).toBe(fallback)
  })

  it('never downloads a login page, JSON, or a truncated PDF', async () => {
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    await expect(savePdfResponse(response('<html>Login</html>', 'text/html'), 'budget.pdf')).rejects.toThrow()
    await expect(savePdfResponse(response('{"detail":"Not authenticated"}'), 'budget.pdf')).rejects.toThrow()
    await expect(pdfBlob(response('%PDF-1.7\npartial'))).rejects.toThrow()
    expect(click).not.toHaveBeenCalled()
  })

  it('downloads one valid file without revoking the object URL during the click', async () => {
    vi.useFakeTimers()
    const files: string[] = []
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:file')
    const revoke = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      files.push(this.download)
    })
    await savePdfResponse(response(), 'fallback.pdf')
    expect(files).toEqual(['PRES-2026-0001.pdf'])
    expect(revoke).not.toHaveBeenCalled()
    vi.advanceTimersByTime(60_000)
    expect(revoke).toHaveBeenCalledWith('blob:file')
  })

  it('only navigates to a PDF blob and closes the empty tab on a failed session', async () => {
    vi.useFakeTimers()
    const tab = { opener: {}, location: { replace: vi.fn() }, close: vi.fn(), closed: false }
    vi.spyOn(window, 'open').mockReturnValue(tab as unknown as Window)
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:preview')
    await previewPdf(async () => response(), 'budget.pdf')
    expect(tab.opener).toBeNull()
    expect(tab.location.replace).toHaveBeenCalledWith('blob:preview')
    await expect(previewPdf(async () => new Response('', { status: 401 }), 'budget.pdf')).rejects.toThrow()
    expect(tab.location.replace).toHaveBeenCalledTimes(1)
    expect(tab.close).toHaveBeenCalledOnce()
  })
})
