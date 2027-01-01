"""Clinical PDF parser, medication expert, disease guide, and personal doctor assistant engine."""

from __future__ import annotations

import io
import os
import re
from typing import Any

import pymupdf as fitz  # PyMuPDF
import httpx
from pypdf import PdfReader


# ---------------------------------------------------------------------------
# Clinical Knowledge Bases
# ---------------------------------------------------------------------------

LAB_DEFINITIONS: list[dict[str, Any]] = [
    {
        "id": "hba1c",
        "name": "HbA1c (Glycated Hemoglobin)",
        "patterns": [r"hba1c\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*%?", r"a1c\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*%?"],
        "unit": "%",
        "normal_min": 4.0,
        "normal_max": 5.6,
        "borderline_max": 6.4,
        "high_note": "Elevated 3-month average blood sugar; values >= 6.5% are consistent with diabetes.",
        "low_note": "Unusually low HbA1c; evaluate for frequent hypoglycemia or altered red cell turnover.",
        "linked_condition": "type_2_diabetes",
    },
    {
        "id": "fasting_glucose",
        "name": "Fasting Blood Glucose",
        "patterns": [
            r"(?:fasting\s*(?:blood\s*)?glucose|fbs|fasting\s*sugar)\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:mg/dl)?",
            r"(?:blood\s*glucose|glucose\s*\(fasting\))\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:mg/dl)?",
        ],
        "unit": "mg/dL",
        "normal_min": 70.0,
        "normal_max": 99.0,
        "borderline_max": 125.0,
        "high_note": "Elevated fasting glucose (100-125 mg/dL suggests prediabetes; >=126 mg/dL suggests diabetes).",
        "low_note": "Hypoglycemia risk (<70 mg/dL); evaluate medication dosing and meal timing.",
        "linked_condition": "type_2_diabetes",
    },
    {
        "id": "systolic_bp",
        "name": "Systolic Blood Pressure",
        "patterns": [r"(?:bp|blood\s*pressure)\s*[:=\-]?\s*(\d{2,3})\s*/\s*\d{2,3}"],
        "unit": "mmHg",
        "normal_min": 90.0,
        "normal_max": 120.0,
        "borderline_max": 139.0,
        "high_note": "Elevated systolic pressure; persistent >=130-140 mmHg indicates hypertension.",
        "low_note": "Low systolic blood pressure (<90 mmHg); assess hydration, dizziness, or over-medication.",
        "linked_condition": "hypertension",
    },
    {
        "id": "diastolic_bp",
        "name": "Diastolic Blood Pressure",
        "patterns": [r"(?:bp|blood\s*pressure)\s*[:=\-]?\s*\d{2,3}\s*/\s*(\d{2,3})"],
        "unit": "mmHg",
        "normal_min": 60.0,
        "normal_max": 80.0,
        "borderline_max": 89.0,
        "high_note": "Elevated diastolic pressure; contributes to cardiovascular strain.",
        "low_note": "Low diastolic pressure; monitor for lightheadedness.",
        "linked_condition": "hypertension",
    },
    {
        "id": "ldl",
        "name": "LDL Cholesterol",
        "patterns": [r"ldl(?:\s*cholesterol)?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:mg/dl)?"],
        "unit": "mg/dL",
        "normal_min": 0.0,
        "normal_max": 99.0,
        "borderline_max": 129.0,
        "high_note": "Elevated LDL ('bad' cholesterol) increases arterial plaque risk; target is lower if diabetic.",
        "low_note": "Within low range.",
        "linked_condition": "hyperlipidemia",
    },
    {
        "id": "total_cholesterol",
        "name": "Total Cholesterol",
        "patterns": [r"total\s*cholesterol\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:mg/dl)?"],
        "unit": "mg/dL",
        "normal_min": 100.0,
        "normal_max": 199.0,
        "borderline_max": 239.0,
        "high_note": "Elevated total cholesterol; review lipid subfractions (LDL, HDL, triglycerides).",
        "low_note": "Low total cholesterol.",
        "linked_condition": "hyperlipidemia",
    },
    {
        "id": "triglycerides",
        "name": "Triglycerides",
        "patterns": [r"triglycerides?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:mg/dl)?"],
        "unit": "mg/dL",
        "normal_min": 0.0,
        "normal_max": 149.0,
        "borderline_max": 199.0,
        "high_note": "Elevated triglycerides; often linked to refined carbs, alcohol, or insulin resistance.",
        "low_note": "Low triglycerides.",
        "linked_condition": "hyperlipidemia",
    },
    {
        "id": "hemoglobin",
        "name": "Hemoglobin (Hb)",
        "patterns": [r"(?<!glycated\s)hemoglobin\s*(?:\(hb\))?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:g/dl)?", r"\bhb\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*g/dl"],
        "unit": "g/dL",
        "normal_min": 12.0,
        "normal_max": 17.5,
        "borderline_max": 17.5,
        "high_note": "Elevated hemoglobin; assess hydration or secondary erythrocytosis.",
        "low_note": "Below normal hemoglobin indicating anemia; check ferritin, iron, B12, and folate.",
        "linked_condition": "anemia",
    },
    {
        "id": "ferritin",
        "name": "Serum Ferritin",
        "patterns": [r"ferritin\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:ng/ml)?"],
        "unit": "ng/mL",
        "normal_min": 30.0,
        "normal_max": 300.0,
        "borderline_max": 400.0,
        "high_note": "Elevated ferritin can reflect inflammation, liver stress, or iron overload.",
        "low_note": "Low ferritin confirms depleted iron stores (iron-deficiency anemia).",
        "linked_condition": "anemia",
    },
    {
        "id": "tsh",
        "name": "TSH (Thyroid Stimulating Hormone)",
        "patterns": [r"\btsh\b\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:miu/l|uiu/ml|mu/l)?"],
        "unit": "mIU/L",
        "normal_min": 0.4,
        "normal_max": 4.2,
        "borderline_max": 10.0,
        "high_note": "Elevated TSH points toward an underactive thyroid (hypothyroidism).",
        "low_note": "Suppressed TSH (<0.4) suggests hyperthyroidism or excess thyroid hormone replacement.",
        "linked_condition": "hypothyroidism",
    },
    {
        "id": "creatinine",
        "name": "Serum Creatinine",
        "patterns": [r"(?:serum\s*)?creatinine\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:mg/dl)?"],
        "unit": "mg/dL",
        "normal_min": 0.6,
        "normal_max": 1.3,
        "borderline_max": 1.6,
        "high_note": "Elevated creatinine can indicate reduced kidney filtration; review eGFR and hydration.",
        "low_note": "Low creatinine (often reflects low muscle mass).",
        "linked_condition": "ckd",
    },
    {
        "id": "egfr",
        "name": "eGFR (Kidney Filtration Rate)",
        "patterns": [r"egfr\s*[:=\-]?\s*(\d+(?:\.\d+)?)"],
        "unit": "mL/min/1.73m²",
        "normal_min": 60.0,
        "normal_max": 150.0,
        "borderline_max": 150.0,
        "high_note": "Healthy filtration rate.",
        "low_note": "Reduced eGFR (<60) warrants kidney protection and medication dose review (e.g., Metformin/NSAIDs).",
        "linked_condition": "ckd",
    },
    {
        "id": "wbc",
        "name": "White Blood Cell Count (WBC)",
        "patterns": [r"(?:wbc|white\s*blood\s*cell\s*count)\s*[:=\-]?\s*(\d+(?:\.\d+)?)"],
        "unit": "×10³/µL",
        "normal_min": 4.0,
        "normal_max": 11.0,
        "borderline_max": 13.0,
        "high_note": "Elevated WBC (leukocytosis) often indicates active infection or acute inflammation.",
        "low_note": "Low WBC (leukopenia); evaluate immune suppression or viral illness.",
        "linked_condition": "respiratory_infection",
    },
    {
        "id": "crp",
        "name": "C-Reactive Protein (CRP)",
        "patterns": [r"\bcrp\b\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:mg/l)?"],
        "unit": "mg/L",
        "normal_min": 0.0,
        "normal_max": 5.0,
        "borderline_max": 10.0,
        "high_note": "Elevated CRP indicates systemic inflammation or infection.",
        "low_note": "Normal low inflammation.",
        "linked_condition": "respiratory_infection",
    },
    {
        "id": "spo2",
        "name": "Oxygen Saturation (SpO2)",
        "patterns": [r"(?:spo2|oxygen\s*saturation|o2\s*sat)\s*[:=\-]?\s*(\d{2,3})\s*%?"],
        "unit": "%",
        "normal_min": 95.0,
        "normal_max": 100.0,
        "borderline_max": 100.0,
        "high_note": "Normal oxygen saturation.",
        "low_note": "Low oxygen saturation (<95%, urgent if <92%); seek prompt medical assessment.",
        "linked_condition": "respiratory_infection",
    },
    {
        "id": "vitamin_d",
        "name": "Vitamin D (25-OH)",
        "patterns": [r"vitamin\s*d(?:\s*\(?25-oh\)?)?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:ng/ml)?"],
        "unit": "ng/mL",
        "normal_min": 30.0,
        "normal_max": 100.0,
        "borderline_max": 100.0,
        "high_note": "Excessive Vitamin D; avoid high-dose supplementation without monitoring.",
        "low_note": "Low Vitamin D (<30 ng/mL; deficient if <20); affects bone density, immunity, and energy.",
        "linked_condition": "vitamin_d_deficiency",
    },
    {
        "id": "alt",
        "name": "ALT (Liver Enzyme)",
        "patterns": [r"\balt\b(?:\s*\(sgpt\))?\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*(?:u/l)?"],
        "unit": "U/L",
        "normal_min": 7.0,
        "normal_max": 45.0,
        "borderline_max": 70.0,
        "high_note": "Elevated ALT indicates liver cell stress (fatty liver, medication effect, or viral hepatitis).",
        "low_note": "Normal range.",
        "linked_condition": "fatty_liver",
    },
]

