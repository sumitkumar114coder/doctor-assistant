"""Automated API and clinical PDF pipeline tests for MedControl AI."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app import app  # noqa: E402
from backend.sample_pdfs import build_sample_pdf_bytes  # noqa: E402

client = TestClient(app)


def test_health_and_root() -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    home = client.get("/")
    assert home.status_code == 200
    assert "MedControl AI" in home.text


def test_sample_reports_and_upload_metabolic_pdf() -> None:
    samples = client.get("/api/sample-reports").json()
    assert len(samples) == 3

    filename, pdf_bytes = build_sample_pdf_bytes("metabolic_panel")
    res = client.post(
        "/api/analyze-pdf",
        files={"file": (filename, pdf_bytes, "application/pdf")},
        data={"allergies": json.dumps(["Sulfa"])},
    )
    assert res.status_code == 200
    data = res.json()

    assert data["page_count"] == 1
    assert data["summary"]["abnormal_count"] >= 4
    cond_ids = {c["id"] for c in data["conditions"]}
    assert {"type_2_diabetes", "hypertension", "hyperlipidemia"}.issubset(cond_ids)

    med_ids = {m["id"] for m in data["medications"]}
    assert {"metformin", "lisinopril", "atorvastatin", "ibuprofen"}.issubset(med_ids)

    # Lisinopril + Ibuprofen should trigger high-severity kidney/BP interaction
    ix_titles = [i["title"] for i in data["interactions"]["interactions"]]
    assert any("ACE Inhibitor + NSAID" in t for t in ix_titles)


def test_thyroid_anemia_spacing_interaction() -> None:
    res = client.post(
        "/api/sample-reports/thyroid_anemia/analyze",
        data={"allergies": json.dumps([])},
    )
    assert res.status_code == 200
    data = res.json()
    cond_ids = {c["id"] for c in data["conditions"]}
    assert {"hypothyroidism", "anemia", "vitamin_d_deficiency"}.issubset(cond_ids)

    ix_titles = [i["title"] for i in data["interactions"]["interactions"]]
    assert any("Levothyroxine + Iron" in t for t in ix_titles)


def test_penicillin_allergy_alert_and_doctor_chat() -> None:
    ix_res = client.post(
        "/api/check-interactions",
        json={
            "medications": ["Amoxicillin", "Omeprazole"],
            "allergies": ["Penicillin"],
            "conditions": ["Acute Bronchitis"],
        },
    )
    assert ix_res.status_code == 200
    ix_data = ix_res.json()
    assert len(ix_data["allergy_alerts"]) == 1
    assert "Penicillin" in ix_data["allergy_alerts"][0]["title"]

    sample_report = client.post("/api/sample-reports/respiratory_rx/analyze").json()
    chat_res = client.post(
        "/api/chat",
        json={
            "question": "Explain my abnormal labs and safe home remedies",
            "report_context": sample_report,
            "patient_profile": {"name": "Rohan Das", "allergies": []},
        },
    )
    assert chat_res.status_code == 200
    reply = chat_res.json()["reply"]
    assert "Home Remedies" in reply or "Key Lab Findings" in reply


def test_invalid_file_rejected() -> None:
    res = client.post(
        "/api/analyze-pdf",
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert res.status_code == 400
