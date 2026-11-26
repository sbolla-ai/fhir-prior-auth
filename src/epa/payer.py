"""Payer side of the Da Vinci workflow, simplified for a reference implementation.

  CRD  POST /cds-services/coverage-requirements   (CDS Hooks order-sign)  -> cards: is prior auth needed?
  DTR  POST /Questionnaire/$questionnaire-package                        -> Parameters with a PackageBundle
  PAS  POST /Claim/$submit                                               -> Bundle with a ClaimResponse

Simplifications (see README): coverage information is returned in a simplified card extension; there is no
X12 278 conversion; the decision rules are illustrative. One rule is not simplified: this payer never issues an
automated denial. Anything short of approval is pended for clinical review (X12 306 code A4).
"""
from __future__ import annotations

import json
import uuid
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
X12_306 = "https://codesystem.x12.org/005010/306"
REVIEW_ACTION = "http://hl7.org/fhir/us/davinci-pas/StructureDefinition/extension-reviewAction"
REVIEW_ACTION_CODE = "http://hl7.org/fhir/us/davinci-pas/StructureDefinition/extension-reviewActionCode"
ATTESTED_EXT = "http://example.org/fhir/StructureDefinition/clinician-attested"  # this project's own extension

SERVICE_BY_CODE = {"72148": "lumbar-mri", "27447": "knee-arthroplasty", "E2103": "cgm"}


class PayerError(Exception):
    pass


def order_code(order: dict) -> str | None:
    cc = order.get("code") or order.get("codeCodeableConcept") or {}
    return (cc.get("coding") or [{}])[0].get("code")


def answers_from(qr: dict) -> dict:
    out = {}
    for it in qr.get("item", []):
        ans = (it.get("answer") or [{}])[0]
        for k, v in ans.items():
            if k.startswith("value"):
                out[it["linkId"]] = v
    return out


def _days(a: str | None, b: str | None) -> int | None:
    if not a or not b:
        return None
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def decide(service: str, a: dict, request_date: str) -> tuple[str, list[str]]:
    """Return ('approved'|'pended', reasons). Illustrative criteria, not real payer policy."""
    reasons = []
    if service == "lumbar-mri":
        if a.get("red_flags") is True:
            return "approved", ["Red-flag findings documented."]
        dur, pt = _days(a.get("lbp_onset"), request_date), _days(a.get("pt_start"), a.get("pt_end"))
        if dur is None:
            reasons.append("Low back pain onset date not provided.")
        elif dur < 42:
            reasons.append(f"Symptoms documented for {dur} days; 42 required without red flags.")
        if a.get("pt_completed") is not True or pt is None:
            reasons.append("Physical therapy not documented.")
        elif pt < 42:
            reasons.append(f"Physical therapy documented for {pt} days; 42 required.")
    elif service == "knee-arthroplasty":
        if not isinstance(a.get("kl_grade"), int) or a["kl_grade"] < 3:
            reasons.append("Advanced osteoarthritis (Kellgren-Lawrence 3–4) not documented.")
        dur = _days(a.get("pain_onset"), request_date)
        if dur is None or dur < 90:
            reasons.append("Symptom duration of at least 90 days not documented.")
        cons = _days(a.get("conservative_start"), a.get("conservative_end"))
        if cons is None or cons < 90:
            reasons.append("At least 90 days of non-surgical treatment not documented.")
        bmi = a.get("bmi")
        if bmi is None:
            reasons.append("BMI not documented.")
        elif bmi >= 40 and a.get("surgical_clearance") is not True:
            reasons.append(f"BMI {bmi} is 40 or higher and surgical clearance is not documented.")
    elif service == "cgm":
        if a.get("diabetes") is not True:
            reasons.append("Diabetes diagnosis not documented.")
        if a.get("on_insulin") is not True and a.get("hypoglycemia") is not True:
            reasons.append("Neither insulin treatment nor problematic hypoglycemia documented.")
        gap = _days(a.get("last_visit"), request_date)
        if gap is None or gap > 180:
            reasons.append("No practitioner visit documented within 180 days.")
    else:
        raise PayerError(f"Unknown service {service}")
    if reasons:
        return "pended", reasons + ["Pended for clinical review. This payer does not issue automated denials."]
    return "approved", ["All documentation criteria met."]


