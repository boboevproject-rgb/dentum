"""HTTP boundaries for staff sharing a clinic, including indirect write paths."""

from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.config import settings
from app.core.auth.models import ClinicMembership
from app.core.auth.seed_rbac import seed_rbac
from app.modules.budget.models import Budget
from app.modules.media.models import Document
from app.modules.treatment_plan.models import TreatmentPlan

NOTES = "/api/v1/clinical_notes/notes"
PLANS = "/api/v1/treatment_plan/treatment-plans"
PAYMENTS = "/api/v1/payments"
ATTACHMENTS = "/api/v1/media/attachments"


async def _set_role(db, clinic_id, role):
    membership = (
        await db.scalars(select(ClinicMembership).where(ClinicMembership.clinic_id == clinic_id))
    ).one()
    membership.role = role
    await db.commit()
    return membership.user_id


@pytest.mark.parametrize("from_db", [False, True])
async def test_clinical_read_only_and_collection_roles(
    client, auth_headers, test_patient, db_session, monkeypatch, from_db
):
    """Changing an author's role must also block edits to their own earlier records."""
    monkeypatch.setattr(settings, "RBAC_FROM_DB", from_db)
    if from_db:
        await seed_rbac(db_session)
    patient_id = str(test_patient.id)
    clinic_id = test_patient.clinic_id
    await _set_role(db_session, clinic_id, "dentist")
    note = {
        "owner_type": "patient",
        "owner_id": patient_id,
        "note_type": "diagnosis",
        "body": "Initial",
    }
    plan = {"patient_id": patient_id, "title": "Original plan"}
    n = await client.post(NOTES, headers=auth_headers, json=note)
    p = await client.post(PLANS, headers=auth_headers, json=plan)
    assert n.status_code == p.status_code == 201
    note_url = f"{NOTES}/{n.json()['data']['id']}"
    plan_url = f"{PLANS}/{p.json()['data']['id']}"
    payment = {
        "patient_id": patient_id,
        "amount": "10.00",
        "method": "cash",
        "allocations": [{"target_type": "on_account", "amount": "10.00"}],
    }
    for role in ("assistant", "receptionist"):
        await _set_role(db_session, clinic_id, role)
        me = await client.get("/api/v1/auth/me", headers=auth_headers)
        permissions = set(me.json()["data"]["permissions"])
        assert {
            "clinical_notes.notes.read",
            "treatment_plan.plans.read",
            "payments.record.read",
            "billing.write",
            "agenda.appointments.write",
        } <= permissions
        assert not permissions.intersection(
            {
                "clinical_notes.notes.write",
                "treatment_plan.plans.write",
                "treatment_plan.plans.confirm",
                "treatment_plan.plans.close",
                "treatment_plan.plans.reactivate",
            }
        )
        assert ("payments.record.write" in permissions) == (role == "receptionist")

        for method, path, payload in (
            ("POST", NOTES, note),
            ("PATCH", note_url, {"body": "Edited"}),
            ("DELETE", note_url, None),
            ("PATCH", f"/api/v1/agenda/appointment-treatments/{uuid4()}", {"notes": "Edited"}),
            ("POST", PLANS, plan),
            ("PUT", plan_url, {"title": "Edited"}),
            ("DELETE", plan_url, None),
            ("POST", f"{plan_url}/confirm", {}),
            ("POST", f"{plan_url}/close", {"closure_reason": "other"}),
            ("POST", f"{plan_url}/reactivate", {}),
        ):
            response = await client.request(method, path, headers=auth_headers, json=payload)
            assert response.status_code == 403, (role, method, path, response.text)
        notes = await client.get(
            NOTES, headers=auth_headers, params={"owner_type": "patient", "owner_id": patient_id}
        )
        assert [item["body"] for item in notes.json()["data"]] == ["Initial"]
        assert (await client.get(plan_url, headers=auth_headers)).json()["data"]["title"] == plan[
            "title"
        ]

        collection = await client.post(PAYMENTS, headers=auth_headers, json=payment)
        assert collection.status_code == (403 if role == "assistant" else 201), collection.text
        if role == "assistant":
            invoice_payment = await client.post(
                f"/api/v1/billing/invoices/{uuid4()}/payments",
                headers=auth_headers,
                json={"amount": "10.00", "method": "cash"},
            )
            assert invoice_payment.status_code == 403
            assert "payments.record.write" in invoice_payment.text
        ledger = await client.get(PAYMENTS, headers=auth_headers, params={"patient_id": patient_id})
        assert len(ledger.json()["data"]) == (0 if role == "assistant" else 1)


async def test_shared_files_and_budget_do_not_grant_plan_write(
    client, auth_headers, test_patient, db_session
):
    clinic_id = test_patient.clinic_id
    user_id = await _set_role(db_session, clinic_id, "dentist")
    budget = Budget(
        clinic_id=clinic_id,
        patient_id=test_patient.id,
        created_by=user_id,
        budget_number="QA-1",
        valid_from=date(2026, 1, 1),
        status="sent",
    )
    doc = Document(
        clinic_id=clinic_id,
        patient_id=test_patient.id,
        uploaded_by=user_id,
        title="Report",
        document_type="report",
        original_filename="report.pdf",
        storage_path="qa/report.pdf",
        mime_type="application/pdf",
        file_size=123,
    )
    db_session.add_all([budget, doc])
    await db_session.flush()
    plan = TreatmentPlan(
        clinic_id=clinic_id,
        patient_id=test_patient.id,
        created_by=user_id,
        plan_number="PLAN-1",
        title="Linked",
        budget_id=budget.id,
        status="pending",
    )
    db_session.add(plan)
    await db_session.commit()
    link = {"document_id": str(doc.id), "owner_type": "plan", "owner_id": str(plan.id)}
    linked = await client.post(ATTACHMENTS, json=link, headers=auth_headers)
    assert linked.status_code == 201, linked.text
    attachment_url = f"{ATTACHMENTS}/{linked.json()['data']['id']}"
    for role in ("assistant", "receptionist"):
        await _set_role(db_session, clinic_id, role)
        for owner_type in ("plan", "plan_item", "clinical_note"):
            r = await client.post(
                ATTACHMENTS, json={**link, "owner_type": owner_type}, headers=auth_headers
            )
            assert r.status_code == 403, r.text
        assert (await client.delete(attachment_url, headers=auth_headers)).status_code == 403
        assert (
            await client.delete(f"/api/v1/media/documents/{doc.id}", headers=auth_headers)
        ).status_code == 403
        for action in ("accept", "reject", "cancel", "accept-in-clinic", "resend"):
            r = await client.post(
                f"/api/v1/budget/budgets/{budget.id}/{action}", headers=auth_headers, json={}
            )
            assert r.status_code == 403 and "treatment_plan.plans.write" in r.text, r.text
    await _set_role(db_session, clinic_id, "dentist")
    assert (await client.delete(attachment_url, headers=auth_headers)).status_code == 204
