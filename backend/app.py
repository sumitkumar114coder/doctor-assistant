"""FastAPI server for MedControl AI — Personal Doctor & Medication Command Center."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .medical_engine import (
    analyze_medical_pdf,
    check_medication_interactions,
    generate_doctor_reply,
)
from .sample_pdfs import SAMPLE_REPORTS, build_sample_pdf_bytes

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

app = FastAPI(
    title="MedControl AI — Personal Doctor & Medication Command Center",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class InteractionRequest(BaseModel):
    medications: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1)
    report_context: dict[str, Any] | None = None
    patient_profile: dict[str, Any] | None = None


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "medcontrol-ai"}


@app.get("/api/sample-reports")
async def list_sample_reports() -> list[dict[str, str]]:
    return [
        {
            "id": str(v["id"]),
            "title": str(v["title"]),
            "filename": str(v["filename"]),
            "description": str(v["description"]),
        }
        for v in SAMPLE_REPORTS.values()
    ]


@app.get("/api/sample-reports/{sample_id}/download")
async def download_sample_report(sample_id: str) -> Response:
    try:
        filename, pdf_bytes = build_sample_pdf_bytes(sample_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/sample-reports/{sample_id}/analyze")
async def analyze_sample_report(
    sample_id: str,
    allergies: str = Form("[]"),
    x_gemini_api_key: str | None = Header(default=None),
) -> dict[str, Any]:
    try:
        filename, pdf_bytes = build_sample_pdf_bytes(sample_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        parsed_allergies = json.loads(allergies) if allergies else []
    except json.JSONDecodeError:
        parsed_allergies = []

    return await analyze_medical_pdf(
        pdf_bytes=pdf_bytes,
        filename=filename,
        allergies=parsed_allergies,
        gemini_api_key=x_gemini_api_key,
    )


@app.post("/api/analyze-pdf")
async def analyze_uploaded_pdf(
    file: UploadFile = File(...),
    allergies: str = Form("[]"),
    x_gemini_api_key: str | None = Header(default=None),
) -> dict[str, Any]:
    filename = file.filename or "report.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a valid .pdf file.")

    pdf_bytes = await file.read()
    if len(pdf_bytes) > 25 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="PDF exceeds 25 MB size limit.")

    try:
        parsed_allergies = json.loads(allergies) if allergies else []
    except json.JSONDecodeError:
        parsed_allergies = []

    try:
        return await analyze_medical_pdf(
            pdf_bytes=pdf_bytes,
            filename=filename,
            allergies=parsed_allergies,
            gemini_api_key=x_gemini_api_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/check-interactions")
async def api_check_interactions(payload: InteractionRequest) -> dict[str, Any]:
    return check_medication_interactions(
        medication_names=payload.medications,
        allergies=payload.allergies,
        conditions=payload.conditions,
    )


@app.post("/api/chat")
async def api_chat(
    payload: ChatRequest,
    x_gemini_api_key: str | None = Header(default=None),
) -> dict[str, Any]:
    return await generate_doctor_reply(
        question=payload.question,
        report_context=payload.report_context,
        patient_profile=payload.patient_profile,
        gemini_api_key=x_gemini_api_key,
    )


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
async def serve_index() -> FileResponse:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend not built yet.")
    return FileResponse(str(index_path))