class Payer:
    def __init__(self, qdir: Path = ROOT / "data" / "questionnaires", request_date: str = "2026-11-30"):
        self.questionnaires = {p.stem: json.loads(p.read_text()) for p in sorted(Path(qdir).glob("*.json"))}
        self.by_url = {q["url"]: q for q in self.questionnaires.values()}
        self.request_date = request_date

    # ---------------------------------------------------------------- CRD (CDS Hooks)
    def discovery(self) -> dict:
        return {"services": [{"hook": "order-sign", "id": "coverage-requirements", "title": "Coverage requirements discovery",
                              "description": "Tells the ordering clinician whether prior authorization and documentation are needed."}]}

    def order_sign(self, hook_request: dict) -> dict:
        cards = []
        for e in hook_request.get("context", {}).get("draftOrders", {}).get("entry", []):
            order = e["resource"]
            service = SERVICE_BY_CODE.get(order_code(order) or "")
            if service is None:
                cards.append({"summary": "No prior authorization required", "indicator": "info", "source": {"label": "Demo Payer"},
                              "extension": {"coverage-information": {"pa-needed": "no-auth"}}})
                continue
            q = self.questionnaires[service]
            cards.append({"summary": "Prior authorization required: documentation needed", "indicator": "warning",
                          "source": {"label": "Demo Payer"},
                          "detail": f"Complete '{q['title']}' to submit electronically.",
                          "extension": {"coverage-information": {"pa-needed": "auth-needed", "doc-needed": "clinical",
                                                                 "questionnaire": q["url"], "order": f"{order['resourceType']}/{order['id']}"}}})
        return {"cards": cards}

    # ---------------------------------------------------------------- DTR
    def questionnaire_package(self, params: dict) -> dict:
        urls = [p.get("valueCanonical") for p in params.get("parameter", []) if p.get("name") == "questionnaire"]
        out = []
        for url in urls:
            q = self.by_url.get(url)
            if q is None:
                raise PayerError(f"Unknown questionnaire {url}")
            draft = {"resourceType": "QuestionnaireResponse", "id": str(uuid.uuid4()), "status": "in-progress",
                     "questionnaire": q["url"], "item": [{"linkId": i["linkId"], "text": i["text"]} for i in q["item"]]}
            out.append({"name": "PackageBundle", "resource": {"resourceType": "Bundle", "type": "collection",
                                                              "entry": [{"resource": q}, {"resource": draft}]}})
        return {"resourceType": "Parameters", "parameter": out}

    # ---------------------------------------------------------------- PAS
    def claim_submit(self, bundle: dict) -> dict:
        entries = [e["resource"] for e in bundle.get("entry", [])]
        if not entries or entries[0].get("resourceType") != "Claim" or entries[0].get("use") != "preauthorization":
            raise PayerError("First entry must be a Claim with use=preauthorization")
        claim = entries[0]
        qr = next((r for r in entries if r["resourceType"] == "QuestionnaireResponse"), None)
        if qr is None:
            raise PayerError("Supporting QuestionnaireResponse is missing")
        attested = any(x.get("url") == ATTESTED_EXT and x.get("valueBoolean") for x in qr.get("extension", []))
        if qr.get("status") != "completed" or not attested or not qr.get("author"):
            raise PayerError("Documentation must be completed and attested by a clinician before submission")
        service = SERVICE_BY_CODE.get(((claim["item"][0].get("productOrService") or {}).get("coding") or [{}])[0].get("code", ""))
        decision, reasons = decide(service, answers_from(qr), self.request_date)
        code, display = ("A1", "Certified in total") if decision == "approved" else ("A4", "Pending")
        cr = {"resourceType": "ClaimResponse", "id": str(uuid.uuid4()), "status": "active", "use": "preauthorization", "outcome": "complete",
              "type": claim.get("type"), "patient": claim["patient"], "created": self.request_date, "insurer": {"display": "Demo Payer"},
              "request": {"reference": f"Claim/{claim['id']}"}, "disposition": " ".join(reasons),
              "item": [{"itemSequence": 1, "adjudication": [{"category": {"coding": [{"code": "submitted"}]},
                                                             "extension": [{"url": REVIEW_ACTION, "extension": [{"url": REVIEW_ACTION_CODE,
                                                                 "valueCodeableConcept": {"coding": [{"system": X12_306, "code": code, "display": display}]}}]}]}]}]}
        return {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": cr}]}


def review_code(response_bundle: dict) -> str:
    cr = response_bundle["entry"][0]["resource"]
    ext = cr["item"][0]["adjudication"][0]["extension"][0]["extension"][0]
    return ext["valueCodeableConcept"]["coding"][0]["code"]