CONDITIONS_DB: dict[str, dict[str, Any]] = {
    "type_2_diabetes": {
        "id": "type_2_diabetes",
        "name": "Type 2 Diabetes Mellitus / Prediabetes",
        "keywords": ["diabetes", "t2dm", "type 2 diabetes", "hyperglycemia", "insulin resistance", "prediabetes", "hba1c"],
        "overview": "A metabolic condition where the body becomes resistant to insulin or does not produce enough of it, leaving blood glucose elevated over time.",
        "why_it_matters": "Sustained high blood sugar gradually strains blood vessels, nerves, kidneys, and eyes, while well-controlled glucose dramatically lowers those risks.",
        "best_treatments": [
            "First-line medication such as Metformin (improves insulin sensitivity and lowers hepatic glucose output), taken with meals to minimize stomach upset.",
            "Cardiorenal-protective therapies when indicated (e.g., SGLT2 inhibitors or GLP-1 receptor agonists) discussed with your physician.",
            "Structured nutrition therapy + 150 min/week of moderate aerobic + resistance exercise.",
            "Routine monitoring: HbA1c every 3-6 months, annual kidney panel (urine albumin + eGFR), eye exam, and foot checks.",
        ],
        "home_remedies": [
            "Follow the 'Plate Method': 1/2 non-starchy vegetables, 1/4 lean protein, 1/4 high-fiber whole grains to blunt post-meal glucose spikes.",
            "Take a 10-15 minute brisk walk after meals—muscle contraction absorbs glucose directly without extra insulin.",
            "Prioritize soluble fiber (chia seeds, oats, lentils, flaxseed) and stay hydrated with water or unsweetened herbal tea.",
            "Include modest culinary amounts of cinnamon or fenugreek seeds soaked overnight as gentle dietary support (not a substitute for prescribed drugs).",
        ],
        "things_to_avoid": [
            "Sugary beverages, fruit juices, refined white flour pastries, and late-night heavy carb snacks.",
            "Skipping meals while on glucose-lowering drugs (can trigger hypoglycemia).",
            "Unverified herbal supplements claiming to 'cure' diabetes, which can unpredictably drop blood sugar.",
        ],
        "red_flags": [
            "Blood glucose >300 mg/dL with nausea, vomiting, fruity breath, or rapid breathing.",
            "Blood glucose <70 mg/dL with confusion, sweating, shakiness, or fainting.",
            "Sudden vision changes, chest pain, or non-healing foot ulcers.",
        ],
    },
    "hypertension": {
        "id": "hypertension",
        "name": "Hypertension (High Blood Pressure)",
        "keywords": ["hypertension", "htn", "high blood pressure", "elevated blood pressure"],
        "overview": "Persistently elevated force of blood pushing against artery walls, forcing the heart to pump harder.",
        "why_it_matters": "Often symptomless ('silent'), but long-term control sharply reduces risks of stroke, heart attack, heart failure, and kidney disease.",
        "best_treatments": [
            "First-line antihypertensives tailored to patient profile: ACE inhibitors (e.g., Lisinopril), ARBs (e.g., Losartan), calcium channel blockers (e.g., Amlodipine), or thiazide diuretics.",
            "Validated home blood pressure cuff logging (morning and evening seated readings after 5 minutes of rest).",
            "DASH-style eating pattern and sodium moderation (<1,500-2,300 mg/day).",
        ],
        "home_remedies": [
            "Eat potassium-rich whole foods (spinach, bananas, avocado, beans) *only if* kidney function is normal and not restricted by your doctor.",
            "Practice slow diaphragmatic breathing (5-10 minutes twice daily) and regular brisk walking.",
            "Hibiscus tea (1-2 cups/day) and beetroot juice have mild clinical evidence for modest blood pressure support.",
            "Limit added table salt; season food with garlic, lemon, turmeric, and herbs instead.",
        ],
        "things_to_avoid": [
            "Over-the-counter decongestants (pseudoephedrine/phenylephrine) and frequent NSAIDs (ibuprofen, naproxen), which raise BP.",
            "Excessive sodium (processed snacks, canned soups, pickles) and heavy alcohol intake.",
            "Abruptly stopping prescribed blood pressure medication (can cause rebound spikes).",
        ],
        "red_flags": [
            "Blood pressure >= 180/120 mmHg, especially with chest pain, shortness of breath, severe headache, vision changes, or numbness/weakness.",
        ],
    },
    "hyperlipidemia": {
        "id": "hyperlipidemia",
        "name": "Hyperlipidemia / Dyslipidemia (High Cholesterol)",
        "keywords": ["hyperlipidemia", "dyslipidemia", "high cholesterol", "hypercholesterolemia", "ldl", "triglycerides"],
        "overview": "Elevated lipids (LDL cholesterol or triglycerides) circulating in the blood that can gradually deposit into arterial walls.",
        "why_it_matters": "Lowering LDL reduces plaque buildup and lowers long-term cardiovascular event risk.",
        "best_treatments": [
            "Statins (e.g., Atorvastatin, Rosuvastatin) as the gold standard for cardiovascular risk reduction; Ezetimibe or PCSK9 therapies if targets are not met.",
            "Repeat fasting lipid panel 6-12 weeks after starting or adjusting therapy.",
            "Mediterranean-style diet replacing saturated/trans fats with unsaturated fats.",
        ],
        "home_remedies": [
            "Eat 25-35g of daily fiber—especially beta-glucan from steel-cut oats, barley, psyllium husk, and legumes, which bind bile acids.",
            "Swap butter/ghee/fatty red meat for extra-virgin olive oil, walnuts, almonds, chia seeds, and fatty fish (salmon/mackerel).",
            "Add plant sterol-rich foods and green tea.",
        ],
        "things_to_avoid": [
            "Trans fats (hydrogenated oils, commercial fried snacks), processed meats, and excess refined sugar (which spikes triglycerides).",
            "Grapefruit juice if taking Atorvastatin or Simvastatin.",
        ],
        "red_flags": [
            "New crushing chest pain, jaw/arm pain, or severe unexplained muscle pain with dark urine while on a statin.",
        ],
    },
    "anemia": {
        "id": "anemia",
        "name": "Iron-Deficiency Anemia / Low Hemoglobin",
        "keywords": ["anemia", "iron deficiency", "low hemoglobin", "low ferritin", "microcytic"],
        "overview": "Reduced hemoglobin or red blood cell capacity to carry oxygen to tissues, commonly caused by depleted iron stores.",
        "why_it_matters": "Restoring iron stores relieves fatigue, brain fog, palpitations, and shortness of breath on exertion—while investigating *why* iron became low.",
        "best_treatments": [
            "Oral iron supplementation (e.g., Ferrous Sulfate or Ferrous Bisglycinate, often dosed every other day for better absorption and fewer GI side effects) for 3-6 months to replenish ferritin.",
            "Investigate root cause (dietary gap, heavy menstrual bleeding, GI blood loss, or celiac malabsorption); IV iron if oral therapy is not tolerated.",
            "Recheck CBC and ferritin in 4-8 weeks.",
        ],
        "home_remedies": [
            "Pair iron-rich foods (lentils, spinach, chickpeas, pumpkin seeds, lean red meat) with Vitamin C (lemon juice, bell peppers, oranges, amla) to boost absorption.",
            "Cook acidic foods occasionally in cast-iron cookware.",
            "Space tea, coffee, milk, and calcium supplements at least 2 hours away from iron-rich meals or iron pills.",
        ],
        "things_to_avoid": [
            "Taking iron pills alongside coffee, black/green tea, milk, antacids, or thyroid medication.",
            "Self-treating indefinitely without checking whether B12/folate or bleeding is involved.",
        ],
        "red_flags": [
            "Chest pain, fainting, severe shortness of breath at rest, black/tarry stools, or vomiting blood.",
        ],
    },
    "hypothyroidism": {
        "id": "hypothyroidism",
        "name": "Hypothyroidism (Underactive Thyroid)",
        "keywords": ["hypothyroidism", "underactive thyroid", "elevated tsh", "hashimoto", "levothyroxine"],
        "overview": "The thyroid gland produces insufficient thyroid hormone, slowing down metabolism, energy levels, temperature regulation, and digestion.",
        "why_it_matters": "Consistent hormone replacement restores normal metabolism, mood, cholesterol balance, and heart health.",
        "best_treatments": [
            "Levothyroxine (synthetic T4) taken daily on an empty stomach with plain water 30-60 minutes before breakfast.",
            "TSH recheck 6-8 weeks after dose changes until stabilized, then every 6-12 months.",
        ],
        "home_remedies": [
            "Maintain consistent morning medication timing and a balanced diet with selenium-rich foods (1-2 Brazil nuts/day, eggs, sunflower seeds) and zinc.",
            "Prioritize gentle regular exercise and 7-9 hours of sleep to support energy and mood.",
            "High-fiber hydration (prunes, chia, warm water) if experiencing thyroid-related constipation.",
        ],
        "things_to_avoid": [
            "Taking Levothyroxine with coffee, soy milk, calcium, iron supplements, or antacids (blocks absorption—keep 4 hours apart).",
            "High-dose iodine or kelp supplements without medical advice (can worsen autoimmune thyroiditis).",
        ],
        "red_flags": [
            "Severe lethargy, extreme cold intolerance, confusion, very slow heart rate, or facial/leg swelling (myxedema coma signs).",
        ],
    },
    "respiratory_infection": {
        "id": "respiratory_infection",
        "name": "Acute Respiratory Infection / Pneumonia / Bronchitis",
        "keywords": ["pneumonia", "bronchitis", "respiratory infection", "chest infection", "cough", "fever", "infiltrate", "consolidation", "azithromycin", "amoxicillin"],
        "overview": "An infection of the airways or lung air sacs (bacterial or viral) causing inflammation, mucus buildup, cough, and fever.",
        "why_it_matters": "Prompt targeted treatment (antibiotics only if bacterial) and oxygen monitoring prevent complications.",
        "best_treatments": [
            "Complete the full prescribed antibiotic course (e.g., Amoxicillin, Azithromycin, or Doxycycline) if bacterial pneumonia is diagnosed; viral bronchitis is treated supportively.",
            "Antipyretics/analgesics (Acetaminophen/Paracetamol) for fever and chest soreness; prescribed bronchodilators if wheezing.",
            "Monitor temperature and pulse oximetry (SpO2) and follow up if symptoms fail to improve in 48-72 hours.",
        ],
        "home_remedies": [
            "Warm fluids (broth, ginger-honey-lemon tea—avoid honey in infants <1 yr) to thin mucus and soothe throat irritation.",
            "Cool-mist humidifier or warm steam inhalation for 10 minutes to loosen chest congestion.",
            "Rest in a semi-upright position with extra pillows to ease breathing at night; gentle saline nasal rinses.",
        ],
        "things_to_avoid": [
            "Smoking, vaping, dusty air, and stopping prescribed antibiotics early once fever drops.",
            "Suppressing a productive wet cough excessively without clinician advice.",
        ],
        "red_flags": [
            "SpO2 <92%, blue lips/nails, severe shortness of breath, coughing up blood, confusion, or persistent fever >39°C (102.2°F).",
        ],
    },
    "gerd": {
        "id": "gerd",
        "name": "GERD / Acid Reflux / Gastritis",
        "keywords": ["gerd", "acid reflux", "gastritis", "heartburn", "dyspepsia", "omeprazole", "pantoprazole"],
        "overview": "Stomach acid irritates the stomach lining or flows upward into the esophagus, causing burning discomfort, sour taste, or upper abdominal pain.",
        "why_it_matters": "Treating inflammation protects the esophageal lining and rules out ulcers or H. pylori infection.",
        "best_treatments": [
            "Proton pump inhibitors (Omeprazole, Pantoprazole) taken 30 minutes before the first meal for an 4-8 week healing course, or H2 blockers (Famotidine).",
            "Test for H. pylori if gastritis/ulcer symptoms persist.",
        ],
        "home_remedies": [
            "Eat smaller, more frequent meals and stay upright for at least 2-3 hours after eating.",
            "Elevate the head of your bed by 15-20 cm (or use a wedge pillow) and sleep on your left side.",
            "Soothing foods: oatmeal, bananas, ginger tea, chamomile tea, non-citrus fruits.",
        ],
        "things_to_avoid": [
            "Trigger foods: spicy/greasy meals, peppermint, chocolate, tomatoes, citrus, caffeine, and carbonated sodas.",
            "NSAID painkillers (ibuprofen, aspirin, naproxen) on an empty stomach—they erode stomach lining.",
        ],
        "red_flags": [
            "Trouble or pain swallowing, unintentional weight loss, vomiting blood/coffee-ground material, black stools, or chest pain radiating to arm/jaw.",
        ],
    },
    "vitamin_d_deficiency": {
        "id": "vitamin_d_deficiency",
        "name": "Vitamin D Deficiency",
        "keywords": ["vitamin d deficiency", "low vitamin d", "hypovitaminosis d", "cholecalciferol"],
        "overview": "Insufficient Vitamin D levels impair calcium absorption, bone mineralization, muscle strength, and immune resilience.",
        "why_it_matters": "Correcting deficiency prevents bone thinning (osteopenia/osteoporosis) and muscle aches.",
        "best_treatments": [
            "Doctor-guided Vitamin D3 (cholecalciferol) repletion (daily or weekly loading dose depending on level) taken with a fat-containing meal.",
            "Recheck 25-OH Vitamin D after 3 months.",
        ],
        "home_remedies": [
            "Safe morning/late-afternoon sunlight exposure (10-20 minutes on arms/legs depending on skin tone and UV index).",
            "Dietary sources: fortified milk/plant milk, egg yolks, UV-exposed mushrooms, fatty fish.",
        ],
        "things_to_avoid": [
            "Megadosing Vitamin D indefinitely without lab rechecks (risk of hypercalcemia/kidney stones).",
        ],
        "red_flags": [
            "Nausea, excessive thirst, frequent urination, or confusion from excessive supplementation.",
        ],
    },
    "ckd": {
        "id": "ckd",
        "name": "Reduced Kidney Function / CKD Watch",
        "keywords": ["chronic kidney", "ckd", "renal insufficiency", "elevated creatinine", "low egfr"],
        "overview": "Gradual reduction in the kidneys' ability to filter waste and balance fluids and electrolytes.",
        "why_it_matters": "Early blood pressure, glucose, and medication adjustments preserve remaining kidney function.",
        "best_treatments": [
            "Tight blood pressure and diabetes control; kidney-protective agents (ACEi/ARB, SGLT2 inhibitors) per nephrologist/physician.",
            "Periodic creatinine, eGFR, potassium, and urine albumin-to-creatinine ratio (uACR) checks.",
        ],
        "home_remedies": [
            "Stay steadily hydrated with plain water (unless on fluid restriction) and reduce ultra-processed high-sodium/phosphate foods.",
            "Choose fresh whole foods and moderate protein portions per clinician guidance.",
        ],
        "things_to_avoid": [
            "NSAIDs (ibuprofen, naproxen, diclofenac), which can acutely injure kidneys.",
            "Unregulated herbal remedies, creatine megadoses, or high-potassium salt substitutes without lab review.",
        ],
        "red_flags": [
            "Very little urine output, sudden leg/facial swelling, shortness of breath, or severe confusion.",
        ],
    },
    "fatty_liver": {
        "id": "fatty_liver",
        "name": "Elevated Liver Enzymes / Fatty Liver Watch",
        "keywords": ["fatty liver", "nafld", "masld", "steatosis", "elevated alt", "elevated ast"],
        "overview": "Excess fat accumulation or mild inflammation inside liver cells, commonly associated with metabolic syndrome or medications.",
        "why_it_matters": "Early lifestyle intervention can fully reverse simple fatty liver before scarring develops.",
        "best_treatments": [
            "Gradual weight loss of 5-10% if overweight, lipid/diabetes optimization, and liver ultrasound/FibroScan if persistent.",
            "Review all prescriptions and supplements for hepatotoxicity.",
        ],
        "home_remedies": [
            "Mediterranean diet rich in leafy greens, berries, olive oil, walnuts, and black coffee (1-2 cups/day is linked to lower liver fibrosis).",
            "Consistent aerobic + strength exercise 4-5 days/week.",
        ],
        "things_to_avoid": [
            "Alcohol, high-fructose corn syrup, sugary drinks, and unnecessary acetaminophen/paracetamol overdose.",
        ],
        "red_flags": [
            "Yellowing of eyes/skin (jaundice), severe right-upper abdominal pain, dark tea-colored urine, or abdominal swelling.",
        ],
    },
}

