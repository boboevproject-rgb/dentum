// A quoted Content-Disposition must not leave a trailing " in the extension.
// Some browsers replace that quote with an underscore, producing a .pdf_ file.
export function pdfFilename(header: string | null, fallback: string): string {
  const match = header?.match(/(?:^|;)\s*filename\s*=\s*(?:"([^"]+)"|([^;]+))/i)
  const name = (match?.[1] || match?.[2])?.trim()
  return name && /^[^\\/:*?"<>|]+\.pdf$/i.test(name) ? name : fallback
}

export async function pdfBlob(response: Response): Promise<Blob> {
  // Proxies and expired sessions can return an HTML login page with a 200.
  if (!response.ok || !/^application\/pdf(?:\s*;|$)/i.test(response.headers.get('content-type') || '')) {
    throw new Error('Invalid PDF response')
  }
  const file = await response.blob()
  if (await file.slice(0, 5).text() !== '%PDF-' || !(await file.slice(-1024).text()).trimEnd().endsWith('%%EOF')) {
    throw new Error('Incomplete PDF response')
  }
  return file
}

export function downloadPdfBlob(file: Blob, filename: string): void {
  const url = URL.createObjectURL(file)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  try {
    link.click()
  } finally {
    link.remove()
    // Safari can start reading after click() has returned.
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
  }
}

export async function savePdfResponse(response: Response, fallback: string): Promise<void> {
  const file = await pdfBlob(response)
  downloadPdfBlob(file, pdfFilename(response.headers.get('Content-Disposition'), fallback))
}

export async function previewPdf(fetchFile: () => Promise<Response>, fallback: string): Promise<void> {
  // Open synchronously inside the click, then load only a verified PDF.
  const tab = window.open('about:blank', '_blank')
  if (tab) tab.opener = null
  try {
    const response = await fetchFile()
    if (!tab) return await savePdfResponse(response, fallback)
    const file = await pdfBlob(response)
    if (tab.closed) return
    const url = URL.createObjectURL(file)
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    tab.location.replace(url)
  } catch (error) {
    tab?.close()
    throw error
  }
}
