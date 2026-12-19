"""Render HTML for financial documents without disguising a failure as a PDF."""

from fastapi import HTTPException


def render_pdf(html_content: str) -> bytes:
    """Return a complete PDF or an HTTP error, never HTML with a .pdf extension."""
    try:
        from weasyprint import HTML

        content = HTML(string=html_content).write_pdf()
    except (ImportError, OSError) as exc:
        raise HTTPException(503, "PDF rendering is unavailable") from exc
    if not content or not content.startswith(b"%PDF-") or not content.rstrip().endswith(b"%%EOF"):
        raise HTTPException(503, "Could not render a complete PDF")
    return content