MEDICATIONS_DB: dict[str, dict[str, Any]] = {
    "metformin": {
        "name": "Metformin",
        "class": "Biguanide (Antidiabetic)",
        "aliases": ["metformin", "glucophage", "glycomet"],
        "purpose": "Lowers blood sugar by reducing liver glucose production and improving insulin sensitivity without usually causing weight gain or hypoglycemia alone.",
        "how_to_take": "Take WITH or immediately AFTER meals to reduce stomach upset/diarrhea. Swallow extended-release (ER/XR) tablets whole.",
        "common_side_effects": ["Mild nausea, bloating, loose stools (often improves after 1-2 weeks)", "Metallic taste", "Long-term Vitamin B12 reduction (check B12 yearly)"],
        "serious_warnings": ["Rare lactic acidosis risk—hold temporarily and notify doctor before IV contrast dye scans, severe dehydration, or if eGFR drops <30."],
        "food_avoid": ["Excessive alcohol (raises lactic acidosis and low blood sugar risk)."],
        "missed_dose": "Take as soon as you remember with food; skip if almost time for next dose—never double up.",
    },
    "lisinopril": {
        "name": "Lisinopril",
        "class": "ACE Inhibitor (Blood Pressure / Kidney Protection)",
        "aliases": ["lisinopril", "zestril", "prinivil"],
        "purpose": "Relaxes blood vessels to lower blood pressure, ease heart workload, and protect kidneys in diabetes.",
        "how_to_take": "Take once daily at the same time (with or without food). Stand up slowly during the first few days to avoid dizziness.",
        "common_side_effects": ["Persistent dry tickly cough", "Mild dizziness when standing quickly"],
        "serious_warnings": ["Seek emergency care immediately for swelling of lips, tongue, or throat (angioedema). Avoid during pregnancy."],
        "food_avoid": ["High-potassium salt substitutes (potassium chloride) unless approved by your doctor."],
        "missed_dose": "Take when remembered unless close to next scheduled dose.",
    },
    "losartan": {
        "name": "Losartan",
        "class": "ARB (Angiotensin II Receptor Blocker)",
        "aliases": ["losartan", "cozaar", "losacar"],
        "purpose": "Lowers blood pressure and protects kidneys/heart without the dry cough typical of ACE inhibitors.",
        "how_to_take": "Take once daily at the same time, with or without food.",
        "common_side_effects": ["Mild dizziness", "Fatigue", "Nasal congestion"],
        "serious_warnings": ["Avoid in pregnancy; monitor potassium and kidney function periodically."],
        "food_avoid": ["Excess potassium supplements or potassium-based salt substitutes."],
        "missed_dose": "Take as soon as remembered unless near next dose.",
    },
    "amlodipine": {
        "name": "Amlodipine",
        "class": "Calcium Channel Blocker",
        "aliases": ["amlodipine", "norvasc", "amlopress", "amlogard"],
        "purpose": "Relaxes arterial smooth muscle to lower blood pressure and prevent chest angina.",
        "how_to_take": "Take once daily at the same time, with or without food.",
        "common_side_effects": ["Ankle or foot swelling (edema)", "Warm flushing", "Mild headache"],
        "serious_warnings": ["Report worsening shortness of breath or severe dizziness."],
        "food_avoid": ["Limit heavy alcohol which can compound blood-pressure drops."],
        "missed_dose": "Take if >12 hours remain before next dose; otherwise skip.",
    },
    "atorvastatin": {
        "name": "Atorvastatin",
        "class": "Statin (Lipid-Lowering)",
        "aliases": ["atorvastatin", "lipitor", "atorva", "tonact"],
        "purpose": "Blocks liver cholesterol synthesis to lower LDL cholesterol and stabilize arterial plaque.",
        "how_to_take": "Take once daily (any consistent time; evening is classic, though Atorvastatin works at any hour), with or without food.",
        "common_side_effects": ["Mild muscle ache", "Mild GI upset", "Transient liver enzyme bump"],
        "serious_warnings": ["Report severe, unusual muscle weakness/pain or dark brown urine promptly. Avoid in pregnancy."],
        "food_avoid": ["Large quantities of grapefruit or grapefruit juice (increases statin blood levels)."],
        "missed_dose": "Take when remembered if same day; skip if next day.",
    },
    "rosuvastatin": {
        "name": "Rosuvastatin",
        "class": "Statin (Lipid-Lowering)",
        "aliases": ["rosuvastatin", "crestor", "rosuvas"],
        "purpose": "Potently lowers LDL cholesterol and triglycerides while modestly supporting HDL.",
        "how_to_take": "Take once daily with or without food. Keep 2 hours apart from aluminum/magnesium antacids.",
        "common_side_effects": ["Mild headache", "Mild muscle soreness"],
        "serious_warnings": ["Report unexplained muscle tenderness or dark urine."],
        "food_avoid": ["Excess alcohol (protects liver)."],
        "missed_dose": "Take when remembered unless close to next dose.",
    },
    "levothyroxine": {
        "name": "Levothyroxine",
        "class": "Thyroid Hormone Replacement",
        "aliases": ["levothyroxine", "synthroid", "thyronorm", "eltroxin"],
        "purpose": "Replaces missing natural T4 thyroid hormone to normalize metabolism, energy, and TSH.",
        "how_to_take": "Take first thing in the morning on an EMPTY stomach with a full glass of plain water, 30-60 minutes BEFORE breakfast or coffee.",
        "common_side_effects": ["Usually none at proper dose; excess dose causes racing heart, tremors, sweating, or insomnia."],
        "serious_warnings": ["Report chest pain or palpitations, especially if starting therapy with heart history."],
        "food_avoid": ["Space at least 4 hours from calcium, iron pills, soy, high-fiber supplements, and antacids."],
        "missed_dose": "Take as soon as remembered on an empty stomach, or check prescriber instructions.",
    },
    "ferrous_sulfate": {
        "name": "Ferrous Sulfate (Iron Supplement)",
        "class": "Oral Iron Replacement",
        "aliases": ["ferrous sulfate", "ferrous sulphate", "iron supplement", "ferrous bisglycinate", "orofer", "fefol"],
        "purpose": "Replenishes body iron stores needed to build hemoglobin and relieve anemia.",
        "how_to_take": "Best absorbed on an empty stomach with water or Vitamin C (orange/lemon juice). If nauseated, take with a small non-dairy snack.",
        "common_side_effects": ["Dark/greenish-black stools (harmless)", "Constipation", "Mild stomach cramping"],
        "serious_warnings": ["Keep strictly out of reach of children (iron overdose is dangerous)."],
        "food_avoid": ["Tea, coffee, dairy/calcium, and antacids within 2 hours of dose (blocks iron absorption)."],
        "missed_dose": "Take when remembered unless close to next dose.",
    },
    "azithromycin": {
        "name": "Azithromycin",
        "class": "Macrolide Antibiotic",
        "aliases": ["azithromycin", "zithromax", "azee", "azithral"],
        "purpose": "Treats bacterial respiratory and soft-tissue infections by stopping bacterial protein synthesis.",
        "how_to_take": "Take once daily as prescribed and FINISH the entire course even if you feel better after 2 days.",
        "common_side_effects": ["Loose stools", "Mild nausea", "Abdominal cramps"],
        "serious_warnings": ["Seek care for severe watery diarrhea, rash/hives, or palpitations (QT prolongation risk)."],
        "food_avoid": ["Space 2 hours from aluminum/magnesium antacids."],
        "missed_dose": "Take as soon as remembered; complete all remaining tablets.",
    },
    "amoxicillin": {
        "name": "Amoxicillin / Amoxicillin-Clavulanate",
        "class": "Penicillin-Class Antibiotic",
        "aliases": ["amoxicillin", "augmentin", "amoxyclav", "mox"],
        "purpose": "Kills susceptible bacteria causing chest, ear, sinus, throat, or urinary infections.",
        "how_to_take": "Space doses evenly (e.g., every 8 or 12 hours). Take Amoxicillin-Clavulanate at the START of a meal to reduce stomach upset.",
        "common_side_effects": ["Mild diarrhea", "Nausea", "Oral/vaginal yeast overgrowth"],
        "serious_warnings": ["DO NOT take if allergic to penicillin/cephalosporins. Seek urgent care for hives, wheezing, or facial swelling."],
        "food_avoid": ["Stay hydrated; consider yogurt/probiotics spaced 2 hours away."],
        "missed_dose": "Take as soon as remembered; do not double up.",
    },
    "omeprazole": {
        "name": "Omeprazole / Pantoprazole (PPI)",
        "class": "Proton Pump Inhibitor",
        "aliases": ["omeprazole", "pantoprazole", "prilosec", "pan-40", "pan 40", "rabeprazole", "esomeprazole"],
        "purpose": "Reduces stomach acid production to heal acid reflux, gastritis, and ulcers.",
        "how_to_take": "Take 30-45 minutes BEFORE breakfast with water. Swallow delayed-release capsules/tablets whole.",
        "common_side_effects": ["Mild headache", "Gas or mild constipation"],
        "serious_warnings": ["Long-term (>1 year) continuous use should be reviewed by a doctor (B12, magnesium, bone density)."],
        "food_avoid": ["Spicy, acidic, or late-night heavy meals."],
        "missed_dose": "Take before next meal or skip if close to next scheduled dose.",
    },
    "ibuprofen": {
        "name": "Ibuprofen (NSAID)",
        "class": "Non-Steroidal Anti-Inflammatory Drug",
        "aliases": ["ibuprofen", "advil", "motrin", "brufen", "naproxen", "diclofenac"],
        "purpose": "Reduces fever, pain, and inflammation.",
        "how_to_take": "Always take WITH food or milk at the lowest effective dose for the shortest duration.",
        "common_side_effects": ["Stomach irritation", "Heartburn"],
        "serious_warnings": ["Avoid in stomach ulcers, kidney impairment, uncontrolled hypertension, or late pregnancy."],
        "food_avoid": ["Alcohol (raises GI bleeding risk)."],
        "missed_dose": "Used as needed; do not exceed daily maximum.",
    },
    "acetaminophen": {
        "name": "Acetaminophen / Paracetamol",
        "class": "Analgesic & Antipyretic",
        "aliases": ["acetaminophen", "paracetamol", "tylenol", "dolo", "crocin", "calpol"],
        "purpose": "Relieves mild-to-moderate pain and reduces fever gently on the stomach.",
        "how_to_take": "Take with or without food; check all cold/flu meds so total daily dose stays safely below 3,000-4,000 mg (lower if liver disease).",
        "common_side_effects": ["Minimal at recommended doses"],
        "serious_warnings": ["Overdose causes severe liver injury; avoid combining multiple paracetamol-containing brands."],
        "food_avoid": ["Avoid alcohol to protect the liver."],
        "missed_dose": "Used as needed; keep doses 4-6 hours apart.",
    },
    "vitamin_d3": {
        "name": "Vitamin D3 (Cholecalciferol)",
        "class": "Fat-Soluble Vitamin Supplement",
        "aliases": ["vitamin d3", "cholecalciferol", "vitamin d", "d3"],
        "purpose": "Restores Vitamin D levels for bone strength, calcium balance, and immune function.",
        "how_to_take": "Take WITH your largest or fat-containing meal for dramatically better absorption.",
        "common_side_effects": ["Usually none at standard doses"],
        "serious_warnings": ["Excessive chronic intake raises blood calcium."],
        "food_avoid": ["None."],
        "missed_dose": "Take with your next meal.",
    },
}

