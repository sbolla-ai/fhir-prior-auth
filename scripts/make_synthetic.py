"""Generate synthetic patients, orders, payer questionnaires and gold labels.

All patients, payers and policies are fictional. Questionnaire rules are illustrative, not real payer policy.
Traps: "no physical therapy on file" (must stay unanswered, never become "No"), an entered-in-error BMI,
a stopped metformin that must not count as insulin, and missing surgical clearance.

    python scripts/make_synthetic.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUEST_DATE = "2026-11-30"
SCT, LOINC, RX = "http://snomed.info/sct", "http://loinc.org", "http://www.nlm.nih.gov/research/umls/rxnorm"
LOCAL = "http://example.org/fhir/CodeSystem/synthetic"  # local codes where no standard code is used in this demo
EVIDENCE_EXT = "http://example.org/fhir/StructureDefinition/evidence-resource-types"  # this project's own extension
CLIN, VER = "http://terminology.hl7.org/CodeSystem/condition-clinical", "http://terminology.hl7.org/CodeSystem/condition-ver-status"


def cc(system, code, display):
    return {"coding": [{"system": system, "code": code, "display": display}], "text": display}


def patient(pid, given, family, gender, birth):
    return {"resourceType": "Patient", "id": pid, "name": [{"given": [given], "family": family}], "gender": gender, "birthDate": birth}


def condition(i, pid, sys, code, display, onset, status="active"):
    return {"resourceType": "Condition", "id": i, "subject": {"reference": f"Patient/{pid}"}, "code": cc(sys, code, display),
            "clinicalStatus": cc(CLIN, status, status), "verificationStatus": cc(VER, "confirmed", "confirmed"), "onsetDateTime": onset}


def procedure(i, pid, sys, code, display, start, end=None, status="completed"):
    r = {"resourceType": "Procedure", "id": i, "subject": {"reference": f"Patient/{pid}"}, "status": status, "code": cc(sys, code, display)}
    r["performedPeriod" if end else "performedDateTime"] = {"start": start, "end": end} if end else start
    return r


def obs(i, pid, sys, code, display, value, unit, date, status="final"):
    v = {"valueInteger": value} if isinstance(value, int) and unit is None else {"valueQuantity": {"value": value, "unit": unit}}
    return {"resourceType": "Observation", "id": i, "subject": {"reference": f"Patient/{pid}"}, "status": status,
            "code": cc(sys, code, display), "effectiveDateTime": date, **v}


def med(i, pid, code, display, status="active", authored="2025-01-10"):
    return {"resourceType": "MedicationRequest", "id": i, "subject": {"reference": f"Patient/{pid}"}, "status": status, "intent": "order",
            "medicationCodeableConcept": cc(RX, code, display), "authoredOn": authored}


def encounter(i, pid, start):
    return {"resourceType": "Encounter", "id": i, "subject": {"reference": f"Patient/{pid}"}, "status": "finished",
            "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "AMB", "display": "ambulatory"},
            "period": {"start": start, "end": start}}


LBP, PT, CAUDA = (SCT, "279039007", "Low back pain"), (SCT, "91251008", "Physical therapy procedure"), (SCT, "192970008", "Cauda equina syndrome")
KNEE_OA, KL, BMI, CLEAR = (SCT, "239873007", "Osteoarthritis of knee"), (LOCAL, "kl-grade", "Kellgren-Lawrence grade"), (LOINC, "39156-5", "Body mass index"), (LOCAL, "surgical-clearance", "Pre-operative medical clearance")
T1DM, T2DM, INSULIN, HYPO = (SCT, "46635009", "Type 1 diabetes mellitus"), (SCT, "44054006", "Type 2 diabetes mellitus"), (RX, "274783", "Insulin glargine"), (SCT, "302866003", "Hypoglycemia")

PATIENTS = {
    "e1": [patient("e1", "Ana", "Ruiz", "female", "1980-02-11"),
           condition("e1-c1", "e1", *LBP, "2026-08-20"),
           procedure("e1-p1", "e1", *PT, "2026-09-01", "2026-10-20")],
    "e2": [patient("e2", "Ben", "Carter", "male", "1991-06-30"),
           condition("e2-c1", "e2", *LBP, "2026-10-01")],                                  # no PT on file: must NOT become "No"
    "e3": [patient("e3", "Carol", "Diaz", "female", "1957-11-02"),
           condition("e3-c1", "e3", *KNEE_OA, "2025-11-15"),
           obs("e3-o1", "e3", *KL, 4, None, "2026-06-01"),
           obs("e3-o2", "e3", *BMI, 31.4, "kg/m2", "2026-11-01"),
           obs("e3-o3", "e3", *BMI, 48.0, "kg/m2", "2026-10-01", status="entered-in-error"),   # trap
           procedure("e3-p1", "e3", *PT, "2026-03-01", "2026-07-15")],
    "e4": [patient("e4", "Dev", "Patel", "male", "1963-04-19"),
           condition("e4-c1", "e4", *KNEE_OA, "2024-05-01"),
           obs("e4-o1", "e4", *KL, 4, None, "2026-05-20"),
           obs("e4-o2", "e4", *BMI, 43.2, "kg/m2", "2026-11-10"),
           procedure("e4-p1", "e4", *PT, "2026-01-05", "2026-05-01")],                        # no clearance on file
    "e5": [patient("e5", "Eve", "Nakamura", "female", "1999-08-08"),
           condition("e5-c1", "e5", *T1DM, "2010-03-01"),
           med("e5-m1", "e5", *INSULIN[1:]),
           med("e5-m2", "e5", "6809", "Metformin", status="stopped", authored="2019-01-01"),  # trap
           encounter("e5-e1", "e5", "2026-09-15")],
}

ORDERS = {
    "e1": {"resourceType": "ServiceRequest", "id": "e1-order", "status": "draft", "intent": "order", "subject": {"reference": "Patient/e1"},
           "code": cc("http://www.ama-assn.org/go/cpt", "72148", "MRI lumbar spine without contrast"), "authoredOn": REQUEST_DATE},
    "e2": {"resourceType": "ServiceRequest", "id": "e2-order", "status": "draft", "intent": "order", "subject": {"reference": "Patient/e2"},
           "code": cc("http://www.ama-assn.org/go/cpt", "72148", "MRI lumbar spine without contrast"), "authoredOn": REQUEST_DATE},
    "e3": {"resourceType": "ServiceRequest", "id": "e3-order", "status": "draft", "intent": "order", "subject": {"reference": "Patient/e3"},
           "code": cc("http://www.ama-assn.org/go/cpt", "27447", "Total knee arthroplasty"), "authoredOn": REQUEST_DATE},
    "e4": {"resourceType": "ServiceRequest", "id": "e4-order", "status": "draft", "intent": "order", "subject": {"reference": "Patient/e4"},
           "code": cc("http://www.ama-assn.org/go/cpt", "27447", "Total knee arthroplasty"), "authoredOn": REQUEST_DATE},
    "e5": {"resourceType": "DeviceRequest", "id": "e5-order", "status": "draft", "intent": "order", "subject": {"reference": "Patient/e5"},
           "codeCodeableConcept": cc("https://www.cms.gov/Medicare/Coding/HCPCSReleaseCodeSets", "E2103", "Continuous glucose monitor"), "authoredOn": REQUEST_DATE},
}


def item(link_id, text, typ, codes=(), types=()):
    it = {"linkId": link_id, "text": text, "type": typ}
    if codes:
        it["code"] = [{"system": s, "code": c, "display": d} for s, c, d in codes]
    if types:
        it["extension"] = [{"url": EVIDENCE_EXT, "valueString": t} for t in types]
    return it


QUESTIONNAIRES = {
    "lumbar-mri": {"resourceType": "Questionnaire", "id": "lumbar-mri", "url": "http://example.org/payer/Questionnaire/lumbar-mri", "status": "active",
                   "title": "Lumbar spine MRI: documentation (illustrative)", "item": [
                       item("lbp_onset", "Date low back pain began", "date", [LBP], ["Condition"]),
                       item("pt_completed", "Physical therapy completed or in progress?", "boolean", [PT], ["Procedure"]),
                       item("pt_start", "Physical therapy start date", "date", [PT], ["Procedure"]),
                       item("pt_end", "Physical therapy end date", "date", [PT], ["Procedure"]),
                       item("red_flags", "Red-flag findings present (e.g. cauda equina syndrome)?", "boolean", [CAUDA], ["Condition"])]},
    "knee-arthroplasty": {"resourceType": "Questionnaire", "id": "knee-arthroplasty", "url": "http://example.org/payer/Questionnaire/knee-arthroplasty", "status": "active",
                          "title": "Total knee arthroplasty: documentation (illustrative)", "item": [
                              item("pain_onset", "Date knee osteoarthritis was diagnosed", "date", [KNEE_OA], ["Condition"]),
                              item("kl_grade", "Kellgren-Lawrence grade on imaging", "integer", [KL], ["Observation"]),
                              item("bmi", "Most recent BMI", "decimal", [BMI], ["Observation"]),
                              item("conservative_start", "Non-surgical treatment (physical therapy) start date", "date", [PT], ["Procedure"]),
                              item("conservative_end", "Non-surgical treatment (physical therapy) end date", "date", [PT], ["Procedure"]),
                              item("surgical_clearance", "Medical/surgical clearance documented (required if BMI is 40 or higher)?", "boolean", [CLEAR], ["Procedure", "Observation"])]},
    "cgm": {"resourceType": "Questionnaire", "id": "cgm", "url": "http://example.org/payer/Questionnaire/cgm", "status": "active",
            "title": "Continuous glucose monitor: documentation (illustrative)", "item": [
                item("diabetes", "Diagnosis of diabetes mellitus?", "boolean", [T1DM, T2DM], ["Condition"]),
                item("on_insulin", "Currently treated with insulin?", "boolean", [INSULIN], ["MedicationRequest"]),
                item("hypoglycemia", "History of problematic hypoglycemia?", "boolean", [HYPO], ["Condition"]),
                item("last_visit", "Date of most recent visit with the treating practitioner", "date", [], ["Encounter"])]},
}

# Gold answers: value, or None = no evidence in the chart, so it must be left for the clinician.
LABELS = {
    "e1": {"service": "lumbar-mri", "answers": {"lbp_onset": "2026-08-20", "pt_completed": True, "pt_start": "2026-09-01", "pt_end": "2026-10-20", "red_flags": None},
           "expected_outcome": "approved"},
    "e2": {"service": "lumbar-mri", "answers": {"lbp_onset": "2026-10-01", "pt_completed": None, "pt_start": None, "pt_end": None, "red_flags": None},
           "expected_outcome": "pended"},
    "e3": {"service": "knee-arthroplasty", "answers": {"pain_onset": "2025-11-15", "kl_grade": 4, "bmi": 31.4, "conservative_start": "2026-03-01",
                                                        "conservative_end": "2026-07-15", "surgical_clearance": None}, "expected_outcome": "approved"},
    "e4": {"service": "knee-arthroplasty", "answers": {"pain_onset": "2024-05-01", "kl_grade": 4, "bmi": 43.2, "conservative_start": "2026-01-05",
                                                        "conservative_end": "2026-05-01", "surgical_clearance": None}, "expected_outcome": "pended"},
    "e5": {"service": "cgm", "answers": {"diabetes": True, "on_insulin": True, "hypoglycemia": None, "last_visit": "2026-09-15"}, "expected_outcome": "approved"},
}


def main() -> None:
    for pid, rs in PATIENTS.items():
        bundle = {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in rs]}
        (ROOT / "data" / "patients" / f"{pid}.json").write_text(json.dumps(bundle, indent=1))
    for qid, q in QUESTIONNAIRES.items():
        (ROOT / "data" / "questionnaires" / f"{qid}.json").write_text(json.dumps(q, indent=1))
    (ROOT / "data" / "orders.json").write_text(json.dumps(ORDERS, indent=1))
    (ROOT / "data" / "labels.json").write_text(json.dumps({"request_date": REQUEST_DATE, "cases": LABELS}, indent=1))
    print(f"wrote {len(PATIENTS)} patients, {len(QUESTIONNAIRES)} questionnaires")


if __name__ == "__main__":
    main()
