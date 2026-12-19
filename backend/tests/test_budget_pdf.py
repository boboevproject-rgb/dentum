"""Regression tests for real budget PDFs and response handling."""

import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.pdf_render import render_pdf
from app.modules.budget.pdf import BudgetPDFService
from tests.test_pdf_label_coverage import _budget, _clinic


def test_russian_budget_heading_has_date_but_no_version():
    budget = _budget()
    budget.items[0].catalog_item.names["ru"] = "Композитная вкладка"
    html = BudgetPDFService._generate_html(budget, _clinic(), False, "ru")
    assert "Смета PRES-2026-0001" in html
    assert "Композитная вкладка" in html
    assert "20/09/2026" in html
    assert "Версия:" not in html
    assert budget.version == 1
    budget.valid_until = None
    no_expiry = BudgetPDFService._generate_html(budget, _clinic(), False, "ru")
    assert "(без срока действия)" in no_expiry
    assert "по без срока" not in no_expiry


def test_missing_renderer_never_returns_html_as_pdf(monkeypatch):
    monkeypatch.setitem(sys.modules, "weasyprint", None)
    with pytest.raises(HTTPException) as exc:
        render_pdf("<p>Patient details</p>")
    assert exc.value.status_code == 503


@pytest.mark.parametrize("content", [b"<html>login</html>", b"%PDF-1.7\ntruncated", b""])
def test_bad_renderer_output_is_not_a_download(monkeypatch, content):
    fake = SimpleNamespace(HTML=lambda string: SimpleNamespace(write_pdf=lambda: content))
    monkeypatch.setitem(sys.modules, "weasyprint", fake)
    with pytest.raises(HTTPException) as exc:
        render_pdf("<p>Document</p>")
    assert exc.value.status_code == 503