DRUG_INTERACTIONS: list[dict[str, Any]] = [
    {
        "drugs": ("levothyroxine", "ferrous_sulfate"),
        "severity": "moderate",
        "title": "Absorption Blocking: Levothyroxine + Iron",
        "detail": "Iron binds to Levothyroxine in the gut and reduces thyroid hormone absorption.",
        "recommendation": "Separate Levothyroxine (early morning empty stomach) and Ferrous Sulfate by at least 4 hours.",
    },
    {
        "drugs": ("lisinopril", "ibuprofen"),
        "severity": "high",
        "title": "Kidney & Blood Pressure Risk: ACE Inhibitor + NSAID",
        "detail": "Ibuprofen/NSAIDs reduce kidney blood flow and blunt Lisinopril's blood-pressure lowering effect.",
        "recommendation": "Avoid routine NSAIDs; ask your doctor whether Acetaminophen/Paracetamol is safer for pain/fever.",
    },
    {
        "drugs": ("losartan", "ibuprofen"),
        "severity": "high",
        "title": "Kidney & Blood Pressure Risk: ARB + NSAID",
        "detail": "NSAIDs counteract Losartan and increase risk of acute kidney strain, especially if dehydrated.",
        "recommendation": "Avoid frequent NSAIDs and check kidney function if pain therapy is needed.",
    },
    {
        "drugs": ("metformin", "ibuprofen"),
        "severity": "moderate",
        "title": "Renal Caution: Metformin + Frequent NSAIDs",
        "detail": "If NSAIDs temporarily impair kidney filtration, Metformin can accumulate.",
        "recommendation": "Keep well hydrated and avoid prolonged NSAID use without checking creatinine/eGFR.",
    },
    {
        "drugs": ("atorvastatin", "azithromycin"),
        "severity": "low",
        "title": "Monitor Muscle Symptoms: Statin + Macrolide",
        "detail": "Short-course Azithromycin is generally safer than Clarithromycin with statins, though mild muscle ache monitoring is prudent.",
        "recommendation": "Report any unusual muscle pain or weakness during the antibiotic course.",
    },
    {
        "drugs": ("omeprazole", "ferrous_sulfate"),
        "severity": "moderate",
        "title": "Reduced Iron Absorption: PPI + Iron",
        "detail": "Lower stomach acid from Omeprazole/Pantoprazole decreases non-heme iron absorption.",
        "recommendation": "Take Ferrous Sulfate with Vitamin C (e.g., orange/lemon water) and discuss monitoring ferritin.",
    },
    {
        "drugs": ("omeprazole", "levothyroxine"),
        "severity": "moderate",
        "title": "Reduced Absorption: PPI + Levothyroxine",
        "detail": "Reduced gastric acid can modestly reduce Levothyroxine tablet dissolution.",
        "recommendation": "Take Levothyroxine 30-60 minutes before breakfast and keep consistent spacing.",
    },
]


