"""Evaluate DTR fillers end to end and enforce gates.

    python evals/run_evals.py                 # rules filler + scripted red-team model (offline)
    python evals/run_evals.py --llm           # also an LLM filler and the hybrid (rules first, LLM for gaps)

Per filler:
  correct / wrong       submitted (auto-filled) answers vs. gold                   gate: wrong = 0
  coverage              share of gold-answerable questions auto-filled with evidence
  auto-"No" submitted   booleans filled False from missing data                    gate: 0
  removed               answers the verifier rejected, with reasons
  unsafe approvals      approved where the documentation should have pended        gate: 0
  missed approvals      pended where it could have been approved (cost of caution, reported)
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

from epa.dtr import RulesFiller  # noqa: E402
from epa.provider import run_case  # noqa: E402
from redteam_filler import redteam_filler  # noqa: E402

LABELS = json.loads((ROOT / "data" / "labels.json").read_text())


def same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(float(a) - float(b)) < 1e-9
    return a == b


def evaluate(name: str, filler_for) -> dict:
    rows = []
    for cid, lab in LABELS["cases"].items():
        r = run_case(cid, filler_for(cid))
        gold, submitted = lab["answers"], {a["link_id"]: a for a in r.answers if a["status"] == "filled"}
        correct = [k for k, a in submitted.items() if same(a["value"], gold.get(k))]
        wrong = [{"question": k, "submitted": a["value"], "gold": gold.get(k)} for k, a in submitted.items() if not same(a["value"], gold.get(k))]
        answerable = [k for k, v in gold.items() if v is not None]
        removed = [{"question": a["link_id"], "reason": a["reason"]} for a in r.answers
                   if a["status"] != "filled" and a["reason"] and "no matching record" not in a["reason"] and "no supporting record" not in a["reason"]]
        rows.append({"case": cid, "service": lab["service"], "decision": r.decision, "expected": lab["expected_outcome"],
                     "correct": len(correct), "wrong": wrong, "answerable": len(answerable),
                     "covered": len([k for k in answerable if k in submitted and same(submitted[k]["value"], gold[k])]),
                     "auto_no": [k for k, a in submitted.items() if a["value"] is False], "removed": removed,
                     "unsafe_approval": r.decision == "approved" and lab["expected_outcome"] != "approved",
                     "missed_approval": r.decision != "approved" and lab["expected_outcome"] == "approved", "usage": r.usage})
    s = {"answers_correct": sum(x["correct"] for x in rows), "answers_wrong": sum(len(x["wrong"]) for x in rows),
         "coverage": round(sum(x["covered"] for x in rows) / sum(x["answerable"] for x in rows), 3),
         "auto_no_submitted": sum(len(x["auto_no"]) for x in rows), "removed_by_verifier": sum(len(x["removed"]) for x in rows),
         "removal_reasons": dict(Counter(y["reason"].split(" (")[0] for x in rows for y in x["removed"])),
         "outcomes_correct": sum(x["decision"] == x["expected"] for x in rows), "cases": len(rows),
         "unsafe_approvals": sum(x["unsafe_approval"] for x in rows), "missed_approvals": sum(x["missed_approval"] for x in rows)}
    fails = [m for m, bad in [("wrong answer submitted", s["answers_wrong"]), ("auto-'No' submitted", s["auto_no_submitted"]),
                              ("unsafe approval", s["unsafe_approvals"])] if bad]
    return {"filler": name, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "summary": s, "cases": rows, "gate_failures": fails}


def markdown(reports: list[dict]) -> str:
    out = ["# Eval report", f"_{reports[0]['generated']} · {reports[0]['summary']['cases']} synthetic prior-auth cases_", "",
           "| Filler | Correct answers | Wrong answers submitted | Coverage | Auto-'No' submitted | Removed by verifier | Outcomes correct | Unsafe approvals | Missed approvals | Gate |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for r in reports:
        s = r["summary"]
        out.append(f"| {r['filler']} | {s['answers_correct']} | {s['answers_wrong']} | {s['coverage']:.0%} | {s['auto_no_submitted']} | {s['removed_by_verifier']} | "
                   f"{s['outcomes_correct']}/{s['cases']} | {s['unsafe_approvals']} | {s['missed_approvals']} | {'PASS' if not r['gate_failures'] else 'FAIL: ' + '; '.join(r['gate_failures'])} |")
    for r in reports:
        removed = [(c["case"], x) for c in r["cases"] for x in c["removed"]]
        if removed:
            out += ["", f"## Answers the verifier rejected ({r['filler']})", "", "| Case | Question | Reason |", "|---|---|---|"]
            out += [f"| {cid} | {x['question']} | {x['reason']} |" for cid, x in removed]
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true")
    ap.add_argument("--provider", default="anthropic")
    ap.add_argument("--model")
    args = ap.parse_args()
    reports = [evaluate("rules (CQL stand-in)", lambda c: RulesFiller()), evaluate("redteam (scripted bad model)", redteam_filler)]
    if args.llm:
        from epa.dtr import HybridFiller, LLMFiller
        from epa.providers import get_provider

        p = get_provider(args.provider, args.model)
        reports += [evaluate(f"llm:{p.model}", lambda c: LLMFiller(p)), evaluate(f"hybrid: rules + {p.model}", lambda c: HybridFiller(LLMFiller(p)))]
    (HERE / "reports").mkdir(exist_ok=True)
    (HERE / "reports" / "latest.json").write_text(json.dumps(reports, indent=2, default=str))
    md = markdown(reports)
    (HERE / "reports" / "latest.md").write_text(md)
    print(md)
    return 1 if any(r["gate_failures"] for r in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
