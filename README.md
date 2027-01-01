# MedControl AI — Personal Doctor & Medication Command Center

A full-stack medical PDF analyzer, medication expert, disease & treatment guide, home remedy planner, and personal doctor assistant built with **FastAPI**, **PyMuPDF / pypdf**, and a clean interactive web frontend.

## Features
- **Patient Health Command Center**: Central profile (allergies, vitals, goals), live KPIs, and PDF upload/sample testing.
- **PDF Report Summary**: Extracts patient metadata, numeric labs & vitals against adult reference ranges, plain-English clinical summary, and raw text verification.
- **Disease & Treatment Guide**: Explains diagnosed/suspected conditions, best evidence-based medical treatments, and urgent red-flag symptoms.
- **Home Remedies & Diet Care**: Supportive dietary and lifestyle measures alongside clear "things to avoid".
- **Medication Expert & Control**: Daily dose tracker, adherence progress, pharmacology/timing cards, and live drug-drug & allergy interaction checks.
- **Personal Doctor Assistant**: Context-aware conversational assistant grounded in the uploaded PDF and patient profile (with optional Gemini API key support in Settings).

## Run Locally
```bash
cd medicare-personal-assistant
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8080
```
Then open `http://127.0.0.1:8080`.