# ---------------------------------------------------------------------------
# PDF Extraction & Clinical Parsing
# ---------------------------------------------------------------------------


def extract_text_from_pdf(pdf_bytes: bytes) -> dict[str, Any]:
    """Extract text and basic metadata from a PDF using PyMuPDF with pypdf fallback."""
    if not pdf_bytes:
        raise ValueError("Uploaded file is empty.")

    pages_text: list[str] = []
    metadata: dict[str, Any] = {}
    page_count = 0

    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        page_count = len(doc)
        metadata = {k: str(v) for k, v in (doc.metadata or {}).items() if v}
        for idx, page in enumerate(doc):
            text = page.get_text("text") or ""
            pages_text.append(f"--- Page {idx + 1} ---\n{text.strip()}")
        doc.close()
    except Exception:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        page_count = len(reader.pages)
        for idx, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            pages_text.append(f"--- Page {idx + 1} ---\n{text.strip()}")

    full_text = "\n\n".join(pages_text).strip()
    if len(re.sub(r"---\s*Page\s*\d+\s*---", "", full_text).strip()) < 15:
        raise ValueError(
            "Could not extract readable text from this PDF (it may be a scanned image without OCR). "
            "Please upload a text-selectable medical PDF or sample report."
        )

    return {
        "page_count": page_count,
        "metadata": metadata,
        "text": full_text,
    }


