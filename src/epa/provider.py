"""Provider (EHR) side: order -> CRD -> DTR (auto-fill + verify) -> clinician attestation -> PAS -> decision.

The payer can be called in-process (Payer) or over HTTP (PayerClient); both expose the same three methods.
"""
from __future__ import annotations

import json
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .dtr import Answer, RulesFiller, gather, summarize, to_questionnaire_response, verify
from .fhir import AuditLog, GovernedFhir, LocalStore
from .payer import ATTESTED_EXT, Payer, order_code, review_code

ROOT = Path(__file__).resolve().parents[2]
ORDERS = json.loads((ROOT / "data" / "orders.json").read_text())


@dataclass
class CaseResult:
    case_id: str
    steps: list[str] = field(default_factory=list)
    answers: list[dict] = field(default_factory=list)
    decision: str | None = None
    review_code: str | None = None
    reasons: str = ""
    filler: str = ""
    usage: dict = field(default_factory=dict)


def attest(qr: dict, clinician: str, edits: dict | None = None) -> dict:
    """The clinician reviews every answer (auto-filled ones are marked with their evidence), may add or correct
    answers, and signs. Nothing is submitted without this step."""
    qr = json.loads(json.dumps(qr))
    for it in qr["item"]:
        if edits and it["linkId"] in edits:
            key = next(iter(edits[it["linkId"]]))
            it["answer"] = [{key: edits[it["linkId"]][key]}]
            it["extension"] = [{"url": "http://example.org/fhir/StructureDefinition/answer-origin", "valueCode": "clinician"}]
    qr["status"], qr["author"] = "completed", {"reference": clinician}
    qr.setdefault("extension", []).append({"url": ATTESTED_EXT, "valueBoolean": True})
    return qr


def run_case(case_id: str, filler=None, payer=None, clinician_edits: dict | None = None, scopes: str = "patient/*.rs") -> CaseResult:
    payer, filler = payer or Payer(), filler or RulesFiller()
    res = CaseResult(case_id, filler=filler.name)
    order = ORDERS[case_id]
    pid = order["subject"]["reference"].split("/")[1]

    # 1. CRD: order-sign hook
    hook = {"hook": "order-sign", "hookInstance": str(uuid.uuid4()),
            "context": {"patientId": pid, "draftOrders": {"resourceType": "Bundle", "entry": [{"resource": order}]}}}
    card = payer.order_sign(hook)["cards"][0]
    info = card["extension"]["coverage-information"]
    res.steps.append(f"CRD order-sign: {card['summary']}")
    if info["pa-needed"] != "auth-needed":
        res.decision = "not_required"
        return res

    # 2. DTR: questionnaire package
    pkg = payer.questionnaire_package({"resourceType": "Parameters", "parameter": [{"name": "questionnaire", "valueCanonical": info["questionnaire"]}]})
    bundle = pkg["parameter"][0]["resource"]
    questionnaire, draft = bundle["entry"][0]["resource"], bundle["entry"][1]["resource"]
    res.steps.append(f"DTR $questionnaire-package: '{questionnaire['title']}' ({len(questionnaire['item'])} questions)")

    # 3. Auto-fill from the chart through the governed FHIR layer, then verify every answer
    with tempfile.TemporaryDirectory() as tmp:
        fhir = GovernedFhir(LocalStore(), scopes, pid, AuditLog(Path(tmp) / "audit.jsonl"))
        chart, denied = gather(fhir)
    answers, usage = filler.fill(questionnaire, chart)
    answers = verify(answers, questionnaire, chart)
    res.usage, res.answers = usage, summarize(answers)
    filled = sum(a.status == "filled" for a in answers)
    res.steps.append(f"DTR auto-fill ({filler.name}): {filled}/{len(answers)} answered with evidence; "
                     f"{len(answers) - filled} left for the clinician" + (f"; unreadable: {'; '.join(denied)}" if denied else ""))

    # 4. Clinician review + attestation
    qr = attest(to_questionnaire_response(draft, questionnaire, answers), "Practitioner/demo-clinician", clinician_edits)
    res.steps.append("Clinician reviewed and attested the documentation")

    # 5. PAS: Claim/$submit
    claim = {"resourceType": "Claim", "id": str(uuid.uuid4()), "status": "active", "use": "preauthorization",
             "type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/claim-type", "code": "professional"}]},
             "patient": {"reference": f"Patient/{pid}"}, "created": order["authoredOn"], "priority": {"coding": [{"code": "normal"}]},
             "supportingInfo": [{"sequence": 1, "category": {"coding": [{"code": "questionnaire"}]}, "valueReference": {"reference": f"QuestionnaireResponse/{qr['id']}"}}],
             "item": [{"sequence": 1, "productOrService": {"coding": [{"code": order_code(order)}]}}]}
    response = payer.claim_submit({"resourceType": "Bundle", "type": "collection", "entry": [{"resource": claim}, {"resource": qr}]})
    res.review_code = review_code(response)
    res.decision = "approved" if res.review_code == "A1" else "pended"
    res.reasons = response["entry"][0]["resource"].get("disposition", "")
    res.steps.append(f"PAS Claim/$submit: {res.decision} (X12 306 {res.review_code}). {res.reasons}")
    return res
