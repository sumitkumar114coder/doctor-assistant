"""Generate realistic clinical sample PDFs for testing and demonstration."""

from __future__ import annotations

import io
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


SAMPLE_REPORTS: dict[str, dict[str, object]] = {
    "metabolic_panel": {
        "id": "metabolic_panel",
        "title": "Type 2 Diabetes, Hypertension & Cholesterol Report",
        "filename": "Sample_Diabetes_Hypertension_Report.pdf",
        "description": "Comprehensive metabolic panel with elevated HbA1c, fasting glucose, BP, LDL, and active prescriptions.",
        "lines": [
            "METRO CARE DIAGNOSTIC & INTERNAL MEDICINE CLINIC",
            "Patient Name: Aarav Sharma | Age: 52 years | Gender: Male",
            "Report Date: 2027-01-01 | Physician: Dr. Meera Nair, MD",
            "",
            "CLINICAL ASSESSMENT / DIAGNOSIS:",
            "1. Type 2 Diabetes Mellitus (suboptimal glycemic control)",
            "2. Essential Hypertension",
            "3. Hyperlipidemia (elevated LDL cholesterol)",
            "",
            "VITALS & LABORATORY PANEL:",
            "Blood Pressure: 146/92 mmHg",
            "HbA1c: 7.8 % (Target < 7.0%)",
            "Fasting Glucose: 162 mg/dL",
            "LDL Cholesterol: 148 mg/dL",
            "Total Cholesterol: 228 mg/dL",
            "Triglycerides: 210 mg/dL",
            "Serum Creatinine: 0.95 mg/dL",
            "eGFR: 86 mL/min/1.73m2",
            "ALT (SGPT): 32 U/L",
            "",
            "ACTIVE MEDICATIONS PRESCRIBED:",
            "- Metformin 500 mg twice daily after breakfast and dinner",
            "- Lisinopril 10 mg once daily in the morning",
            "- Atorvastatin 20 mg once daily at bedtime",
            "- Ibuprofen 400 mg as needed for knee soreness",
            "",
            "PHYSICIAN NOTES:",
            "Advise structured low-glycemic diet, 30 min daily brisk walk, home BP log, and repeat HbA1c in 3 months.",
        ],
    },
    "thyroid_anemia": {
        "id": "thyroid_anemia",
        "title": "Hypothyroidism & Iron-Deficiency Anemia Panel",
        "filename": "Sample_Thyroid_Anemia_Report.pdf",
        "description": "Lab panel showing elevated TSH, low hemoglobin/ferritin, low Vitamin D, and absorption spacing considerations.",
        "lines": [
            "CITY WOMEN & ENDOCRINE HEALTH CENTER",
            "Patient Name: Priya Verma | Age: 34 years | Gender: Female",
            "Report Date: 2027-01-01 | Physician: Dr. R. Kulkarni, MD",
            "",
            "DIAGNOSIS:",
            "- Primary Hypothyroidism",
            "- Iron-Deficiency Anemia",
            "- Vitamin D Deficiency",
            "",
            "LABORATORY FINDINGS:",
            "Hemoglobin (Hb): 9.8 g/dL",
            "Ferritin: 11 ng/mL",
            "TSH: 8.6 mIU/L",
            "Vitamin D (25-OH): 16 ng/mL",
            "Blood Pressure: 112/74 mmHg",
            "Fasting Glucose: 88 mg/dL",
            "",
            "PRESCRIPTION:",
            "- Levothyroxine 50 mcg once daily empty stomach morning",
            "- Ferrous Sulfate 325 mg once daily after lunch",
            "- Vitamin D3 2000 IU once daily with dinner",
            "",
            "NOTES:",
            "Fatigue and hair thinning noted. Separate thyroid pill and iron supplement by at least 4 hours.",
        ],
    },
    "respiratory_rx": {
        "id": "respiratory_rx",
        "title": "Acute Bronchitis / Mild Pneumonia & Reflux Discharge",
        "filename": "Sample_Respiratory_Infection_Report.pdf",
        "description": "Acute chest infection workup with elevated WBC/CRP, borderline SpO2, antibiotic prescription, and GERD care.",
        "lines": [
            "ST. JUDE URGENT PULMONARY CARE",
            "Patient Name: Rohan Das | Age: 41 years | Gender: Male",
            "Report Date: 2027-01-01 | Physician: Dr. Elena Patel, MD",
            "",
            "IMPRESSION:",
            "- Community-Acquired Acute Bronchitis / Early Lower Respiratory Infection",
            "- Co-existing Acid Reflux / GERD",
            "",
            "VITALS & LABS:",
            "SpO2: 94 %",
            "Blood Pressure: 124/78 mmHg",
            "WBC: 13.4 x10^3/uL",
            "CRP: 24 mg/L",
            "",
            "DISCHARGE MEDICATIONS:",
            "- Azithromycin 500 mg once daily for 5 days",
            "- Paracetamol 650 mg every 6 hours as needed for fever",
            "- Omeprazole 20 mg once daily 30 min before breakfast",
            "",
            "FOLLOW-UP:",
            "Hydrate well, rest semi-upright, monitor oxygen saturation, and return immediately if SpO2 drops below 92% or breathing worsens.",
        ],
    },
}


def build_sample_pdf_bytes(sample_id: str) -> tuple[str, bytes]:
    """Render one of the sample clinical reports into a clean PDF byte buffer."""
    if sample_id not in SAMPLE_REPORTS:
        raise KeyError(f"Unknown sample report: {sample_id}")

    report = SAMPLE_REPORTS[sample_id]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    width, height = letter

    y = height - 54
    c.setFont("Helvetica-Bold", 13)
    lines = report["lines"]
    assert isinstance(lines, list)

    for idx, line in enumerate(lines):
        if idx == 0:
            c.setFont("Helvetica-Bold", 13)
        elif line.endswith(":"):
            c.setFont("Helvetica-Bold", 10.5)
        else:
            c.setFont("Helvetica", 10)
        c.drawString(50, y, str(line))
        y -= 17
        if y < 55:
            c.showPage()
            y = height - 54

    c.save()
    return str(report["filename"]), buf.getvalue()