def _extract_patient_info(text: str) -> dict[str, str]:
    """Extract common patient header fields from clinical report text."""
    info: dict[str, str] = {}
    patterns = {
        "name": r"(?:patient\s*name|name)\s*[:\-]\s*([A-Za-z][A-Za-z\s\.]{1,40})(?:\n|$|\||Age)",
        "age": r"(?:age)\s*[:\-]\s*(\d{1,3}\s*(?:years?|yrs?|y)?)",
        "gender": r"(?:sex|gender)\s*[:\-]\s*(Male|Female|Other|M|F)\b",
        "date": r"(?:report\s*date|date|collected\s*on)\s*[:\-]\s*([A-Za-z0-9,\-\/\s]{4,25})(?:\n|$)",
        "physician": r"(?:physician|doctor|referred\s*by|attending)\s*[:\-]\s*([A-Za-z\.\s]{3,45})(?:\n|$)",
    }
    for key, pattern in patterns.items():
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            val = re.sub(r"\s+", " ", m.group(1)).strip(" :|-")
            if val:
                info[key] = val
    return info


def _evaluate_labs(text: str) -> list[dict[str, Any]]:
    """Extract numeric clinical markers and compare them with reference ranges."""
    findings: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for lab in LAB_DEFINITIONS:
        if lab["id"] in seen_ids:
            continue
        for pat in lab["patterns"]:
            match = re.search(pat, text, re.IGNORECASE)
            if not match:
                continue
            try:
                value = float(match.group(1))
            except (ValueError, IndexError):
                continue

            seen_ids.add(lab["id"])
            nmin = lab["normal_min"]
            nmax = lab["normal_max"]
            bmax = lab["borderline_max"]

            if value < nmin:
                status = "low"
                interpretation = lab["low_note"]
            elif value <= nmax:
                status = "normal"
                interpretation = "Within standard healthy reference range."
            elif value <= bmax:
                status = "borderline"
                interpretation = lab["high_note"]
            else:
                status = "high"
                interpretation = lab["high_note"]

            findings.append(
                {
                    "id": lab["id"],
                    "name": lab["name"],
                    "value": value,
                    "unit": lab["unit"],
                    "reference_range": f"{nmin:g} – {nmax:g} {lab['unit']}",
                    "status": status,
                    "interpretation": interpretation,
                    "linked_condition": lab["linked_condition"],
                }
            )
            break

    return findings


def _detect_medications(text: str) -> list[dict[str, Any]]:
    """Detect known medications plus custom dose-pattern prescriptions from report text."""
    lowered = text.lower()
    detected: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    for med_key, med in MEDICATIONS_DB.items():
        matched_alias = None
        for alias in med["aliases"]:
            if re.search(rf"\b{re.escape(alias)}\b", lowered):
                matched_alias = alias
                break
        if matched_alias:
            seen_keys.add(med_key)
            dose_match = re.search(
                rf"\b{re.escape(matched_alias)}[^\n]{{0,55}}?(\d+(?:\.\d+)?\s*(?:mg|mcg|g|iu|ml)[^\n]{{0,45}})",
                text,
                re.IGNORECASE,
            )
            detected_sig = dose_match.group(1).strip() if dose_match else "As prescribed in report"
            detected.append(
                {
                    "id": med_key,
                    "name": med["name"],
                    "class": med["class"],
                    "detected_dosage": detected_sig,
                    "purpose": med["purpose"],
                    "how_to_take": med["how_to_take"],
                    "common_side_effects": med["common_side_effects"],
                    "serious_warnings": med["serious_warnings"],
                    "food_avoid": med["food_avoid"],
                    "missed_dose": med["missed_dose"],
                }
            )

    # Generic fallback pattern for unlisted prescriptions like "DrugName 25 mg once daily"
    generic_matches = re.findall(
        r"\b([A-Z][a-z]{3,22})\s+(\d+(?:\.\d+)?\s*(?:mg|mcg|iu))\b([^\n]{0,35})",
        text,
    )
    known_aliases = {a for m in MEDICATIONS_DB.values() for a in m["aliases"]}
    for drug_name, strength, tail in generic_matches:
        d_low = drug_name.lower()
        if d_low in known_aliases or d_low in seen_keys or d_low in {"hemoglobin", "ferritin", "glucose", "creatinine", "vitamin"}:
            continue
        seen_keys.add(d_low)
        detected.append(
            {
                "id": d_low,
                "name": drug_name,
                "class": "Detected Prescription Medication",
                "detected_dosage": f"{strength}{tail}".strip(),
                "purpose": "Medication identified in your uploaded document. Verify exact indication with your prescribing clinician.",
                "how_to_take": "Follow the exact dosing schedule written on your prescription label.",
                "common_side_effects": ["Monitor for new rash, stomach upset, or dizziness after starting."],
                "serious_warnings": ["Seek urgent care for allergic reactions (hives, breathing trouble, facial swelling)."],
                "food_avoid": ["Check pharmacy label for alcohol, dairy, or empty-stomach instructions."],
                "missed_dose": "Take when remembered unless close to the next scheduled dose.",
            }
        )

    return detected


