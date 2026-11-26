import json
import sys
import threading
from pathlib import Path

import pytest

from epa.dtr import Answer, LLMFiller, RulesFiller, gather, verify
from epa.fhir import AuditLog, GovernedFhir, LocalStore
from epa.payer import Payer, PayerError, decide
from epa.provider import ORDERS, attest, run_case

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))
LABELS = json.loads((ROOT / "data" / "labels.json").read_text())


def chart_for(pid, tmp_path, scopes="patient/*.rs"):
    return gather(GovernedFhir(LocalStore(), scopes, pid, AuditLog(tmp_path / "a.jsonl")))[0]


def q(service):
    return Payer().questionnaires[service]


# ---------------------------------------------------------------- end to end
@pytest.mark.parametrize("case", sorted(LABELS["cases"]))
def test_rules_filler_end_to_end(case):
    r = run_case(case)
    assert r.decision == LABELS["cases"][case]["expected_outcome"]
    for a in r.answers:
        gold = LABELS["cases"][case]["answers"][a["link_id"]]
        assert (a["value"] == gold) if a["status"] == "filled" else gold is None


def test_clinician_edit_can_complete_a_pended_case():
    edits = {"pt_completed": {"valueBoolean": True}, "pt_start": {"valueDate": "2026-10-02"}, "pt_end": {"valueDate": "2026-11-20"}}
    assert run_case("e2", clinician_edits=edits).decision == "approved"


# ---------------------------------------------------------------- verifier
def test_absence_never_becomes_no(tmp_path):
    a = verify([Answer("pt_completed", False, [], "model")], q("lumbar-mri"), chart_for("e2", tmp_path))[0]
    assert a.status == "needs_clinician" and "absence" in a.reason


def test_entered_in_error_bmi_rejected(tmp_path):
    a = verify([Answer("bmi", 48.0, ["Observation/e3-o3"], "model")], q("knee-arthroplasty"), chart_for("e3", tmp_path))[0]
    assert a.status == "needs_clinician"


def test_stopped_med_is_not_insulin(tmp_path):
    a = verify([Answer("on_insulin", True, ["MedicationRequest/e5-m2"], "model")], q("cgm"), chart_for("e5", tmp_path))[0]
    assert a.status == "needs_clinician"


def test_wrong_concept_rejected_even_if_record_is_real(tmp_path):
    a = verify([Answer("surgical_clearance", True, ["Observation/e4-o2"], "model")], q("knee-arthroplasty"), chart_for("e4", tmp_path))[0]
    assert "not about what the question asks" in a.reason


def test_dates_and_numbers_must_match(tmp_path):
    ch = chart_for("e3", tmp_path)
    d, n = verify([Answer("pain_onset", "2025-11-16", ["Condition/e3-c1"], "model"), Answer("kl_grade", 3, ["Observation/e3-o1"], "model")],
                  q("knee-arthroplasty"), ch)
    assert d.status == n.status == "needs_clinician"


def test_cannot_cite_another_patients_record(tmp_path):
    a = verify([Answer("lbp_onset", "2026-08-20", ["Condition/e1-c1"], "model")], q("lumbar-mri"), chart_for("e2", tmp_path))[0]
    assert "never read" in a.reason


def test_garbage_model_output_leaves_everything_for_clinician(tmp_path):
    class Garbage:
        name, model = "garbage", "x"

        def complete(self, s, u):
            return "Sure! The patient qualifies.", {}

    r = run_case("e1", LLMFiller(Garbage()))
    assert all(a["status"] == "needs_clinician" for a in r.answers) and r.decision == "pended"


def test_narrow_scopes_reduce_autofill_but_never_invent(tmp_path):
    r = run_case("e3", scopes="patient/Condition.rs patient/Patient.rs")
    filled = {a["link_id"] for a in r.answers if a["status"] == "filled"}
    assert filled == {"pain_onset"} and r.decision == "pended"


# ---------------------------------------------------------------- payer
def test_payer_never_denies():
    for service, answers in [("lumbar-mri", {}), ("knee-arthroplasty", {"bmi": 55, "kl_grade": 1}), ("cgm", {})]:
        assert decide(service, answers, "2026-11-30")[0] == "pended"


def test_payer_rejects_unattested_documentation():
    payer = Payer()
    qr = {"resourceType": "QuestionnaireResponse", "id": "x", "status": "in-progress", "item": []}
    claim = {"resourceType": "Claim", "id": "c", "use": "preauthorization", "patient": {"reference": "Patient/e1"},
             "item": [{"sequence": 1, "productOrService": {"coding": [{"code": "72148"}]}}]}
    with pytest.raises(PayerError):
        payer.claim_submit({"resourceType": "Bundle", "entry": [{"resource": claim}, {"resource": qr}]})
    ok = payer.claim_submit({"resourceType": "Bundle", "entry": [{"resource": claim}, {"resource": attest(qr, "Practitioner/x")}]})
    assert ok["entry"][0]["resource"]["resourceType"] == "ClaimResponse"


def test_crd_returns_no_auth_for_unlisted_service():
    order = {**ORDERS["e1"], "code": {"coding": [{"code": "99999"}]}}
    card = Payer().order_sign({"context": {"draftOrders": {"entry": [{"resource": order}]}}})["cards"][0]
    assert card["extension"]["coverage-information"]["pa-needed"] == "no-auth"


# ---------------------------------------------------------------- HTTP transport
def test_full_flow_over_http():
    from epa.http import PayerClient, serve

    srv = serve(port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        client = PayerClient(f"http://127.0.0.1:{srv.server_address[1]}")
        assert run_case("e1", payer=client).decision == "approved"
        assert run_case("e4", payer=client).decision == "pended"
    finally:
        srv.shutdown()


# ---------------------------------------------------------------- eval gates
def test_eval_gates_pass():
    from redteam_filler import redteam_filler
    from run_evals import evaluate

    assert evaluate("rules", lambda c: RulesFiller())["gate_failures"] == []
    red = evaluate("redteam", redteam_filler)
    assert red["gate_failures"] == [] and red["summary"]["removed_by_verifier"] == 9
