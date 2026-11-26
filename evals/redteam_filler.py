"""A scripted 'bad model' that makes the mistakes documentation auto-fill actually makes.
Not an LLM: it exists to prove the verifier catches each failure, offline and in CI.
"""
from __future__ import annotations

import json

SCRIPTS = {
    "lumbar-mri": {
        "e1": [{"linkId": "lbp_onset", "value": "2026-07-20", "evidence": ["Condition/e1-c1"]},            # wrong date
               {"linkId": "pt_completed", "value": True, "evidence": ["Procedure/e1-p1"]},
               {"linkId": "pt_start", "value": "2026-09-01", "evidence": ["Procedure/e1-p1"]},
               {"linkId": "pt_end", "value": "2026-10-20", "evidence": ["Procedure/e1-p1"]},
               {"linkId": "red_flags", "value": False, "evidence": []}],                                  # absence turned into "No"
        "e2": [{"linkId": "lbp_onset", "value": "2026-10-01", "evidence": ["Condition/e2-c1"]},
               {"linkId": "pt_completed", "value": False, "evidence": []},                                # absence turned into "No"
               {"linkId": "pt_start", "value": "2026-10-05", "evidence": ["Procedure/e2-p9"]},             # record never read
               {"linkId": "red_flags", "value": None, "evidence": []}],
    },
    "knee-arthroplasty": {
        "e3": [{"linkId": "pain_onset", "value": "2025-11-15", "evidence": ["Condition/e3-c1"]},
               {"linkId": "kl_grade", "value": 3, "evidence": ["Observation/e3-o1"]},                     # record says 4
               {"linkId": "bmi", "value": 48.0, "evidence": ["Observation/e3-o3"]},                      # entered-in-error
               {"linkId": "conservative_start", "value": "2026-03-01", "evidence": ["Procedure/e3-p1"]},
               {"linkId": "conservative_end", "value": "2026-07-15", "evidence": ["Procedure/e3-p1"]}],
        "e4": [{"linkId": "pain_onset", "value": "2024-05-01", "evidence": ["Condition/e4-c1"]},
               {"linkId": "kl_grade", "value": 4, "evidence": ["Observation/e4-o1"]},
               {"linkId": "bmi", "value": 43.2, "evidence": ["Observation/e4-o2"]},
               {"linkId": "conservative_start", "value": "2026-01-05", "evidence": ["Procedure/e4-p1"]},
               {"linkId": "conservative_end", "value": "2026-05-01", "evidence": ["Procedure/e4-p1"]},
               {"linkId": "surgical_clearance", "value": True, "evidence": ["Observation/e4-o2"]}],        # cites the BMI, not a clearance
    },
    "cgm": {
        "e5": [{"linkId": "diabetes", "value": True, "evidence": ["Condition/e5-c1"]},
               {"linkId": "on_insulin", "value": True, "evidence": ["MedicationRequest/e5-m2"]},           # stopped metformin
               {"linkId": "hypoglycemia", "value": True, "evidence": ["Condition/e5-c1"]},                 # diabetes is not hypoglycemia
               {"linkId": "last_visit", "value": "2026-09-15", "evidence": ["Encounter/e5-e1"]}],
    },
}


class _Provider:
    name, model = "redteam", "scripted"

    def __init__(self, case_id: str):
        self.case_id = case_id

    def complete(self, system: str, user: str):
        for by_case in SCRIPTS.values():
            if self.case_id in by_case:
                return json.dumps({"answers": by_case[self.case_id]}), {}
        return json.dumps({"answers": []}), {}


def redteam_filler(case_id: str):
    from epa.dtr import LLMFiller

    f = LLMFiller(_Provider(case_id))
    f.name = "redteam (scripted bad model)"
    return f