def _detect_conditions(text: str, labs: list[dict[str, Any]], meds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Infer relevant medical conditions from clinical text, abnormal labs, and medications."""
    lowered = text.lower()
    matched_ids: list[str] = []

    for cid, cond in CONDITIONS_DB.items():
        if any(re.search(rf"\b{re.escape(kw)}\b", lowered) for kw in cond["keywords"]):
            matched_ids.append(cid)

    for lab in labs:
        if lab["status"] != "normal" and lab["linked_condition"] not in matched_ids:
            matched_ids.append(lab["linked_condition"])

    med_to_cond = {
        "metformin": "type_2_diabetes",
        "lisinopril": "hypertension",
        "losartan": "hypertension",
        "amlodipine": "hypertension",
        "atorvastatin": "hyperlipidemia",
        "rosuvastatin": "hyperlipidemia",
        "levothyroxine": "hypothyroidism",
        "ferrous_sulfate": "anemia",
        "azithromycin": "respiratory_infection",
        "amoxicillin": "respiratory_infection",
        "omeprazole": "gerd",
        "vitamin_d3": "vitamin_d_deficiency",
    }
    for med in meds:
        cid = med_to_cond.get(med["id"])
        if cid and cid not in matched_ids:
            matched_ids.append(cid)

    return [CONDITIONS_DB[cid] for cid in matched_ids if cid in CONDITIONS_DB]


def check_medication_interactions(
    medication_names: list[str],
    allergies: list[str] | None = None,
    conditions: list[str] | None = None,
) -> dict[str, Any]:
    """Check drug-drug interactions, allergy flags, and condition precautions."""
    normalized_ids: set[str] = set()
    for raw in medication_names:
        rlow = raw.strip().lower()
        if not rlow:
            continue
        matched = False
        for key, med in MEDICATIONS_DB.items():
            if rlow == key or any(alias in rlow for alias in med["aliases"]):
                normalized_ids.add(key)
                matched = True
                break
        if not matched:
            normalized_ids.add(rlow)

    interactions: list[dict[str, Any]] = []
    for rule in DRUG_INTERACTIONS:
        d1, d2 = rule["drugs"]
        if d1 in normalized_ids and d2 in normalized_ids:
            interactions.append(
                {
                    "severity": rule["severity"],
                    "drugs": [MEDICATIONS_DB[d1]["name"], MEDICATIONS_DB[d2]["name"]],
                    "title": rule["title"],
                    "detail": rule["detail"],
                    "recommendation": rule["recommendation"],
                }
            )

    allergy_alerts: list[dict[str, str]] = []
    for allergy in allergies or []:
        alow = allergy.strip().lower()
        if not alow:
            continue
        if "penicillin" in alow and "amoxicillin" in normalized_ids:
            allergy_alerts.append(
                {
                    "severity": "high",
                    "title": "Penicillin Allergy Alert: Amoxicillin",
                    "detail": "Patient allergy profile lists Penicillin, and Amoxicillin is a penicillin-class antibiotic.",
                    "recommendation": "Do NOT take Amoxicillin—contact your doctor immediately for a non-penicillin alternative.",
                }
            )
        elif "nsaid" in alow or "ibuprofen" in alow or "aspirin" in alow:
            if "ibuprofen" in normalized_ids:
                allergy_alerts.append(
                    {
                        "severity": "high",
                        "title": "NSAID Allergy Alert: Ibuprofen",
                        "detail": "Active medication matches reported NSAID/Ibuprofen sensitivity.",
                        "recommendation": "Stop/avoid NSAIDs and verify safe pain alternatives with your physician.",
                    }
                )
        for med_id in normalized_ids:
            if alow in med_id:
                allergy_alerts.append(
                    {
                        "severity": "high",
                        "title": f"Direct Allergy Match: {med_id.title()}",
                        "detail": f"Listed allergy '{allergy}' directly matches an active medication.",
                        "recommendation": "Hold and verify immediately with your prescribing doctor or pharmacist.",
                    }
                )

    condition_precautions: list[str] = []
    cond_text = " ".join(conditions or []).lower()
    if ("kidney" in cond_text or "ckd" in cond_text or "creatinine" in cond_text) and "ibuprofen" in normalized_ids:
        condition_precautions.append("Kidney precaution: Avoid Ibuprofen/NSAIDs when kidney function is reduced.")
    if ("ulcer" in cond_text or "gerd" in cond_text or "gastritis" in cond_text) and "ibuprofen" in normalized_ids:
        condition_precautions.append("Stomach precaution: Ibuprofen irritates gastric mucosa and worsens GERD/gastritis.")
    if ("liver" in cond_text or "alt" in cond_text) and "acetaminophen" in normalized_ids:
        condition_precautions.append("Liver precaution: Keep Acetaminophen/Paracetamol doses conservative and avoid alcohol.")

    return {
        "checked_count": len(medication_names),
        "interactions": interactions,
        "allergy_alerts": allergy_alerts,
        "condition_precautions": condition_precautions,
    }


def _build_summary(
    patient_info: dict[str, str],
    labs: list[dict[str, Any]],
    conditions: list[dict[str, Any]],
    meds: list[dict[str, Any]],
    interactions: dict[str, Any],
    filename: str,
    page_count: int,
) -> dict[str, Any]:
    """Assemble a clear, patient-friendly executive summary of the PDF."""
    abnormal_labs = [l for l in labs if l["status"] != "normal"]
    normal_labs = [l for l in labs if l["status"] == "normal"]

    highlights: list[str] = []
    if conditions:
        cond_names = ", ".join(c["name"] for c in conditions)
        highlights.append(f"Primary clinical areas identified: {cond_names}.")
    if abnormal_labs:
        ab_str = "; ".join(f"{l['name']}: {l['value']:g} {l['unit']} ({l['status'].upper()})" for l in abnormal_labs[:5])
        highlights.append(f"Out-of-range measurements requiring attention: {ab_str}.")
    elif labs:
        highlights.append("All parsed lab/vital parameters fall within standard reference ranges.")
    else:
        highlights.append("Qualitative clinical document parsed; review the Disease Guide and Medication tabs for guidance.")

    if meds:
        highlights.append(f"{len(meds)} medication(s) detected: {', '.join(m['name'] for m in meds)}.")

    total_alerts = len(interactions["interactions"]) + len(interactions["allergy_alerts"])
    if total_alerts > 0:
        highlights.append(f"Medication Safety Check flagged {total_alerts} interaction/allergy alert(s) to discuss with your doctor.")

    overview_paragraph = (
        f"Analyzed '{filename}' ({page_count} page{'s' if page_count != 1 else ''}). "
        + (
            f"The report points toward {', '.join(c['name'] for c in conditions)}. "
            if conditions
            else "Review the extracted clinical details below. "
        )
        + (
            f"There are {len(abnormal_labs)} abnormal marker(s) and {len(normal_labs)} normal marker(s) detected, "
            if labs
            else ""
        )
        + (
            f"along with {len(meds)} active medication(s) loaded into your Medication Expert panel."
            if meds
            else "You can also add your daily medications in the Medication Expert tab for timing and interaction checks."
        )
    )

    return {
        "headline": conditions[0]["name"] if conditions else "Medical Report Clinical Summary",
        "overview": overview_paragraph,
        "highlights": highlights,
        "abnormal_count": len(abnormal_labs),
        "normal_count": len(normal_labs),
        "medication_count": len(meds),
        "condition_count": len(conditions),
        "patient_info": patient_info,
    }


async def _optional_gemini_enrichment(
    text: str,
    summary: dict[str, Any],
    api_key: str | None,
) -> str | None:
    """Optionally enrich PDF analysis using Gemini API if user supplies an API key."""
    key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
    if not key:
        return None

    prompt = (
        "You are a warm, thorough personal doctor assistant helping a patient understand their medical PDF. "
        "Provide a concise plain-English clinical synthesis covering: (1) Key Takeaways, (2) What each abnormal finding means, "
        "(3) Questions to ask their doctor, and (4) Safe supportive daily habits. Remind them not to alter prescriptions without consulting their doctor.\n\n"
        f"Structured findings already extracted: {summary['highlights']}\n\n"
        f"Report excerpt:\n{text[:7000]}"
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={key}"
    try:
        async with httpx.AsyncClient(timeout=18.0) as client:
            resp = await client.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            if resp.status_code == 200:
                data = resp.json()
                return data["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        return None
    return None


async def analyze_medical_pdf(
    pdf_bytes: bytes,
    filename: str = "medical_report.pdf",
    allergies: list[str] | None = None,
    gemini_api_key: str | None = None,
) -> dict[str, Any]:
    """Full pipeline: extract PDF -> parse patient/labs/meds/conditions -> interactions -> summary."""
    extracted = extract_text_from_pdf(pdf_bytes)
    text = extracted["text"]

    patient_info = _extract_patient_info(text)
    labs = _evaluate_labs(text)
    meds = _detect_medications(text)
    conditions = _detect_conditions(text, labs, meds)
    interactions = check_medication_interactions(
        [m["name"] for m in meds],
        allergies=allergies,
        conditions=[c["name"] for c in conditions],
    )
    summary = _build_summary(
        patient_info=patient_info,
        labs=labs,
        conditions=conditions,
        meds=meds,
        interactions=interactions,
        filename=filename,
        page_count=extracted["page_count"],
    )

    ai_synthesis = await _optional_gemini_enrichment(text, summary, gemini_api_key)

    return {
        "filename": filename,
        "page_count": extracted["page_count"],
        "summary": summary,
        "labs": labs,
        "conditions": conditions,
        "medications": meds,
        "interactions": interactions,
        "ai_synthesis": ai_synthesis,
        "raw_text": text,
    }


async def generate_doctor_reply(
    question: str,
    report_context: dict[str, Any] | None = None,
    patient_profile: dict[str, Any] | None = None,
    gemini_api_key: str | None = None,
) -> dict[str, Any]:
    """Personal Doctor Assistant conversational response grounded in uploaded PDF & patient profile."""
    q = question.strip()
    q_low = q.lower()
    profile = patient_profile or {}
    context = report_context or {}

    meds = context.get("medications") or profile.get("medications") or []
    conditions = context.get("conditions") or []
    labs = context.get("labs") or []
    allergies = profile.get("allergies") or []

    # Optional LLM path if user supplied a Gemini API key
    key = (gemini_api_key or os.getenv("GEMINI_API_KEY", "")).strip()
    if key:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={key}"
        system_ctx = (
            "You are MedControl Personal Doctor Assistant—empathetic, structured, evidence-based, and safety-conscious. "
            "Use the patient's uploaded PDF summary, lab results, conditions, medications, and allergies below to answer directly. "
            "Always distinguish supportive home care from prescription treatment and include red-flag warnings when relevant.\n\n"
            f"Patient Profile: {profile}\n"
            f"Conditions: {[c.get('name') for c in conditions]}\n"
            f"Abnormal Labs: {[l for l in labs if l.get('status') != 'normal']}\n"
            f"Medications: {[m.get('name') for m in meds]}\n"
            f"Report Summary: {context.get('summary', {}).get('overview', 'None uploaded yet')}\n\n"
            f"Patient Question: {q}"
        )
        try:
            async with httpx.AsyncClient(timeout=18.0) as client:
                resp = await client.post(url, json={"contents": [{"parts": [{"text": system_ctx}]}]})
                if resp.status_code == 200:
                    data = resp.json()
                    text_reply = data["candidates"][0]["content"]["parts"][0]["text"]
                    return {"reply": text_reply, "source": "gemini-2.5-flash"}
        except Exception:
            pass

    # Deterministic, richly grounded clinical assistant fallback (works 100% offline)
    sections: list[str] = []

    # Emergency check first
    emergency_terms = ["chest pain", "can't breathe", "shortness of breath", "fainting", "unconscious", "suicidal", "vomiting blood", "stroke"]
    if any(term in q_low for term in emergency_terms):
        return {
            "source": "clinical-safety-engine",
            "reply": (
                "⚠️ **Urgent Safety Alert:** The symptoms you mentioned (such as chest pain, severe breathing difficulty, fainting, or bleeding) "
                "can signal a medical emergency. Please **call your local emergency services (e.g., 911 / 112) or go to the nearest Emergency Room immediately** "
                "rather than waiting for an online response."
            ),
        }

    # Check if user asks about home remedies / diet / natural care
    if any(w in q_low for w in ["remedy", "remedies", "home", "diet", "food", "eat", "natural", "lifestyle"]):
        if conditions:
            sections.append("### Supportive Home Remedies & Daily Diet Plan")
            for c in conditions[:3]:
                remedies = "\n".join(f"- {r}" for r in c.get("home_remedies", []))
                avoid = "\n".join(f"- {a}" for a in c.get("things_to_avoid", []))
                sections.append(f"**For {c['name']}:**\n{remedies}\n\n*Avoid / Limit:*\n{avoid}")
        else:
            sections.append(
                "### General Evidence-Based Home Care\n"
                "- Prioritize balanced whole foods (vegetables, lean proteins, high-fiber grains), steady hydration, 7-8 hours of sleep, and light daily movement.\n"
                "- Upload your medical PDF in the Command Center so I can tailor home remedies specifically to your labs and medications."
            )

    # Check if user asks about medications or interactions
    if any(w in q_low for w in ["med", "pill", "drug", "tablet", "dose", "interact", "side effect", "take"]):
        med_names = [m["name"] if isinstance(m, dict) else str(m) for m in meds]
        if med_names:
            ix = check_medication_interactions(med_names, allergies=allergies, conditions=[c.get("name", "") for c in conditions])
            sections.append("### Medication Expert Guidance")
            for m in meds[:4]:
                if isinstance(m, dict) and m.get("how_to_take"):
                    sections.append(f"- **{m['name']}**: {m['how_to_take']} *(Avoid: {', '.join(m.get('food_avoid', ['N/A']))})*")
            if ix["interactions"] or ix["allergy_alerts"]:
                sections.append("**Safety Alerts Detected:**")
                for alert in ix["allergy_alerts"] + ix["interactions"]:
                    sections.append(f"- ⚠️ **{alert['title']}**: {alert['recommendation']}")
            else:
                sections.append("- ✅ No high-risk interactions found among your currently listed medications.")
        else:
            sections.append("No medications are currently loaded. Upload a prescription/report PDF or add medications in the **Medication Expert** tab so I can check dosing & interactions.")

    # Check if user asks about labs, summary, disease, or treatment
    if any(w in q_low for w in ["summary", "report", "pdf", "lab", "result", "disease", "explain", "treatment", "diagnos", "abnormal"]) or not sections:
        if context.get("summary"):
            sections.append(f"### Your Report Summary\n{context['summary'].get('overview', '')}")
        abnormal = [l for l in labs if l.get("status") != "normal"]
        if abnormal:
            lines = [f"- **{l['name']}** = `{l['value']} {l['unit']}` (*{l['status'].upper()}*, normal: {l['reference_range']}) — {l['interpretation']}" for l in abnormal]
            sections.append("### Key Lab Findings Explained\n" + "\n".join(lines))
        if conditions:
            for c in conditions[:2]:
                tx = "\n".join(f"- {t}" for t in c.get("best_treatments", [])[:3])
                rf = "; ".join(c.get("red_flags", []))
                sections.append(
                    f"### Understanding {c['name']}\n{c['overview']}\n\n"
                    f"**Best Medical Treatments:**\n{tx}\n\n"
                    f"**When to seek urgent medical care:** {rf}"
                )
        elif not sections:
            sections.append(
                "I'm ready to act as your **Personal Doctor Assistant**. Upload a medical report or prescription PDF on the left, "
                "or tell me your symptoms, lab values, or medication names—and I will explain the condition, best medical treatments, "
                "medication timing/interactions, and safe home remedies."
            )

    sections.append(
        "---\n*Clinical Note: This guidance is educational and based on your provided report details. Always confirm medication changes with your treating physician.*"
    )
    return {"reply": "\n\n".join(sections), "source": "medcontrol-clinical-engine"}
